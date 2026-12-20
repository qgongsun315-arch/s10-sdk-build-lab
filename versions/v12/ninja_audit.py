#!/usr/bin/env python3
"""Read-only Ninja audit of two completed S10 colcon trees. Run with the build's Ninja on PATH.

python3 ninja_audit.py REF OPT report.json
Use '-' for the report to write JSON to stdout. Never invokes the build or test programs.
"""
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys


def require(condition, *details):
    if not condition:
        raise ValueError(" ".join(map(str, details)))


def run(*args):
    return subprocess.check_output(args, text=True, env=dict(os.environ, LC_ALL="C"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ninja_deps(build):
    """Ninja consumes GCC .d files. Its binary log retains one dependency set per object."""
    result = {}
    text = run("ninja", "-C", build, "-t", "deps")
    for group in re.split(r"\n\s*\n", text.strip()):
        lines = group.splitlines()
        match = re.fullmatch(r"(.+): #deps (\d+), deps mtime \d+ \((\w+)\)", lines[0])
        require(match, "unrecognized ninja -t deps output", build, lines[0])
        name, count, state = match.groups()
        if not name.endswith(".o"):
            continue
        require(state == "VALID" and len(lines)-1 == int(count) and name not in result,
                "stale, incomplete or duplicate dependency record", build, name, state)
        result[name] = [x.strip() for x in lines[1:]]
    return result


def compiler_options(command, compilers, root, obj):
    args = shlex.split(command)
    # The official ARM preset uses the native triplet spelling after project().
    # Accept it only if it resolves to a compiler already identified by CMake.
    real_compilers={os.path.realpath(c) for c in compilers}
    def matches(arg):
        if arg in compilers: return True
        if arg not in ('aarch64-linux-gnu-g++','aarch64-linux-gnu-gcc'):return False
        exe=shutil.which(arg)
        return bool(exe and os.path.realpath(exe) in real_compilers)
    start = next((i for i, token in enumerate(args) if matches(token)), None)
    require(start is not None, "compiler not found", obj)
    flags = args[start:]
    # Only omit GCC's file-specific output and dependency operands.
    end = flags.index("-MD")
    require(flags[end:-1] == ["-MD", "-MT", obj, "-MF", obj+".d", "-o", obj, "-c"],
            "unexpected compile recipe", obj, flags[end:])
    return tuple(x.replace(root+"/", "$WORK/") for x in flags[:end]), flags[-1]


def sdk_profile(flags):
    """Keep all code-generation flags in order. Record include paths and macros separately."""
    options, includes, defines = [], [], []
    it = iter(flags)
    for f in it:
        if f in ("-I", "-isystem"):
            includes.append((f, os.path.normpath(next(it))))
        elif f.startswith("-I"):
            includes.append(("-I", os.path.normpath(f[2:])))
        elif f.startswith("-D") and f != "-DNDEBUG":
            defines.append(f)
        else:
            options.append(f)
    return dict(flags=options, includes=includes, defines=defines)


def sdk_check(old, new, target):
    a, b = sdk_profile(old), sdk_profile(new)
    require(a["flags"] == b["flags"], "SDK compiler/flags mismatch", target, a["flags"], b["flags"])
    allowed = {"-DS10_SEPARATE_POLICY_GAINS", "-DS10_SPLIT_DRIVERS"}
    require([x for x in b["defines"] if x not in allowed] == a["defines"],
            "SDK definitions mismatch", target, b["defines"])
    extra, removed = [], []
    if target not in ("interface", "rl_deploy"):
        extra = [("-I", "$WORK/src/S10_sdk_deploy/driver_build"),
                 ("-I", "$WORK/build/s10_control_core/private_include")]
        removed = [("-isystem", "$WORK/install/drdds/include/drdds")]
        removed += [item for item in a["includes"] if item[0] == "-isystem"
                    and item[1].endswith(("/include/geometry_msgs", "/include/sensor_msgs"))]
    common_old = [p for p in a["includes"] if p not in removed or p in b["includes"]]
    common_new = [p for p in b["includes"] if p not in extra or p in a["includes"]]
    require(common_old == common_new, "SDK include search order mismatch", target, common_old, common_new)
    return dict(extra_defines=[x for x in b["defines"] if x not in a["defines"]],
                extra_includes=[x for x in b["includes"] if x not in a["includes"]],
                omitted_includes=[x for x in a["includes"] if x not in b["includes"]])


def inventory(root):
    ros, sdk, flags, redirects, links, archives, versions = {}, {}, {}, {}, {}, {}, {}
    archive_files = {}
    for pkg in ("drdds", "s10_sdk_deploy", "s10_control_core"):
        build = root/"build"/pkg
        if pkg == "s10_control_core" and not build.exists():
            continue
        cache = (build/"CMakeCache.txt").read_text()
        original = Path(re.search(r"(?m)^CMAKE_CACHEFILE_DIR:INTERNAL=(.+)$", cache)[1])
        require(original.parts[-2:] == ("build", pkg), "unexpected build layout", original)
        prefix = str(original.parent.parent)
        compilers = re.findall(r"(?m)^CMAKE_C(?:XX)?_COMPILER:[^=]+=(.+)$", cache)
        for file in (build/"CMakeFiles").glob("*/CMake*Compiler.cmake"):
            for lang, ver in re.findall(r'set\(CMAKE_(CXX|C)_COMPILER_VERSION "([^"]+)"\)', file.read_text()):
                require(versions.setdefault(lang, ver) == ver, "mixed compiler versions", root, lang)
        db = json.loads(run("ninja", "-C", build, "-t", "compdb", "-x"))
        deps = ninja_deps(build)
        objects = [e for e in db if e["output"].endswith(".o") and e["command"]]
        require(objects and Counter(x["output"] for x in objects) == Counter(deps.keys()),
                "object rules and VALID dependency records disagree", build)
        owners = defaultdict(list)
        for edge in db:
            out = edge["output"]
            if not edge["command"] or not (out.endswith((".so", ".a")) or out == "rl_deploy"):
                continue
            words = shlex.split(edge["command"])
            linked = [w for w in words if w.endswith(".o")]
            require(linked and (build/out).is_file(), "missing link output or objects", pkg, out)
            require(set(linked) <= deps.keys(), "untracked object in link", pkg, out, set(linked)-deps.keys())
            for obj in linked:
                owners[obj].append(out)
            if out.endswith(".a"):
                members = run("ar", "t", build/out).splitlines()
                require(members == [Path(obj).name for obj in linked], "archive membership", out)
                archive_files[Path(out).name] = build/out
            if out == "rl_deploy":
                for word in words:
                    if word.endswith(".a"):
                        location = os.path.normpath(word).replace(prefix+"/", "")
                        archives[Path(word).name] = root/location if word.startswith("/") else build/word
        for edge in objects:
            obj = edge["output"]
            target = obj.split("CMakeFiles/")[-1].split(".dir/")[0]
            require(len(owners[obj]) == 1 and (build/obj).is_file(), "object link count", pkg, obj, owners[obj])
            output = owners[obj][0]
            key = pkg+"/"+target+".dir"
            opts, source = compiler_options(edge["command"], compilers, prefix, obj)
            require(flags.setdefault(key, opts) == opts, "inconsistent options within target", key)
            def relative(value):
                path = os.path.normpath(original/value)
                return path.removeprefix(prefix+"/")
            inputs = [relative(d) for d in deps[obj] if d.endswith((".cpp", ".cc", ".c", ".cxx", ".C"))]
            src = relative(source)
            require(src in inputs, "compiled input absent from deps", obj, src)
            units = [s for s in inputs if s.startswith(("build/drdds/rosidl_", "src/S10_sdk_deploy/",
                                                       "src/s10_control_core/"))]
            require(units, "no measured inputs", obj)
            if "/Unity/" in src:
                # A .d record collapses repeated inclusions within a single translation unit.
                direct = re.findall(r'(?m)^\s*#\s*include\s*"([^"]+\.(?:c|cpp|cc|cxx|C))"', (root/src).read_text())
                require(Counter(map(relative, direct)) == Counter(units), "Unity membership mismatch", obj)
            else:
                require(units == [src], "unexpected non-unity input", obj, units)
            if pkg == "drdds":
                final = Path(output).stem.removeprefix("lib")
                require(target in (final, final+"_compile"), "incorrect ROSIDL library", obj, output)
                if target != final:
                    redirects[obj] = final
            elif target == "interface":
                require(Path(output).name == "libinterface.a", "interface ownership", obj, output)
            elif target == "rl_deploy":
                require(output == "rl_deploy", "rl_deploy ownership", obj, output)
            else:
                require(output == "libs10_control.a", "control archive ownership", obj, output)
            links[pkg+"/"+obj] = output
            for unit in units:
                require((root/unit).is_file(), "missing source", unit)
                if unit.startswith("build/drdds/rosidl_"):
                    require(pkg == "drdds" and unit not in ros, "duplicate/misplaced ROSIDL input", unit)
                    ros[unit] = (final, key, obj)
                else:
                    require(pkg != "drdds" and unit not in sdk, "duplicate/misplaced SDK input", unit)
                    sdk[unit] = (target, key, obj)
    require("libinterface.a" in archive_files, "missing interface archive")
    for name, built in archive_files.items():
        require(name in archives and digest(built) == digest(archives[name]),
                "linked archive differs from built archive", name)
    require((root/"build/s10_sdk_deploy/rl_deploy").is_file(), "missing SDK executable")
    require(versions.keys() == {"C", "CXX"}, "missing compiler version", versions)
    return dict(ros=ros, sdk=sdk, flags=flags, redirects=redirects, links=links, versions=versions)


def audit(ref, opt):
    a, b = inventory(ref), inventory(opt)
    require(a["versions"] == b["versions"], "compiler versions differ", a["versions"], b["versions"])
    require(len(a["ros"]) == 213 and a["ros"].keys() == b["ros"].keys(),
            "ROSIDL coverage", len(a["ros"]), len(b["ros"]), a["ros"].keys() ^ b["ros"].keys())
    require(len(a["sdk"]) >= 6 and a["sdk"].keys() <= b["sdk"].keys(),
            "SDK coverage", len(a["sdk"]), a["sdk"].keys()-b["sdk"].keys())
    coverage = []
    for path, (target, key, _) in sorted(a["ros"].items()):
        newtarget, newkey, _ = b["ros"][path]
        require(target == newtarget and a["flags"][key] == b["flags"][newkey],
                "ROSIDL link or compile option mismatch", path, target, newtarget, key, newkey)
        require(digest(ref/path) == digest(opt/path), "generated source contents differ", path)
        coverage.append((target, path.removeprefix("build/drdds/")))
    deltas = {}
    for path, (target, key, _) in b["sdk"].items():
        base_target = "interface" if target == "interface" else "rl_deploy"
        old = a["sdk"].get(path, (base_target, f"s10_sdk_deploy/{base_target}.dir", None))
        require((old[0] == "interface") == (target == "interface"), "changed SDK linkage", path)
        deltas[key] = sdk_check(a["flags"][old[1]], b["flags"][key], target)
    private = opt/"build/s10_control_core/private_include/drdds/msg"
    public = Path("build/drdds/rosidl_generator_cpp/drdds/msg")
    copies = sorted(p.relative_to(private).as_posix() for p in private.rglob("*.hpp"))
    require(len(copies) == 66, "private headers", len(copies))
    for rel in copies:
        require((private/rel).read_bytes() == (opt/public/rel).read_bytes() == (ref/public/rel).read_bytes(),
                "header mismatch", rel)
    def sdk_names(paths):
        return sorted(x.removeprefix("src/S10_sdk_deploy/") for x in paths)
    return dict(status="PASS", backend="Ninja", compiler_versions=a["versions"],
                reference_objects=len(a["links"]), candidate_objects=len(b["links"]),
                rosidl_count=len(coverage), rosidl_coverage=coverage,
                rosidl_inputs_by_target=Counter(t for t, _ in coverage),
                original_sdk_sources=sdk_names(a["sdk"]), added_sdk_sources=sdk_names(b["sdk"].keys()-a["sdk"].keys()),
                private_header_checks=copies, redirects=b["redirects"], raw_flags=b["flags"],
                redirected_target_count=len(set(b["redirects"].values())),
                reference_flags=a["flags"], sdk_definition_and_include_changes=deltas,
                reference_links=a["links"], candidate_links=b["links"],
                candidate_inputs={**b["ros"], **b["sdk"]})


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit("usage: python3 ninja_audit.py REF OPT report.json")
    result = audit(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
    text = json.dumps(result, indent=2, sort_keys=True)
    if sys.argv[3] == "-":
        print(text)
    else:
        with Path(sys.argv[3]).open("x", encoding="utf-8") as f:
            f.write(text + "\n")
        print("PASS", *sys.argv[1:3], result["rosidl_count"], "ROSIDL inputs,",
              len(result["original_sdk_sources"]), "original SDK sources,",
              len(result["added_sdk_sources"]), "added sources,", len(result["private_header_checks"]), "private headers")
