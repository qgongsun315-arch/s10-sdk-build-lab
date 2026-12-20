#!/usr/bin/env python3
"""Run the V12 offline checks against two trusted, already-built Ninja workspaces.

From the V12 test kit in a private, networkless ROS Docker container:
    python3 ninja_probes.py ngref n16b
    python3 ninja_probes.py --inspect ngref n16b

No Ninja build is performed. The second form only reads the build metadata.
"""
import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess as sp
import sys


HERE = Path(__file__).resolve().parent
SCRIPTS = {
    "verify": ("bash", "verify.sh", "verify4.log"),
    "gains": (sys.executable, "gain_cases.py", "gains4.log"),
    "extra": ("bash", "extra.sh", "extra4.log"),  # factory_probe + json_probe
}
PROBES = {
    "transport": ("transport.cpp", "transport-test", "transport4.log",
                  "PASS original and split communication tests in isolation"),
    "statistics": ("statistics_probe.cpp", "statistics-test", "stats4.log",
                   "PASS statistics defaults and opt-in"),
    "publisher": ("publisher_probe.cpp", "publisher-test", "publisher4.log",
                  "PASS original and parallel publisher checks"),
    "controller": ("controller_probe.cpp", "controller-probe", "controller6.log",
                   "PASS controller regression in isolation"),
}


def database(build):
    cache = (build / "CMakeCache.txt").read_text().splitlines()
    if "CMAKE_GENERATOR:INTERNAL=Ninja" not in cache:
        raise ValueError(f"Expected the single-config CMake Ninja generator in {build}")
    ninja = next((v.split("=", 1)[1] for v in cache if v.startswith("CMAKE_MAKE_PROGRAM:")), "")
    if not Path(ninja).is_file():
        ninja = shutil.which("ninja")
    if not ninja:
        raise RuntimeError("Ninja is missing from the CMake cache and PATH")
    # The compilation database includes linker and archive edges as well.
    # -x expands Ninja response files without executing their commands.
    return json.loads(sp.check_output([ninja, "-t", "compdb", "-x"], cwd=build))


def command(db, output):
    matches = [row for row in db if row.get("output") == output]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one Ninja edge for {output}, got {len(matches)}")
    argv = shlex.split(matches[0]["command"])
    if argv[:2] == [":", "&&"]:
        argv = argv[2:]
    if argv[-2:] == ["&&", ":"]:
        argv = argv[:-2]
    if any(x in {"&&", "||", ";", "|", ">", "<"} or x.startswith("@") for x in argv):
        raise ValueError(f"Unsupported shell wrapper or unexpanded response file for {output}")
    return argv


