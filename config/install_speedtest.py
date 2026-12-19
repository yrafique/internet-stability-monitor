"""Downloads and installs the Ookla Speedtest CLI binary for the current architecture."""
import hashlib
import os
import platform
import sys
import tarfile
import urllib.request

VERSION = "1.2.0"
ARCH = {
    "aarch64": "aarch64", "arm64": "aarch64",
    "x86_64": "x86_64", "amd64": "x86_64",
    "armv7l": "armhf", "armv6l": "armhf",
}.get(platform.machine())
# sha256 of the release tarballs (as published on speedtest.net/apps/cli); bump together with VERSION.
SHA256 = {
    "x86_64": "5690596c54ff9bed63fa3732f818a05dbc2db19ad36ed68f21ca5f64d5cfeeb7",
    "aarch64": "3953d231da3783e2bf8904b6dd72767c5c6e533e163d3742fd0437affa431bd3",
    "armhf": "e45fcdebbd8a185553535533dd032d6b10bc8c64eee4139b1147b9c09835d08d",
}
if ARCH is None:
    sys.exit(f"[install] unsupported architecture {platform.machine()!r} (need amd64, arm64 or armv7)")

url = f"https://install.speedtest.net/app/cli/ookla-speedtest-{VERSION}-linux-{ARCH}.tgz"
print(f"[install] fetching {url}")
urllib.request.urlretrieve(url, "/tmp/st.tgz")
with open("/tmp/st.tgz", "rb") as fh:
    got = hashlib.sha256(fh.read()).hexdigest()
if got != SHA256[ARCH]:
    sys.exit(f"[install] checksum mismatch for {url}: got {got}")
with tarfile.open("/tmp/st.tgz") as tar:
    tar.extract(tar.getmember("speedtest"), "/usr/local/bin", filter="data")
os.chmod("/usr/local/bin/speedtest", 0o755)
os.remove("/tmp/st.tgz")
print(f"[install] speedtest CLI installed for {ARCH}")
