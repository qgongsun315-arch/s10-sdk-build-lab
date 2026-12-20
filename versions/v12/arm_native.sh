#!/usr/bin/env bash
# Run from the physical Linux AArch64 host. See arm_notes.md for prerequisites.
set -eo pipefail
kit=$(cd -- "$(dirname -- "$0")" && pwd -P)
if [[ ${1:-} == --container && -e /.dockerenv && -f /out/host.json ]]; then
    mkdir -p "$HOME"
    source /opt/ros/jazzy/setup.bash
fi
exec python3 -B -u - "$kit" "$@" <<'PY'
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import struct
import subprocess as sp
import sys

KIT = Path(sys.argv[1])
ARGS = sys.argv[2:]
REF = 'aebe93a7db39ecfec01af40ba269b8456b733d94'
MIB = 1024 * 1024
ARM = ('aarch64', 'arm64')

def check(ok, reason):
    if not ok:
        raise SystemExit('STOP: ' + reason)

def run(*argv):
    return sp.check_output(argv, text=True, stdin=sp.DEVNULL).strip()

def read(path):
    return Path(path).read_text(errors='replace').strip() if Path(path).is_file() else ''

def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for buf in iter(lambda: f.read(1024 * 1024), b''):
            h.update(buf)
    return h.hexdigest()

def save(path, data):
    with path.open('x') as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write('\n')

def load(path):
    return json.loads(path.read_text())

def elf(path):
    path = Path(path)
    with path.open('rb') as f:
        data = f.read(20)
    check(len(data) == 20 and data[:6] == b'\x7fELF\x02\x01' and
          struct.unpack_from('<H', data, 18)[0] == 183, f'not an AArch64 ELF64 binary: {path}')
    return dict(machine='AArch64', path=str(path.resolve()), sha256=digest(path))

def platform_info():
    check(sys.platform == 'linux' and os.uname().machine == 'aarch64',
          'run on a physical Linux aarch64 machine; cross-builds are excluded')
    cpu = read('/proc/cpuinfo')
    check(not re.search(r'(?im)^\s*(vendor_id|cpu family)\s*:|QEMU|GenuineIntel|AuthenticAMD|hypervisor', cpu),
          'non-native CPU or virtualized CPU markers detected')
    parts = sorted(set(re.findall(r'(?im)^CPU part\s*:\s*(\S+)', cpu)))
    check(parts and re.search(r'(?im)^CPU implementer\s*:', cpu), 'missing Linux ARM CPU identifiers')
    boot = read('/proc/sys/kernel/random/boot_id')
    check(boot, 'cannot correlate container kernel to host boot')
    return dict(arch=os.uname().machine, kernel=os.uname().release, parts=parts,
                boot_sha256=hashlib.sha256(boot.encode()).hexdigest(),
                python=elf('/proc/self/exe'), bash=elf('/bin/bash'))