def extract(workspace, tuned):
    build = workspace / "build/s10_sdk_deploy"
    sdk = database(build)
    link = command(sdk, "rl_deploy")
    out_at = link.index("-o")
    if link[out_at + 1] != "rl_deploy":
        raise ValueError("Wrong executable link command")
    libs = link[out_at + 2:]
    compiler = link[0]
    if tuned:
        core = database(workspace / "build/s10_control_core")
        target, filename = "s10_main_object", "publisher.cpp.o"
        archive = workspace / "install/s10_control_core/lib/libs10_control.a"
        if not archive.is_file() or str(archive) not in libs:
            raise ValueError(f"Missing installed core archive in the link for {workspace}")
        obj = "CMakeFiles/rl_deploy.dir/run_policy/policy_gains.cpp.o"
        if obj not in link[:out_at] or not (build / obj).is_file():
            raise ValueError("The V12 gain probes require the compiled policy_gains.cpp.o")
    else:
        core = sdk
        target, filename = "rl_deploy", "main.cpp.o"
    prefix = f"CMakeFiles/{target}.dir/"
    outputs = [row["output"] for row in core
               if row.get("output", "").startswith(prefix) and row["output"].endswith("/" + filename)]
    if tuned and not outputs:
        # V12 can build the two typed publishers as one CMake Unity object.
        # Verify that the real publisher source occurs exactly once.
        group = "Unity/unity_typed_pubs_cxx.cxx"
        cpp = workspace / "build/s10_control_core" / prefix / group
        real = workspace / "src/S10_sdk_deploy/driver_build/publisher.cpp"
        if cpp.is_file() and cpp.read_text().count('#include "' + str(real) + '"') == 1:
            filename = group + ".o"
            outputs = [row["output"] for row in core if row.get("output") == prefix + filename]
    if len(outputs) != 1:
        raise ValueError(f"Expected one {target} compile edge ending in {filename}, got {outputs}")
    compile_cmd = command(core, outputs[0])
    # Ignore the slot limiter before the real compiler. Never replay the
    # production source, -o, depfile or depfile-target flags on a probe.
    if compiler not in compile_cmd:
        real = os.path.realpath(shutil.which(compiler) or compiler)
        equivalents=[j for j in compile_cmd if j in ("aarch64-linux-gnu-g++","/usr/bin/aarch64-linux-gnu-g++","/usr/bin/c++") and os.path.realpath(shutil.which(j) or j)==real]
        if len(equivalents)!=1:raise ValueError("compiler spelling or architecture mismatch")
        compiler=equivalents[0]
    args = compile_cmd[compile_cmd.index(compiler) + 1:]
    flags = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("-MT", "-MQ", "-MF", "-o", "-c"):
            i += 2
            continue
        if arg not in ("-MD", "-MMD", "-MP"):
            flags.append(arg)
        i += 1
    if ("-DS10_SPLIT_DRIVERS" in flags) != tuned or "-c" not in args:
        raise ValueError(f"Wrong compiler role for {workspace}")
    # Carry the original linker policy in addition to the compile flags.
    for token in link[1:out_at]:
        if token.startswith(("-Wl,", "-fuse-ld=")) and token not in flags:
            flags.append(token)
    print(f"{workspace.name}: {target}/{filename}, {compiler}, "
          f"{len(flags)} flag tokens, {len(libs)} link tokens", flush=True)
    return build, compiler, flags, libs


def run_check(name, paths, extracted, log):
    def emit(message):
        print(message, flush=True)
        if log:
            print(message, file=log, flush=True)

    def run(argv, cwd, env=None, timeout=None):
        result = sp.run(argv, cwd=cwd, env=env, timeout=timeout, text=True,
                        stdout=sp.PIPE, stderr=sp.STDOUT)
        if result.stdout:
            emit(result.stdout.rstrip("\n"))
        result.check_returncode()

    if name in SCRIPTS:
        interpreter, script, _ = SCRIPTS[name]
        run([interpreter, HERE / script, *paths], HERE)
        return
    filename, binary, _, passed = PROBES[name]
    env = dict(os.environ, MI9_PRIVATE_PROBE="1", ROS_DOMAIN_ID="91",
               ROS_AUTOMATIC_DISCOVERY_RANGE="LOCALHOST")
    for key in ("ROS_STATIC_PEERS", "FASTDDS_DEFAULT_PROFILES_FILE", "FASTRTPS_DEFAULT_PROFILES_FILE"):
        env.pop(key, None)
    for workspace, (build, compiler, flags, libs) in zip(paths, extracted):
        if workspace == paths[1]:
            emit("Testing installed core archive")
        if workspace == paths[1]:
            libs=[build/'CMakeFiles/rl_deploy.dir/run_policy/policy_gains.cpp.o',*libs]
        probe = workspace / "replay" / binary
        probe.parent.mkdir(exist_ok=True)
        emit(f"BUILD private test {workspace}")
        run([compiler, *flags, HERE / filename, "-o", probe, *libs], build)
        runtime = dict(env, LD_LIBRARY_PATH=str(workspace / "install/drdds/lib") +
                       ":" + env.get("LD_LIBRARY_PATH", ""))
        run([probe], build, env=runtime, timeout=20)
    emit(passed)


def main():
    stages = {**SCRIPTS, **PROBES}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", type=Path)
    parser.add_argument("tuned", type=Path)
    parser.add_argument("--inspect", "--dry-run", action="store_true",
                        help="only read Ninja metadata, do not compile or run probes")
    parser.add_argument("--only", choices=stages, help="one stage; extra needs verify output")
    parser.add_argument("--logs", type=Path, help="write stage logs without overwriting any previous logs")
    args = parser.parse_args()
    if not __debug__ or os.environ.get("PYTHONOPTIMIZE", "") not in ("", "0"):
        parser.error("V12 checks require Python assertions")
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
