#!/usr/bin/env python3
"""Run S10 offline probes in a trusted, isolated ROS 2 container.

Use the actual CMake target metadata from a completed colcon build.
No CMake reconfiguration, compile_commands database or make invocation is needed.
The two workspaces must be accessible at their original absolute paths.
"""
import argparse
import os
from pathlib import Path
import re
import shlex
import shutil
import sys

from ninja_probes import HERE, PROBES, SCRIPTS, extract as ninja_extract, run_check


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def generator(build):
    items = [s.split("=", 1)[1] for s in (build / "CMakeCache.txt").read_text().splitlines()
             if s.startswith("CMAKE_GENERATOR:INTERNAL=")]
    require(len(items) == 1, f"Missing or ambiguous generator in {build}")
    return items[0]


def tokens(line, root):
    """Read quoted CMake-generated options, never invoke a shell."""
    args = []
    for item in shlex.split(line):
        if item.startswith("@"):
            rsp = (root / item[1:]).resolve(strict=True)
            require(rsp.suffix == ".rsp" and root in rsp.parents, f"Unexpected response file {rsp}")
            args.extend(shlex.split(rsp.read_text()))
        else:
            args.append(item)
    require(not any(x in ("&&", "||", ";", "|", ">", "<") or x.startswith("@")
                    or "$(" in x for x in args), f"Unsupported recipe or nested response file in {root}")
    return args


def compile_edge(root, target, source, linker):
    """Find the one recipe compiling the requested input, including Unity builds."""
    directory = root / "CMakeFiles" / (target + ".dir")
    names = ["CXX_DEFINES", "CXX_INCLUDES", "CXX_FLAGS"]
    entries = re.findall(r"^(CXX_(?:DEFINES|INCLUDES|FLAGS))\s*=\s*(.*)$",
                         (directory / "flags.make").read_text(), re.MULTILINE)
    require(len(entries) == 3 and set(dict(entries)) == set(names), f"Bad flags.make in {directory}")
    settings = dict(entries)
    candidates = []
    for line in (directory / "build.make").read_text().splitlines():
        if not line.startswith("\t") or " -c " not in line or "$(CXX_DEFINES)" not in line:
            continue
        for k in names:
            require(line.count("$(" + k + ")") == 1, f"Unexpected {k} in {directory}")
        # Do not replay the compiler launcher, the SDK source, depfile or object path.
        launcher, tail = line.split("$(CXX_DEFINES)")
        compiler = shlex.split(launcher)[-1]
        for k in names[1:]:
            tail = tail.replace("$(" + k + ")", settings[k])
        argv = tokens((settings[names[0]] + tail).replace("$$", "$"), root)
        require(argv.count("-c") == argv.count("-o") == 1, f"Bad compile rule in {directory}")
        cpp = (root / argv[argv.index("-c") + 1]).resolve(strict=True)
        obj = (root / argv[argv.index("-o") + 1]).resolve(strict=True)
        if cpp != source:
            if cpp.parent != directory / "Unity":
                continue
            includes = re.findall(r'^\s*#include\s+"([^"]+)"', cpp.read_text(), re.MULTILINE)
            matches = sum((cpp.parent / name).resolve() == source for name in includes)
            if not matches:
                continue
            require(matches == 1, f"Duplicate {source} in {cpp}")
        require(obj.is_file() and directory in obj.parents, f"Missing {obj}")
        cxx = shutil.which(compiler)
        ld = shutil.which(linker)
        require(cxx and ld and os.path.samefile(cxx, ld), f"Mismatched compilers: {compiler}, {linker}")
        flags = []
        it = iter(argv)
        for x in it:
            if x in ("-MT", "-MQ", "-MF", "-o", "-c"):
                next(it)
            elif x not in ("-MD", "-MMD", "-MP"):
                flags.append(x)
        candidates.append((compiler, flags, obj))
    require(len(candidates) == 1, f"Expected one compiled input for {source}, got {len(candidates)}")
    return candidates[0]