def host(stock, out):
    info = platform_info()
    check(not os.getenv('QEMU_LD_PREFIX') and not os.getenv('QEMU_CPU') and
          not re.search('qemu|microsoft|wsl', info['kernel'], re.I), 'emulation or WSL environment')
    check(not any(Path(p).exists() for p in ('/.dockerenv', '/run/.containerenv')) and
          not os.getenv('container') and not re.search(r'docker|kubepods|libpod|lxc', read('/proc/1/cgroup')),
          'start this script on the host, outside any container')
    if shutil.which('systemd-detect-virt'):
        v = sp.run(['systemd-detect-virt'], text=True, stdout=sp.PIPE)
        check(v.returncode == 1 and v.stdout.strip() == 'none', 'virtual machine or container reported by systemd')
        info['systemd_detect_virt'] = 'none'
    model = {p: read(p).replace('\x00', ' ').strip() for p in (
        '/sys/firmware/devicetree/base/model', '/sys/firmware/devicetree/base/compatible',
        '/sys/class/dmi/id/sys_vendor', '/sys/class/dmi/id/product_name', '/sys/hypervisor/type')}
    hardware = ' '.join(model.values())
    check(hardware.strip() and not re.search(
        r'qemu|kvm|xen|virtual|vmware|hyper-v|parallels|bochs|linux,dummy-virt|microsoft', hardware, re.I),
        'missing physical board identity or emulated/virtual hardware')
    available = sorted(os.sched_getaffinity(0))
    cpus = available[:4]
    if 'rk3588' in hardware.lower() and set(range(4, 8)) <= set(available):
        cpus = list(range(4, 8))
    if os.getenv('ARM_CPUS'):
        spec = os.environ['ARM_CPUS']
        check(re.fullmatch(r'\d+(,\d+){3}', spec), 'ARM_CPUS must be four comma-separated CPU IDs')
        cpus = sorted(map(int, spec.split(',')))
    check(len(set(cpus)) == 4 and set(cpus) <= set(available), 'four available CPUs required')
    mem = int(os.environ.get('ARM_MEM_MIB', '6144'))
    check(0 < mem <= 8192, 'ARM_MEM_MIB must be positive and at most 8192')
    profile = os.environ.get('LINK_PROFILE', 'auto')
    check(profile in ('auto', 'gold', 'default'), 'LINK_PROFILE must be auto, gold or default')
    check(stock.is_dir() and not out.exists() and out.parent.is_dir(), 'provide a local Git repo and a new output path')
    for parent in (KIT, stock):
        check(parent not in out.parents and out != parent, 'output must be outside both inputs')
    check((KIT/'rerun12.sh').is_file() and (KIT/'S10-build.patch').is_file(), 'missing V12 runner or patch')
    # Pin both the daemon endpoint and the local image. Never pull or build an image.
    for k in ('DOCKER_CONTEXT', 'DOCKER_HOST', 'DOCKER_TLS_VERIFY', 'DOCKER_CERT_PATH'):
        os.environ.pop(k, None)
    sock = Path('/var/run/docker.sock')
    check(sock.is_socket(), 'local Docker Engine socket is required')
    docker = ['docker', '--host', 'unix://' + str(sock)]
    daemon = run(*docker, 'info', '--format', '{{.OSType}} {{.Architecture}} {{.ServerVersion}}').split()
    check(daemon[0] == 'linux' and daemon[1] in ARM, 'Docker Engine is not Linux ARM64')
    tag = os.environ.get('ARM_IMAGE', 'ros:jazzy-ros-base')
    check(not tag.startswith('-'), 'invalid image name')
    image = run(*docker, 'image', 'inspect', '--format', '{{.Os}} {{.Architecture}} {{.Id}}', tag).split()
    check(image[:2] == ['linux', 'arm64'] and re.fullmatch('sha256:[0-9a-f]{64}', image[2]),
          'the existing local image must be linux/arm64')
    opts = ['run', '--pull=never', '--rm', '--platform=linux/arm64', '--runtime=runc',
            '--network=none', '--ipc=private', '--cgroupns=private', '--read-only',
            '--tmpfs=/tmp:rw,exec,nosuid,nodev,mode=1777', '--shm-size=256m',
            '--cap-drop=ALL', '--security-opt=no-new-privileges',
            '--cpuset-cpus=' + ','.join(map(str, cpus)), f'--memory={mem}m', f'--memory-swap={mem}m',
            '--user', f'{os.getuid()}:{os.getgid()}', '--workdir=/kit',
            '-e', 'HOME=/tmp/home', '-e', 'PYTHONDONTWRITEBYTECODE=1', '-e', 'GIT_NO_LAZY_FETCH=1',
            '-e', 'GIT_TERMINAL_PROMPT=0', '-e', 'GIT_CONFIG_COUNT=1', '-e', 'GIT_CONFIG_KEY_0=safe.directory',
            '-e', 'GIT_CONFIG_VALUE_0=/stock', '-e', 'JOBS=4', '-e', 'PENDING_LINK_PROFILE='+profile]
    def bind(path, dest, readonly=True):
        check(not re.search('[,\n\r"]', str(path)), 'unsupported bind mount path')
        opts.extend(['--mount', f'type=bind,src={path},dst={dest}' + (',readonly' if readonly else '')])
    bind(KIT, '/kit')
    bind(stock, '/stock')
    bind(out, '/out', False)
    supplied = {}
    for key, name in [('ARM_NINJA', 'ninja'), ('ARM_GOLD', 'ld.gold')]:
        if os.getenv(key):
            path = Path(os.environ[key]).resolve(strict=True)
            check(os.access(path, os.X_OK), f'{key} must point to an executable')
            supplied[name] = elf(path)['sha256']
            bind(path, '/arm-tools/' + name)
    info.update(hardware=model, cpus=cpus, memory_mib=mem, image=tag, image_id=image[2],
                image_arch=image[1], daemon=daemon, supplied=supplied, source=REF,
                started_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                patch=digest(KIT/'S10-build.patch'), driver=digest(KIT/'arm_native.sh'))
    out.mkdir(mode=0o700)
    save(out/'host.json', info)
    print('Host preflight passed. Four CPU IDs:', cpus, 'memory MiB:', mem, 'image:', image[2])
    sp.run(docker + opts + ['--entrypoint=/bin/bash', image[2], '/kit/arm_native.sh', '--container'], check=True)
    report(out, create=True)

