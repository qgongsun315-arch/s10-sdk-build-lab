"""Validate the public V14 package and run the archived offline checks."""
import hashlib, subprocess, sys, tempfile, zipfile
from pathlib import Path
root = Path(__file__).resolve().parent
for line in (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
    digest, name = line.split("  ", 1)
    src = (root / name).resolve()
    if root not in src.parents or hashlib.sha256(src.read_bytes()).hexdigest() != digest:
        raise SystemExit("Integrity check failed for " + name)
with tempfile.TemporaryDirectory(prefix="verify-s10-v14-") as temp:
    with zipfile.ZipFile(root / "S10-V14-verification.zip") as z:
        for member in z.namelist():
            if Path(temp).resolve() not in (Path(temp)/member).resolve().parents:
                raise SystemExit("Unexpected archive path")
        z.extractall(temp)
    kit = Path(temp) / "S10-V14-verification"
    if (kit / "v14/S10-build.patch").read_bytes() != (root / "S10-build.patch").read_bytes():
        raise SystemExit("Verified patch mismatch")
    subprocess.run([sys.executable, "-B", str(kit / "check14.py")], cwd=kit, check=True)
