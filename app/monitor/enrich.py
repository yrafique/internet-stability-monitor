"""Resolve IPs/hostnames/URLs to a friendly owner name and reverse-DNS hostname; cached per process."""
import ipaddress
import os
import re
import socket
import threading
from urllib.parse import urlparse

import requests

ENRICH = os.environ.get("ENRICH", "true").lower() in ("1", "true", "yes", "on")

_CACHE: dict[str, tuple[str, str]] = {}
_KNOWN = (
    ("rogers", "Rogers"), ("1e100", "Google"), ("google", "Google"),
    ("cloudflare", "Cloudflare"), ("one.one.one.one", "Cloudflare"),
    ("amazon", "AWS"), ("aws", "AWS"), ("microsoft", "Microsoft"),
    ("akamai", "Akamai"), ("fastly", "Fastly"), ("bell", "Bell"),
    ("comcast", "Comcast"), ("telus", "Telus"), ("quad9", "Quad9"),
)
# Default probe targets: owner must not depend on rDNS/ipinfo answering (both
# can time out at startup or be blocked, which used to yield owner="1").
_WELL_KNOWN = {
    "1.1.1.1": "Cloudflare", "1.0.0.1": "Cloudflare",
    "8.8.8.8": "Google", "8.8.4.4": "Google", "9.9.9.9": "Quad9",
}


def _is_ip(value: str) -> bool:
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def _reverse_dns(ip: str) -> str:
    # No timeout here: the system resolver ignores socket timeouts, and callers never wait on it (peek/warm-up).
    try:
        return socket.gethostbyaddr(ip)[0]
    except Exception:  # noqa: BLE001
        return ""


def _ipinfo_org(ip: str) -> str:
    try:
        resp = requests.get(f"https://ipinfo.io/{ip}/json", timeout=3)
        if resp.ok:
            return resp.json().get("org", "")
    except Exception:  # noqa: BLE001
        pass
    return ""


def _classify(ip: str, host: str) -> str:
    try:
        if ipaddress.ip_address(ip).is_private:
            return "Docker" if ip.startswith(("172.17.", "172.18.", "172.19.")) else "LAN"
    except ValueError:
        pass
    if ip in _WELL_KNOWN:
        return _WELL_KNOWN[ip]
    text = host.lower()
    for needle, name in _KNOWN:
        if needle in text:
            return name
    org = re.sub(r"^AS\d+\s+", "", _ipinfo_org(ip))
    low = org.lower()
    for needle, name in _KNOWN:
        if needle in low:
            return name
    if org:
        return org.split(",")[0][:24]
    if text and not _is_ip(text):
        parts = text.split(".")
        return parts[-2].capitalize() if len(parts) >= 2 else text
    return "unknown"


def meta(target: str) -> tuple[str, str]:
    """Return (hostname, owner) for an IP or hostname. Cached."""
    if not ENRICH:
        return (target, "")
    if target in _CACHE:
        return _CACHE[target]
    try:
        ip = target if _is_ip(target) else socket.gethostbyname(target)
    except Exception:  # noqa: BLE001
        ip = target
    host = _reverse_dns(ip)
    if not host:
        host = target if not _is_ip(target) else ip
    _CACHE[target] = (host, _classify(ip, host or target))
    return _CACHE[target]


_PEEKED: dict[str, str] = {}
_PENDING: set[str] = set()


def peek(target: str) -> str:
    """Owner label that never blocks: the lookup if it already finished, else a
    well-known/"unknown" fallback while a background lookup runs. A resolved name
    is fixed at first use so it never flips mid-run; "unknown" is not cached, so a
    target first seen before enrichment finished changes unknown->name exactly once
    (that starts a new series once, instead of staying "unknown" until restart).
    For probe, deadline and watchdog paths."""
    if target in _PEEKED:
        return _PEEKED[target]
    hit = _CACHE.get(target)
    if hit or not ENRICH or target in _WELL_KNOWN:
        _PEEKED[target] = hit[1] if hit else ("" if not ENRICH else _WELL_KNOWN[target])
        return _PEEKED[target]
    if target not in _PENDING:
        _PENDING.add(target)
        threading.Thread(target=meta, args=(target,), name="enrich", daemon=True).start()
    return "unknown"


def owner(target: str) -> str:
    return meta(target)[1]


def url_owner(url: str) -> str:
    return owner(urlparse(url).hostname or url)