def inside():
    out = Path('/out')
    check(KIT == Path('/kit') and Path('/.dockerenv').is_file() and
          {p.name for p in Path('/sys/class/net').iterdir()} == {'lo'}, 'isolated Docker environment required')
    host_info = load(out/'host.json')
    data = platform_info()
    for field in ('arch', 'parts', 'kernel', 'boot_sha256'):
        check(data[field] == host_info[field], 'host/container disagreement: ' + field)
    data['cpus'] = sorted(os.sched_getaffinity(0))
    check(data['cpus'] == host_info['cpus'] and len(data['cpus']) == 4, 'unexpected CPU affinity')
    memory = read('/sys/fs/cgroup/memory.max') or read('/sys/fs/cgroup/memory/memory.limit_in_bytes')
    check(memory.isdecimal() and int(memory) == host_info['memory_mib'] * MIB, 'unverified cgroup RAM cap')
    data['memory_bytes'] = int(memory)
    data['ros'] = os.environ.get('ROS_DISTRO')
    check(data['ros'] == 'jazzy' and run('dpkg', '--print-architecture') == 'arm64', 'wrong ROS or dpkg architecture')
    check(digest(KIT/'S10-build.patch') == host_info['patch'] and digest(KIT/'arm_native.sh') == host_info['driver'],
          'verification inputs changed')
    os.environ['PATH'] = '/arm-tools:' + os.environ['PATH']
    if 'ld.gold' in host_info['supplied']:
        os.environ['COMPILER_PATH'] = '/arm-tools'
    profile = os.environ['PENDING_LINK_PROFILE']
    if profile == 'auto':
        profile = 'gold' if shutil.which('ld.gold') else 'default'
    linker = 'ld.gold' if profile == 'gold' else 'ld'
    data['link_profile'] = profile
    data['tools'] = {}
    for name in ('gcc', 'g++', 'aarch64-linux-gnu-g++', 'cmake', 'ninja', linker):
        path = shutil.which(name)
        check(path, 'missing local tool: ' + name)
        meta = elf(path)
        if name in host_info['supplied']:
            check(meta['sha256'] == host_info['supplied'][name], 'wrong tool mounted: ' + name)
        meta['version'] = run(path, '--version').splitlines()[0]
        data['tools'][name] = meta
    for compiler in ('gcc', 'g++', 'aarch64-linux-gnu-g++'):
        check(run(compiler, '-dumpmachine').startswith('aarch64-linux-gnu'), 'non-native compiler target')
        resolved = shutil.which(run(compiler, '-print-prog-name=' + linker))
        check(resolved and digest(resolved) == data['tools'][linker]['sha256'], 'compiler linker mismatch')
    data['tools']['cc1plus'] = elf(run('g++', '-print-prog-name=cc1plus'))
    data['tools']['cc1'] = elf(run('gcc', '-print-prog-name=cc1'))
    check(run('git', '-C', '/stock', 'rev-parse', '--verify', REF+'^{commit}') == REF, 'wrong Git revision')
    data['source'] = REF
    save(out/'container.json', data)
    print('Container and compiler preflight passed. Link profile:', profile)
    os.environ.update(JOBS='4', LINK_PROFILE=profile, CCACHE_DISABLE='1', PYTHONHASHSEED='123')
    pairs = out/'pairs'
    ref, opt = pairs/'ref1', pairs/'opt1'
    def execute(log, *cmd):
        print('Running', cmd[1], 'log:', log, flush=True)
        with (out/log).open('xb') as f:
            sp.run(cmd, stdin=sp.DEVNULL, stdout=f, stderr=sp.STDOUT, cwd=KIT, check=True)
    execute('rerun.log', 'bash', KIT/'rerun12.sh', '/stock', pairs)
    execute('probes.log', 'python3', KIT/'ninja_probes.py', ref, opt, '--logs', out/'probes')
    execute('wire.log', 'bash', KIT/'wire10.sh', ref, opt, out/'wire')
    execute('cpp_wire.log', 'python3', KIT/'cpp_wire10.py', ref, opt, out/'wire', out/'cpp_wire')