def extract(workspace, tuned):
    """Return (SDK build directory, C++ driver, probe flags, ordered link closure)."""
    workspace = Path(workspace).resolve(strict=True)
    sdk = workspace / "build/s10_sdk_deploy"
    if generator(sdk) == "Ninja":
        return ninja_extract(workspace, tuned)
    root = workspace / "build/s10_control_core" if tuned else sdk
    require(generator(sdk) == generator(root) == "Unix Makefiles", "Use Unix Makefiles or Ninja")
    source = workspace / "src/S10_sdk_deploy" / ("driver_build/publisher.cpp" if tuned else "main.cpp")
    target = "s10_main_object" if tuned else "rl_deploy"
    lines = (sdk / "CMakeFiles/rl_deploy.dir/link.txt").read_text().strip().splitlines()
    require(len(lines) == 1, f"Unexpected link recipe in {sdk}")
    link = tokens(lines[0], sdk)
    require(link.count("-o") == 1 and link[link.index("-o")+1] == "rl_deploy", "Wrong SDK target")
    before = link[1:link.index("-o")]
    libs = link[link.index("-o")+2:]
    compiler, flags, obj = compile_edge(root, target, source.resolve(strict=True), link[0])
    require(("-DS10_SPLIT_DRIVERS" in flags) == tuned, f"Incorrect role at {workspace}")
    if tuned:
        archive = workspace / "install/s10_control_core/lib/libs10_control.a"
        gain = "CMakeFiles/rl_deploy.dir/run_policy/policy_gains.cpp.o"
        require(archive.is_file() and str(archive) in libs, f"Missing installed control library: {archive}")
        require((sdk / gain).is_file() and gain in before, f"Missing gains object in {sdk}")
    else:
        require(str(obj.relative_to(sdk)) in before, f"Stock main not linked in {sdk}")
    for option in before:
        if option.startswith(("-Wl,", "-fuse-ld=")) and option not in flags:
            flags.append(option)
    print(f"{workspace.name}: {obj.relative_to(root)}, {compiler}, "
          f"{len(flags)} flag tokens, {len(libs)} link tokens", flush=True)
    return sdk, compiler, flags, libs


def main():
    stages = {**SCRIPTS, **PROBES}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("tuned", type=Path)
    parser.add_argument("--inspect", "--dry-run", action="store_true",
                        help="only read CMake metadata, do not compile or run probes")
    parser.add_argument("--only", choices=stages, help="one stage; extra needs verify output")
    parser.add_argument("--logs", type=Path, help="write stage logs without overwriting any previous logs")
    args = parser.parse_args()
    if not __debug__ or os.environ.get("PYTHONOPTIMIZE", "") not in ("", "0"):
        parser.error("V15 checks require Python assertions")
    if not Path("/.dockerenv").exists() or {p.name for p in Path("/sys/class/net").iterdir()} != {"lo"}:
        parser.error("Use a separate Docker container with --network=none, private IPC and no devices.")
    paths = [args.stock.resolve(strict=True), args.tuned.resolve(strict=True)]
    if paths[0] == paths[1]:
        parser.error("Expected separate stock and tuned workspaces")
    chosen = [args.only] if args.only else list(stages)
    extracted = [extract(paths[0], False), extract(paths[1], True)]
    for name in chosen:
        source = HERE / (stages[name][1] if name in SCRIPTS else stages[name][0])
        if not source.is_file():
            parser.error(f"Missing probe source: {source}")
    if args.inspect:
        print("Metadata only. Selected stages:", ", ".join(chosen))
        return
    if args.logs:
        args.logs.mkdir(exist_ok=True, parents=True)
        for name in chosen:
            path = args.logs / stages[name][2]
            if path.exists():
                parser.error(f"Choose a fresh log directory; {path} exists")
    for name in chosen:
        print(f"Running {name}", flush=True)
        if args.logs:
            with (args.logs / stages[name][2]).open("x", encoding="utf-8") as log:
                run_check(name, paths, extracted, log)
        else:
            run_check(name, paths, extracted, None)


if __name__ == "__main__":
    main()
