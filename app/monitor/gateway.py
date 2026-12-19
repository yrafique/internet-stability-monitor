"""Default-gateway detection: GATEWAY_IP env override, else the kernel route table.

On a Docker bridge network (the default, on Linux as well as Docker Desktop) the
container's default route is Docker's own bridge (e.g. 172.18.0.1), not the home
router. That address always answers, so probing it as the "gateway" would hide
every LAN outage: an auto-detected gateway in Docker's 172.16.0.0/12 pool is
treated as "none found"; set GATEWAY_IP to your router's IP.
"""
import ipaddress
import os
import socket
import struct
from urllib.parse import urlparse

PROC_ROUTE = "/proc/net/route"


def parse_proc_route(text: str) -> str | None:
    """Gateway IP of the preferred (lowest-metric) default route (dest 0.0.0.0, RTF_GATEWAY flag) in /proc/net/route."""
    routes = [(int(f[6]), f[2]) for f in (line.split() for line in text.splitlines()[1:])
              if len(f) >= 7 and f[1] == "00000000" and int(f[3], 16) & 0x2]
    # Gateway column is little-endian hex.
    return socket.inet_ntoa(struct.pack("<L", int(min(routes)[1], 16))) if routes else None


def detect(env: dict | None = None, route_path: str = PROC_ROUTE) -> tuple[str | None, str]:
    """(gateway_ip, source) where source is 'env', 'auto' or 'none'."""
    env = os.environ if env is None else env
    override = (env.get("GATEWAY_IP") or "").strip()
    if override:
        return override, "env"
    try:
        with open(route_path) as fh:
            ip = parse_proc_route(fh.read())
    except OSError:
        ip = None
    # shortcut: host-network installs whose real router sits in 172.16.0.0/12 must set GATEWAY_IP
    if ip and ipaddress.ip_address(ip) in ipaddress.ip_network("172.16.0.0/12"):
        ip = None  # Docker's bridge, not the router
    return (ip, "auto") if ip else (None, "none")


GATEWAY_IP, SOURCE = detect()


def role(target: str) -> str:
    """'gateway' for the gateway target (IP, or a URL/host on it), else 'internet'."""
    if not GATEWAY_IP:
        return "internet"
    host = (urlparse(target).hostname or target) if "://" in target else target  # bare IPv6 keeps its colons
    return "gateway" if host == GATEWAY_IP else "internet"