def report(out, create=False):
    h, c = load(out/'host.json'), load(out/'container.json')
    check(h['arch'] == c['arch'] == 'aarch64' and h['daemon'][1] in ARM and h['image_arch'] == 'arm64',
          'invalid native architecture record')
    check(h['source'] == c['source'] == REF and h['boot_sha256'] == c['boot_sha256'] and
          h['kernel'] == c['kernel'] and h['parts'] == c['parts'], 'kernel or input mismatch')
    check(h['cpus'] == c['cpus'] and len(set(c['cpus'])) == 4 and
          0 < c['memory_bytes'] == h['memory_mib'] * MIB <= 8192 * MIB, 'resource limit mismatch')
    check(h['patch'] == digest(KIT/'S10-build.patch') and h['driver'] == digest(KIT/'arm_native.sh'),
          'use the exact original verification kit')
    paths = [out/x for x in ('host.json', 'container.json', 'rerun.log', 'probes.log',
             'wire.log', 'cpp_wire.log', 'pairs/verdict.json')]
    for subdir, a, b in (('wire', 'ref', 'opt'), ('cpp_wire', 'ref1', 'opt1')):
        left, right = out/subdir/(a+'.json'), out/subdir/(b+'.json')
        payloads = load(left)
        check(len(payloads) == 66 and payloads == load(right), 'inconsistent wire samples: ' + subdir)
        paths.extend([left, right])
    probes = sorted((out/'probes').glob('*.log'))
    check(len(probes) >= 7 and all(p.stat().st_size for p in probes), 'missing probe logs')
    paths += probes
    paths += sorted((out/'pairs/checks').glob('*.json'))
    summary = {'profile': c['link_profile'], 'runs': {}, 'ratios': {}}
    conditions = None
    for n in (1, 2, 3):
        for role in ('ref', 'opt'):
            name = role+str(n)
            w = out/'pairs'/name
            meta = load(w/'metrics.json')
            check(meta['arch'] == 'arm' and meta['distro'] == 'jazzy' and meta['cpus'] == h['cpus']
                  and '-DBUILD_PLATFORM=arm' in meta['argv'], 'architecture/affinity mismatch in ' + name)
            flags = meta['flags']
            check(flags['CMAKE_BUILD_PARALLEL_LEVEL'] == '4' and flags['CCACHE_DISABLE'] == '1' and
                  flags['CMAKE_GENERATOR'] == 'Ninja' and
                  ('-fuse-ld=gold' in (flags.get('CXXFLAGS') or '')) == (c['link_profile'] == 'gold'),
                  'profile mismatch in ' + name)
            current = (meta['argv'], flags, meta['compiler'])
            if conditions is None:
                conditions = current
            check(conditions == current, 'mixed build conditions')
            exe = w/'install/s10_sdk_deploy/lib/s10_sdk_deploy/rl_deploy'
            binary = elf(exe)
            check(binary['sha256'] == meta['inc']['rl_sha256'] != meta['full']['rl_sha256'],
                  'wrong installed executable: ' + name)
            for lib in (w/'install/drdds/lib/libdrdds__rosidl_typesupport_cpp.so',
                        w/'src/S10_sdk_deploy/third_party/onnxruntime/arm/lib/libonnxruntime.so'):
                elf(lib)
                paths.append(lib)
            paths.extend([w/'metrics.json', w/'full.log', w/'inc.log', exe])
            summary['runs'][name] = {'machine': binary['machine'], 'sha256': binary['sha256'],
                                     'full': meta['full']['seconds'], 'inc': meta['inc']['seconds']}
        for prefix in ('inputs', 'payload'):
            check(load(out/f'pairs/checks/{prefix}{n}.json')['status'] == 'PASS', 'audit failure')
    for label, limit in [('full', .20), ('inc', .10)]:
        times = [[summary['runs'][role+str(i)][label] for i in (1, 2, 3)] for role in ('ref','opt')]
        check(all(math.isfinite(t) and t > 0 for row in times for t in row), 'invalid timing')
        ratios = [b/a for a,b in zip(*times)]
        median = statistics.median(times[1])/statistics.median(times[0])
        summary['ratios'][label] = dict(pairs=ratios, ratio_of_medians=median,
                                         pairs_in_bounty=sum(x <= limit for x in ratios))
        print(f'{label}: ratio of medians {median:.3%}, paired ratios', ', '.join(f'{v:.3%}' for v in ratios))
    sums = {str(p.relative_to(out)): digest(p) for p in paths}
    summary['records'] = sums
    if create:
        save(out/'native-report.json', summary)
    else:
        check(load(out/'native-report.json') == summary, 'evidence changed or incomplete')
    print('Native build records checked. This is not a robot or event acceptance result.')

if ARGS == ['--container']:
    inside()
elif len(ARGS) == 2 and ARGS[0] == '--check':
    report(Path(ARGS[1]).resolve(strict=True))
elif len(ARGS) == 2:
    host(Path(ARGS[0]).resolve(strict=True), Path(ARGS[1]).resolve())
else:
    raise SystemExit('Usage: bash arm_native.sh /offline/sdk_deploy /new/output | --check /existing/output')
PY
