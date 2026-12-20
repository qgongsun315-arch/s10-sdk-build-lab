#!/usr/bin/env python3
"""Audit two S10 Unix Makefiles colcon builds in the original build environment.

python3 -B make_audit.py REF OPT report.json
Use '-' for JSON on stdout. No CMake, compiler, Make or test executable is run.
An existing build tree, compiler depfiles and matching binutils are required.
"""
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import struct
import subprocess
import sys


def require(condition, *details):
    if not condition:
        raise ValueError(" ".join(map(str, details)))


def run(*args):
    return subprocess.check_output(args, text=True, env=dict(os.environ, LC_ALL="C"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def package_path(root, build_prefix, item):
    """Map paths in the generated Makefiles onto this copy of the workspace."""
    rel = Path(os.path.normpath(item)).relative_to(build_prefix)
    file = root / rel
    require(file.is_file() and file.resolve().is_relative_to(root), "not a local file", rel)
    return file


def verify_install(built, installed, arch):
    """CMake changes the library's RUNPATH during install. Verify the ELF build
    ID, all executable sections and direct dependencies independently.
    """
    def details(path):
        data = path.read_bytes()
        require(data[:6] == b"\x7fELF\x02\x01", "not a 64-bit little-endian ELF", path)
        machine, = struct.unpack_from("<H", data, 18)
        require(machine == {"arm": 183, "x86": 62}[arch], "wrong ELF architecture", path)
        offset, = struct.unpack_from("<Q", data, 40)
        size, count = struct.unpack_from("<HH", data, 58)
        require(size == 64 and offset+size*count <= len(data), "invalid section table", path)
        code = {}
        for idx in range(count):
            _, kind, flags, _, pos, length = struct.unpack_from("<IIQQQQ", data, offset+idx*size)
            if flags & 4 and kind == 1:  # SHF_EXECINSTR, SHT_PROGBITS
                require(pos+length <= len(data), "short executable section", path)
                code[idx] = hashlib.sha256(data[pos:pos+length]).hexdigest()
        notes = re.findall(r"Build ID: ([0-9a-fA-F]+)", run("readelf", "-n", path))
        require(code and len(notes) == 1, "missing code or ELF build ID", path)
        needed = re.findall(r"Shared library: \[([^\]]+)\]", run("readelf", "-d", path))
        return dict(elf_machine=machine, build_id=notes[0], needed=needed, code_sha256=code)
    result = details(built)
    require(result == details(installed), "ELF install mismatch", installed)
    return result


def compiler_flags(argv, actual, pkg, target, cache, prefix):
    # Consume only the known compiler-slot launcher. Reject other wrappers.
    if argv[0] == "python3":
        require(argv[1:4] == ["-S", str(prefix/"src"/pkg/"slots.py"), str(actual/"..")]
                and argv[4].isdecimal() and int(argv[4]) > 0, "unknown launcher", argv[:6])
        argv = argv[5:]
    lang = "CXX" if "$(CXX_FLAGS)" in argv else "C"
    require(argv[1:4] == ["$("+lang+"_"+v+")" for v in ("DEFINES","INCLUDES","FLAGS")],
            "unknown compiler variable order", target)
    expected = cache["CMAKE_"+lang+"_COMPILER"]
    compiler = argv[0]
    if compiler != expected:
        triplet = "aarch64-linux-gnu-" + ("g++" if lang=="CXX" else "gcc")
        require(Path(compiler).name == triplet and shutil.which(compiler)
                and os.path.samefile(shutil.which(compiler), expected), "compiler mismatch", compiler, expected)
    variables = dict(re.findall(r"(?m)^((?:C|CXX)_(?:DEFINES|INCLUDES|FLAGS)) *= *(.*)$",
                                (target/"flags.make").read_text()))
    opts = [expected]
    for var in argv[1:4]:
        opts.extend(shlex.split(variables[var[2:-1]]))
    return tuple(x.replace(str(prefix)+"/", "$WORK/") for x in opts), argv[4:]


def make_objects(build, actual, pkg, cache):
    """Join each Make object recipe with the depfile it actually produced."""
    records = {}
    prefix = actual.parent.parent
    for recipe in sorted(build.glob("**/CMakeFiles/*.dir/build.make")):
        target = recipe.parent
        cwd = target.parent.parent.relative_to(build)
        for line in recipe.read_text().splitlines():
            if not line.startswith("\t") or " -MD " not in line:
                continue
            argv = shlex.split(line)
            if cwd.parts:
                require(argv[:3] == ["cd",str(actual/cwd),"&&"],"unexpected recipe cwd",target)
                argv = argv[3:]
            flags, tail = compiler_flags(argv, actual, pkg, target, cache, prefix)
            obj = tail[2]
            require(obj not in records and Path(obj).parent.is_relative_to(target.relative_to(build)),
                    "duplicate or misplaced recipe", obj)
            out = str(Path(obj).relative_to(cwd))
            require(tail[:-1] == ["-MD","-MT",obj,"-MF",out+".d","-o",out,"-c"],
                    "unexpected output/dependency operands", obj, tail)
            require("\n"+obj+": " in recipe.read_text(), "missing Make target", obj)
            depfile = build/(obj+".d")
            deptext = depfile.read_text().replace("\\\n"," ")
            rule, sep, body = deptext.partition(":")
            require(sep and rule == obj and len(deptext.splitlines()) == 1, "depfile target", obj)
            # GCC emits escaped spaces in Make prerequisites. This reads
            # the dependency list, never shell commands from the build.
            deps = shlex.split(body) if "\\" in body else body.split()
            source = os.path.normpath(actual/cwd/tail[-1])
            paths = [os.path.normpath(actual/cwd/value) for value in deps]
            require(source in paths, "compiler input absent from depfile", source)
            for value in paths:
                if value.startswith(str(prefix)+"/"):
                    dep = package_path(build.parent.parent, prefix, value)
                    require(dep.stat().st_mtime_ns <= (build/obj).stat().st_mtime_ns,
                            "workspace input newer than object", value, obj)
            records[obj] = (target.name[:-4], flags, source, paths)
    files = {str(p.relative_to(build)) for p in build.glob("**/CMakeFiles/*.dir/**/*.o")}
    depobjs = {str(p.relative_to(build))[:-2] for p in build.glob("**/CMakeFiles/*.dir/**/*.o.d")}
    require(records and files == records.keys() == depobjs, "Make, objects and dependency files disagree",
            pkg, files ^ records.keys(), files ^ depobjs)
    return records


def read_links(root, build, actual, pkg, objects, arch, archives, archive_files, products):
    owners = defaultdict(list)
    prefix = actual.parent.parent
    for cmd in sorted(build.glob("**/CMakeFiles/*.dir/link.txt")):
        cwd = cmd.parent.parent.parent.relative_to(build)
        lines = [shlex.split(line) for line in cmd.read_text().splitlines() if line.strip()]
        argv = lines[0]
        require(not any(a.startswith("@") for a in argv), "unexpanded link response file", cmd)
        is_archive = argv[1] in ("qc", "qcs", "rcs")
        out = argv[2] if is_archive else argv[argv.index("-o")+1]
        name = str(cwd/out)
        file = package_path(root, prefix, actual/name)
        linked = [str(cwd/a) for a in argv if a.endswith(".o")]
        require(linked and set(linked) <= objects.keys(), "untracked object in link", name)
        for obj in linked:
            owners[obj].append(name)
        if is_archive:
            require(len(lines)==2 and lines[1][1:]==[out] and file.name not in archive_files,
                    "unexpected archive recipe", name)
            members = run("ar","t",file).splitlines()
            require(members == [Path(x).name for x in linked] and len(set(members))==len(members),
                    "archive membership", name)
            for member, obj in zip(members,linked):
                require(subprocess.check_output(["ar","p",file,member])==(build/obj).read_bytes(),
                        "stale archive member", name, member)
            archive_files[file.name] = file
            continue
        require(len(lines)==1, "unexpected link steps", cmd)
        if out == "rl_deploy":
            for arg in argv:
                if arg.endswith(".a"):
                    key = Path(arg).name
                    require(key not in archives, "duplicate linked archive", key)
                    archives[key] = package_path(root, prefix, actual/cwd/arg)
        else:
            require(pkg == "drdds" and name.endswith(".so"), "unexpected link product", name)
        installed = list((root/"install"/pkg).rglob(file.name))
        require(len(installed)==1 and file.name not in products, "installed ELF missing or ambiguous", name)
        products[file.name] = verify_install(file,installed[0],arch)
        if out=="rl_deploy":
            require(digest(file)==digest(installed[0]),"SDK installed binary differs",name)
    for obj in objects:
        require(len(owners[obj])==1, "object ownership", obj, owners[obj])
    return owners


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
    archive_files, products = {}, {}
    cfg = (root/"build/s10_sdk_deploy/CMakeCache.txt").read_text()
    arch = re.search(r"(?m)^BUILD_PLATFORM:STRING=(arm|x86)$",cfg)[1]
    for pkg in ("drdds", "s10_sdk_deploy", "s10_control_core"):
        build = root/"build"/pkg
        if pkg == "s10_control_core" and not build.exists():
            continue
        cache = dict(re.findall(r"(?m)^([A-Za-z0-9_]+):\w+=(.*)$",(build/"CMakeCache.txt").read_text()))
        require(cache["CMAKE_GENERATOR"]=="Unix Makefiles", "expected Unix Makefiles", pkg)
        actual = Path(cache["CMAKE_CACHEFILE_DIR"])
        require(actual.parts[-2:]==("build",pkg), "unexpected CMake directory", actual)
        prefix = actual.parent.parent
        for file in (build/"CMakeFiles").glob("*/CMake*Compiler.cmake"):
            for lang, ver in re.findall(r'set\(CMAKE_(CXX|C)_COMPILER_VERSION "([^"]+)"\)', file.read_text()):
                require(versions.setdefault(lang, ver) == ver, "mixed compiler versions", root, lang)
        objects = make_objects(build,actual,pkg,cache)
        owners = read_links(root,build,actual,pkg,objects,arch,archives,archive_files,products)
        for obj,(target,opts,source,paths) in objects.items():
            output=owners[obj][0]
            key = pkg+"/"+target+".dir"
            require(flags.setdefault(key,opts)==opts, "inconsistent options within target",key)
            if pkg != "drdds":
                require([s for s in opts if s.startswith("-O")]==["-O3"] and "-DNDEBUG" in opts
                        and "-fPIC" in opts and any(f in opts for f in ("-std=gnu++17","-std=c++17")),
                        "control target must retain Release, -O3, PIC and C++17", key, opts)
            def relative(value):
                return os.path.normpath(actual/value).removeprefix(str(prefix)+"/")
            src=relative(source)
            inputs=[relative(path) for path in paths if path.endswith((".cpp",".cc",".c",".cxx",".C"))]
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
    expected = {"libinterface.a"}
    if (root/"build/s10_control_core").is_dir():
        expected.add("libs10_control.a")
        for name in expected:
            require(archives.get(name)==root/"install/s10_control_core/lib"/name, "wrong installed archive",name)
    require(archive_files.keys()==archives.keys()==expected, "archive link set",archives.keys())
    require(len(products)==12 and "rl_deploy" in products, "expected 11 ROS libraries and one SDK executable")
    for name, built in archive_files.items():
        require(name in archives and digest(built) == digest(archives[name]),
                "linked archive differs from built archive", name)
    require((root/"build/s10_sdk_deploy/rl_deploy").is_file(), "missing SDK executable")
    require(versions.keys() == {"C", "CXX"}, "missing compiler version", versions)
    return dict(ros=ros, sdk=sdk, flags=flags, redirects=redirects, links=links, versions=versions, products=products, arch=arch)


def audit(ref, opt):
    a, b = inventory(ref), inventory(opt)
    require(a["versions"] == b["versions"], "compiler versions differ", a["versions"], b["versions"])
    require(a["arch"]==b["arch"] and a["products"].keys()==b["products"].keys(),"ELF product set")
    for key,info in a["products"].items():
        require(info["needed"]==b["products"][key]["needed"], "changed DT_NEEDED", key)
    require(len(a["ros"]) == 213 and a["ros"].keys() == b["ros"].keys(),
            "ROSIDL coverage", len(a["ros"]), len(b["ros"]), a["ros"].keys() ^ b["ros"].keys())
    require(len(a["sdk"]) == 6 and a["sdk"].keys() <= b["sdk"].keys(),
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
    return dict(status="PASS", backend="Unix Makefiles", compiler_versions=a["versions"],
                arch=a["arch"], reference_elf=a["products"], candidate_elf=b["products"],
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
        raise SystemExit("usage: python3 make_audit.py REF OPT report.json")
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
