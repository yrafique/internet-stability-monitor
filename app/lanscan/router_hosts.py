"""Optional device list from the home router's admin web API. Read-only, and off unless a URL and password are set.

Only Huawei HiLink routers are implemented. A poll is: GET a session token, POST the login, GET the host lists,
POST the logout (always, also after an error). Any other path is refused before a request is sent: settings
endpoints of these routers return the WiFi keys, and nothing here may change the router.

Safety rules:
- A refused login blocks the reader until the configured type, URL, user or password change (BUSY_CODES only skip a poll). HiLink routers lock
  the admin account after a few wrong passwords, so a wrong password is never tried twice, also not after a restart:
  the block is kept in a small JSON file holding a salted hash of the credentials, never the password.
- A poll runs at most every POLL_SECONDS; every request has a short timeout.
- The password lives in a _Secret, which prints as <hidden>; no message, exception, status or repr contains it.

Merge rule (the three HiLink lists disagree and repeat devices):
- Entries are grouped by MAC (lower case, colon separated); entries without a valid MAC are dropped.
- active: true if any entry of the MAC says Active=1.
- ip: the IPv4 address of the entries (an appended ";fe80::..." part is dropped), taken from the first entry that has
  one, active entries first, then in HOST_LISTS order. One address belongs to one device: an active one, else one
  with a name, else the first in that order; the others lose it (stale leases; the router keeps them for days).
- name: the first ActualName (a name set in the router page), else the first HostName, in the same order; empty
  names and MACs written as names do not count.
- band ("2.4GHz" / "5GHz") and vendor_class (the DHCP vendor class, e.g. "android-dhcp-14"): first non-empty value.
"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import os
import re
import secrets
import ssl
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

import defusedxml.ElementTree as ET

POLL_SECONDS = 300  # a fresh list for every 10-minute LAN scan; at most 12 short admin sessions an hour
TIMEOUT = 5         # seconds per request; the router is one hop away
MAX_BODY = 1 << 20  # a host list is a few kB


class LoginRefused(Exception):
    """The router refused the login, or its answer to the login was unclear: never try these credentials again."""


class LoginBusy(Exception):
    """The router did not check the password (busy / already logged in): try again at the next poll."""


# Login answers that mean "not now", not "wrong password". Every other code, an unknown one or no answer blocks.
#   100004 ERROR_SYSTEM_BUSY - huawei-lte-api huawei_lte_api/enums/client.py (ResponseCodeEnum)
#   108003 ALREADY_LOGIN     - huawei-lte-api huawei_lte_api/enums/user.py (LoginErrorEnum); "already logged in / too
#                              many users" in the project's earlier HiLink sampler
# Blocking, from the same LoginErrorEnum: 108001 USERNAME_WRONG, 108002 PASSWORD_WRONG, 108006 USERNAME_PWD_WRONG,
#   108007 USERNAME_PWD_OVERRUN (too many wrong tries), 115002 USERNAME_PWD_MODIFY; 125001-125003 token/session errors
#   (ResponseCodeEnum) are not documented as busy, so they block too.
BUSY_CODES = {"100004", "108003"}


class ApiError(Exception):
    def __init__(self, code: str):
        super().__init__(f"router API error {code}")
        self.code = code


class _Secret:
    """Holds the password; prints as <hidden> so it cannot leak through a log line, an exception or a repr."""
    __slots__ = ("_value",)

    def __init__(self, value: str):
        self._value = value

    def __repr__(self) -> str:
        return "<hidden>"

    __str__ = __repr__

    def reveal(self) -> str:
        return self._value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # a redirect would send the session elsewhere: refuse it
        return None


def _parse(text: str):
    """HiLink XML: <error><code>N</code> raises ApiError(N), else the root element."""
    root = ET.fromstring(text)
    if root.tag == "error":
        raise ApiError((root.findtext("code") or "?").strip())
    return root


_MAC = re.compile(r"[0-9a-f]{2}(?:[:-][0-9a-f]{2}){5}", re.IGNORECASE)


def _mac(text: str) -> str:
    text = (text or "").strip()
    return text.replace("-", ":").lower() if _MAC.fullmatch(text) else ""


def _ipv4(text: str) -> str:
    for part in (text or "").split(";"):  # "192.168.1.20;fe80::1" -> "192.168.1.20"
        try:
            return str(ipaddress.IPv4Address(part.strip()))
        except ValueError:
            continue
    return ""


def _name(text: str) -> str:
    text = (text or "").strip()
    return "" if not text or _mac(text) else text[:63]


# --- Huawei HiLink ----------------------------------------------------------------------------------------------

HOST_LISTS = ("/api/system/HostInfo", "/api/lan/HostInfo", "/api/wlan/host-list")  # also the merge priority
_TOKEN = "/api/webserver/SesTokInfo"
_GETS = {_TOKEN, *HOST_LISTS}
_POSTS = {"/api/user/login", "/api/user/logout"}


class _HiLinkSession:
    def __init__(self, url: str, timeout: float):
        self.url, self.timeout = url.rstrip("/"), timeout
        handlers = [urllib.request.HTTPCookieProcessor(CookieJar()), _NoRedirect()]
        if self.url.startswith("https:"):  # HiLink routers serve a self-signed certificate
            handlers.append(urllib.request.HTTPSHandler(context=ssl._create_unverified_context()))
        self.opener = urllib.request.build_opener(*handlers)
        self.logout_token = ""
        self.sent_login = False  # from the login POST on, a logout is due whatever happens

    def call(self, path: str, body: str | None = None, token: str = "", cookie: str = ""):
        if path not in (_GETS if body is None else _POSTS):  # read-only by construction
            raise ValueError(f"refusing router request {path}")
        rq = urllib.request.Request(self.url + path, data=body.encode() if body is not None else None,
                                    headers={"Content-Type": "text/xml"})
        if token:
            rq.add_header("__RequestVerificationToken", token)
        if cookie:
            rq.add_header("Cookie", cookie)  # the pre-login session id comes in the token reply, not as a cookie
        with self.opener.open(rq, timeout=self.timeout) as r:
            return r.read(MAX_BODY).decode("utf-8", "replace"), r.headers

    def token(self) -> tuple[str, str]:
        root = _parse(self.call(_TOKEN)[0])
        return (root.findtext("TokInfo") or "").strip(), (root.findtext("SesInfo") or "").strip()

    def login(self, user: str, password: _Secret) -> None:
        tok, ses = self.token()  # a failure up to here sent no password: not a refused login
        h = lambda s: base64.b64encode(hashlib.sha256(s.encode()).hexdigest().encode()).decode()  # noqa: E731
        digest = h(user + h(password.reveal()) + tok)  # password_type 4
        body = ("<?xml version=\"1.0\" encoding=\"UTF-8\"?><request><Username>" + _xml_text(user) +
                f"</Username><Password>{digest}</Password><password_type>4</password_type></request>")
        self.sent_login = True
        try:
            text, headers = self.call("/api/user/login", body, tok, ses)
        except Exception as exc:  # sent, but no answer: it may have counted as a wrong attempt
            raise LoginRefused(f"no answer to the login ({_describe(exc)})") from None
        try:
            root = _parse(text)
        except ApiError as exc:
            if exc.code in BUSY_CODES:
                raise LoginBusy(f"the router is busy or already has an admin session (code {exc.code})") from None
            raise LoginRefused(f"the router refused the login (code {exc.code})") from None
        except Exception:
            raise LoginRefused("unreadable answer to the login") from None
        if (root.text or "").strip() != "OK":
            raise LoginRefused("unexpected answer to the login")
        self.logout_token = (headers.get("__RequestVerificationToken") or "").split("#")[0]

    def logout(self) -> bool:
        tok = self.logout_token or self.token()[0]
        text, _ = self.call("/api/user/logout", "<?xml version=\"1.0\" encoding=\"UTF-8\"?>"
                                                "<request><Logout>1</Logout></request>", tok)
        return (_parse(text).text or "").strip() == "OK"


def _xml_text(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _field(v) -> str:
    return ("1" if v else "0") if isinstance(v, bool) else str(v).strip()


def hilink_hosts(text: str) -> list[dict]:
    """A host list as [{field: text}]. Firmware answers either XML (<response><Hosts><Host><Tag>value</Tag>...) or,
    for /api/system/HostInfo, a JSON list of objects with true/false for flags (made "1"/"0" here, as in the XML)."""
    if text.lstrip()[:1] == "[":
        return [{k: _field(v) for k, v in e.items() if not isinstance(v, (list, dict))}
                for e in json.loads(text) if isinstance(e, dict)]
    return [{c.tag: (c.text or "").strip() for c in host} for host in _parse(text).iter("Host")]


def fetch_hilink(url: str, user: str, password: _Secret, timeout: float = TIMEOUT, raw: dict | None = None) -> list[dict]:
    """Log in, read the host lists, log out; the merged device list. `raw` (tests, captures) receives each list's XML."""
    s = _HiLinkSession(url, timeout)
    lists: dict[str, list[dict]] = {}
    try:
        s.login(user, password)
        for path in HOST_LISTS:
            text = s.call(path)[0]
            if raw is not None:
                raw[path] = text
            try:
                lists[path] = hilink_hosts(text)
            except Exception:  # noqa: BLE001 - a list this model does not have, or cannot be read: use the others
                lists[path] = []
    finally:
        if s.sent_login:
            try:
                out = "ok" if s.logout() else "not confirmed"
            except Exception as exc:  # noqa: BLE001 - the router ends idle sessions itself after a few minutes
                out = _describe(exc)
            if raw is not None:
                raw["logout"] = out
    if not any(lists.values()):
        raise ApiError("no host list answered")
    return merge(lists)


def merge(lists: dict[str, list[dict]]) -> list[dict]:
    """The merge rule in the module docstring; one dict per MAC, in HOST_LISTS order of first appearance."""
    entries = [e for path in HOST_LISTS for e in lists.get(path, [])]
    groups: dict[str, list[dict]] = {}
    for e in entries:
        mac = _mac(e.get("MACAddress") or e.get("MacAddress") or "")
        if mac:
            groups.setdefault(mac, []).append(e)
    devices = []
    for mac, es in groups.items():
        order = [e for e in es if e.get("Active") == "1"] + [e for e in es if e.get("Active") != "1"]
        first = lambda f: next((v for v in map(f, order) if v), "")  # noqa: E731
        devices.append({
            "mac": mac,
            "ip": first(lambda e: _ipv4(e.get("IPAddress") or e.get("IpAddress") or "")),
            "name": first(lambda e: _name(e.get("ActualName", ""))) or first(lambda e: _name(e.get("HostName", ""))),
            "active": any(e.get("Active") == "1" for e in es),
            "band": first(lambda e: e.get("Frequency", "")),
            "vendor_class": first(lambda e: e.get("VendorClassID", "")[:63]),
        })
    owner: dict[str, dict] = {}
    for d in sorted(devices, key=lambda d: (not d["active"], not d["name"])):  # stable: then list order
        if d["ip"] in owner:
            d["ip"] = ""
        elif d["ip"]:
            owner[d["ip"]] = d
    return devices


READERS = {"huawei_hilink": fetch_hilink}  # another router type: one fetch function with the same signature


# --- polling, lockout, status -----------------------------------------------------------------------------------

def _describe(exc: Exception) -> str:
    if isinstance(exc, ApiError):
        return f"code {exc.code}"
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, urllib.error.URLError):
        return f"cannot reach the router ({type(exc.reason).__name__})"
    return type(exc).__name__


class RouterReader:
    def __init__(self, kind: str, url: str, user: str, password: str, block_path: str,
                 poll_seconds: float = POLL_SECONDS, clock=time.monotonic):
        self.kind, self.url, self.user = kind, url, user
        self._password = _Secret(password)
        self.block_path, self.poll_seconds, self.clock = block_path, poll_seconds, clock
        self.devices: list[dict] = []  # last good list; kept when a later poll fails
        self.last_ok: float | None = None  # wall-clock time of the last good poll
        self._last_try: float | None = None
        self.state, self.message = "waiting", "Not read yet."
        if kind not in READERS:  # a hand-edited .env: report it, never crash the scanner
            self.state, self.message = "error", f"Unknown router type. Supported: {', '.join(READERS)}."
        elif self._blocked():
            self.state = "blocked"
            self.message = "A login with these credentials was refused before. Not trying again until they change."

    def __repr__(self) -> str:
        return f"RouterReader({self.kind!r}, {self.url!r}, user={self.user!r}, state={self.state!r})"

    def _fingerprint(self, salt: bytes) -> str:
        key = "\n".join([self.kind, self.url, self.user, self._password.reveal()]).encode()
        return hashlib.pbkdf2_hmac("sha256", key, salt, 100_000).hex()

    def _blocked(self) -> bool:
        try:
            with open(self.block_path, encoding="utf-8") as fh:
                rec = json.load(fh)
            return secrets.compare_digest(rec["fingerprint"], self._fingerprint(bytes.fromhex(rec["salt"])))
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def _block(self, why: str) -> None:
        self.state = "blocked"
        self.message = f"Login failed: {why}. Not trying again until the router user or password is changed in Settings."
        salt = secrets.token_bytes(16)
        try:
            with open(self.block_path, "w", encoding="utf-8") as fh:
                json.dump({"salt": salt.hex(), "fingerprint": self._fingerprint(salt), "reason": why,
                           "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, fh)
        except OSError as exc:
            self.message += f" (could not save the block, {type(exc).__name__}: a restart would try once more)"

    def poll(self) -> list[dict]:
        """The device list; reads the router only when a poll is due and the reader is not blocked."""
        now = self.clock()
        if self.state == "blocked" or self.kind not in READERS or (self._last_try is not None and now - self._last_try < self.poll_seconds):
            return self.devices
        self._last_try = now
        try:
            self.devices = READERS[self.kind](self.url, self.user, self._password)
            self.last_ok = time.time()
            self.state, self.message = "ok", f"{len(self.devices)} devices read."
        except LoginRefused as exc:
            self._block(str(exc))
        except LoginBusy as exc:  # the password was not checked: one more try at the next poll, never sooner
            self.state, self.message = "error", f"Login not done: {exc}. Trying again with the first network scan after {self.poll_seconds:g}s."
        except Exception as exc:  # noqa: BLE001 - unreachable, timeout, odd XML: try again at the next poll
            self.state, self.message = "error", f"Router not read: {_describe(exc)}. Trying again with the first network scan after {self.poll_seconds:g}s."
        return self.devices

    def status(self) -> dict:
        return {"type": self.kind, "state": self.state, "message": self.message,
                "devices": len(self.devices), "last_ok": self.last_ok}


def from_env(environ, block_path: str) -> RouterReader | None:
    """None (feature off) unless ROUTER_URL and ROUTER_PASSWORD are set. Turning it off also forgets a block, so
    clearing the password and entering it again is the way to retry the same credentials."""
    url, password = environ.get("ROUTER_URL", "").strip(), environ.get("ROUTER_PASSWORD", "")
    if not url or not password:
        try:
            os.remove(block_path)
        except OSError:
            pass
        return None
    return RouterReader(environ.get("ROUTER_TYPE", "").strip() or "huawei_hilink", url,
                        environ.get("ROUTER_USER", "").strip() or "admin", password, block_path)
