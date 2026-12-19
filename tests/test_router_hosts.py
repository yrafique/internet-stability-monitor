"""Router device list (router_hosts.py) against a fake HiLink router on 127.0.0.1. No real router is contacted."""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import traceback
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "lanscan"))
import router_hosts as rh  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "router")
LISTS = {"/api/system/HostInfo": "system_HostInfo.json", "/api/lan/HostInfo": "lan_HostInfo.xml",
         "/api/wlan/host-list": "wlan_host-list.xml"}
SENTINEL = "Sentinel-Pw-7f3a9c"
TOKEN_XML = "<response><SesInfo>SessionID=pre-login-session</SesInfo><TokInfo>tok-1234</TokInfo></response>"
OK_XML = "<response>OK</response>"


def _fixture(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return fh.read()


class FakeRouter(BaseHTTPRequestHandler):
    """Behaviour from self.server.mode: login result, list failures. Records every request."""

    def log_message(self, *a):
        pass

    def _send(self, code, body, headers=()):
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body.encode())))
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        srv = self.server
        srv.seen.append(("GET", self.path, self.headers.get("Cookie", "")))
        if self.path == "/api/webserver/SesTokInfo":
            return self._send(500, "") if srv.mode.get("token") == "500" else self._send(200, TOKEN_XML)
        if self.path in LISTS:
            if not srv.logged_in:
                return self._send(200, "<error><code>100003</code><message></message></error>")
            fail = srv.mode.get("lists")
            if fail == "500":
                return self._send(500, "")
            if fail == "garbage" or (fail == "garbage_system" and self.path == "/api/system/HostInfo"):
                return self._send(200, "<<not xml")
            return self._send(200, _fixture(LISTS[self.path]))
        self._send(404, "")

    def do_POST(self):
        srv = self.server
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        srv.seen.append(("POST", self.path, self.headers.get("Cookie", "")))
        srv.bodies.append(body)
        if self.path == "/api/user/login":
            login = srv.mode.get("login", "ok")
            if login == "drop":
                self.close_connection = True
                self.connection.shutdown(2)  # no answer at all
                return None
            if login != "ok":
                return self._send(200, f"<error><code>{login}</code><message></message></error>")
            srv.logged_in = True
            return self._send(200, OK_XML, [("Set-Cookie", "SessionID=logged-in-session; path=/; HttpOnly"),
                                            ("__RequestVerificationToken", "tok-after-login#tok-two")])
        if self.path == "/api/user/logout":
            srv.logged_in = False
            return self._send(200, OK_XML)
        self._send(404, "")


class Base(unittest.TestCase):
    def setUp(self):
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeRouter)
        self.srv.handle_error = lambda *a: None  # the "drop" mode aborts a request on purpose
        self.srv.seen, self.srv.bodies, self.srv.mode, self.srv.logged_in = [], [], {}, False
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.block = os.path.join(self.tmp.name, "router_block.json")
        self.now = 1000.0

    def reader(self, password=SENTINEL, user="admin"):
        return rh.RouterReader("huawei_hilink", self.url, user, password, self.block, clock=lambda: self.now)

    def paths(self):
        return [(m, p) for m, p, _ in self.srv.seen]


READ_SEQUENCE = [("GET", "/api/webserver/SesTokInfo"), ("POST", "/api/user/login"), ("GET", "/api/system/HostInfo"),
                 ("GET", "/api/lan/HostInfo"), ("GET", "/api/wlan/host-list"), ("POST", "/api/user/logout")]


class MergeTest(Base):
    def test_one_entry_per_mac_with_the_documented_rules(self):
        devs = {d["mac"]: d for d in self.reader().poll()}
        self.assertEqual(len(devs), 10)  # the entry without a MAC is dropped; upper-case MACs are merged
        tv = devs["00:00:5e:00:53:01"]
        self.assertEqual(tv, {"mac": "00:00:5e:00:53:01", "ip": "192.168.1.20", "name": "Living-Room-TV", "active": True,
                              "band": "2.4GHz", "vendor_class": "android-dhcp-14"})  # ActualName beats HostName
        self.assertEqual((devs["00:00:5e:00:53:02"]["name"], devs["00:00:5e:00:53:02"]["active"]), ("Pixel-7", False))
        self.assertEqual(devs["aa:bb:cc:00:53:03"]["ip"], "192.168.1.30")       # active owner of a shared address
        self.assertEqual(devs["aa:bb:cc:00:53:04"]["ip"], "")                   # stale lease on the same address
        self.assertEqual(devs["aa:bb:cc:00:53:04"]["name"], "")                 # a MAC written as a name is no name
        self.assertEqual(devs["aa:bb:cc:00:53:05"]["name"], "Hallway-Tablet")   # first real name across the lists
        self.assertEqual((devs["aa:bb:cc:00:53:07"]["ip"], devs["aa:bb:cc:00:53:06"]["ip"]), ("192.168.1.32", ""))
        self.assertEqual((devs["aa:bb:cc:00:53:08"]["band"], devs["aa:bb:cc:00:53:08"]["vendor_class"]), ("", "MSFT 5.0"))
        self.assertEqual((devs["aa:bb:cc:00:53:0a"]["ip"], devs["aa:bb:cc:00:53:0a"]["name"]), ("", ""))  # no address
        sp = devs["aa:bb:cc:00:53:09"]                                          # only in the XML lists
        self.assertEqual((sp["ip"], sp["name"], sp["active"]), ("192.168.1.50", "Kitchen-Speaker", True))
        ips = [d["ip"] for d in devs.values() if d["ip"]]
        self.assertEqual(len(ips), len(set(ips)))
        self.assertTrue(all(";" not in d["ip"] for d in devs.values()))

    def test_fixture_macs_cover_both_kinds(self):
        """Universal MACs with a real vendor prefix (the lookup has something to find), the rest locally administered."""
        devs = [d["mac"] for d in self.reader().poll()]
        universal = [m for m in devs if not int(m[:2], 16) & 2]
        self.assertEqual(universal, ["00:00:5e:00:53:01", "00:00:5e:00:53:02"])
        oui = "/usr/share/nmap/nmap-mac-prefixes"  # in the project image
        if os.path.exists(oui):
            with open(oui, encoding="utf-8", errors="replace") as fh:
                prefixes = {line.split(None, 1)[0].lower() for line in fh if line.strip() and not line.startswith("#")}
            self.assertIn("00005e", prefixes)  # RFC 7042 documentation range, a real IANA prefix

    def test_one_list_unreadable_uses_the_others(self):
        self.srv.mode["lists"] = "garbage_system"
        r = self.reader()
        self.assertEqual(len(r.poll()), 5)  # the MACs of the two XML lists
        self.assertEqual(r.state, "ok")


class ReadOnlyTest(Base):
    def test_only_login_list_gets_and_logout(self):
        self.reader().poll()
        self.assertEqual(self.paths(), READ_SEQUENCE)
        self.assertIn("SessionID=pre-login-session", self.srv.seen[1][2])   # login carries the token-reply session
        self.assertIn("SessionID=logged-in-session", self.srv.seen[2][2])   # lists use the logged-in session
        self.assertFalse(self.srv.logged_in)

    def test_other_paths_and_methods_are_refused_before_sending(self):
        s = rh._HiLinkSession(self.url, 2)
        for path, body in (("/api/wlan/multi-basic-settings", None), ("/api/wlan/basic-settings", None),
                           ("/api/system/HostInfo", "<request/>"), ("/api/user/login", None), ("/api/device/control", "x")):
            with self.assertRaises(ValueError):
                s.call(path, body)
        self.assertEqual(self.srv.seen, [])

    def test_logout_also_after_an_error(self):
        for mode in ("500", "garbage"):
            self.srv.seen.clear()
            self.srv.mode["lists"] = mode
            r = self.reader()
            r.poll()
            self.assertEqual(self.paths()[-1], ("POST", "/api/user/logout"), mode)
            self.assertFalse(self.srv.logged_in, mode)
            self.assertEqual(r.state, "error", mode)  # every list failed

    def test_no_logout_when_no_login_was_sent(self):
        self.srv.mode["token"] = "500"
        r = self.reader()
        r.poll()
        self.assertEqual(self.paths(), [("GET", "/api/webserver/SesTokInfo")])
        self.assertEqual(r.state, "error")


class LockoutTest(Base):
    def test_one_refused_login_stops_all_tries_until_credentials_change(self):
        self.srv.mode["login"] = "108006"
        r = self.reader()
        r.poll()
        self.assertEqual(r.state, "blocked")
        self.assertIn("108006", r.status()["message"])
        self.assertIn("Not trying again", r.status()["message"])
        for _ in range(3):
            self.now += 10 * rh.POLL_SECONDS
            r.poll()
        self.assertEqual(self.paths().count(("POST", "/api/user/login")), 1)
        again = self.reader()                       # a restart with the same credentials
        again.poll()
        self.assertEqual(again.state, "blocked")
        self.assertEqual(self.paths().count(("POST", "/api/user/login")), 1)
        self.srv.mode["login"] = "ok"
        changed = self.reader(password=SENTINEL + "-new")
        changed.poll()                              # new password: exactly one new try
        self.assertEqual(changed.state, "ok")
        self.assertEqual(self.paths().count(("POST", "/api/user/login")), 2)
        self.assertEqual(self.reader(user="other").state, "waiting")  # a different user is a change too

    def test_busy_codes_skip_one_poll_other_codes_block(self):
        for code in ("108003", "100004"):        # already logged in / system busy: the password was not checked
            self.srv.seen.clear()
            self.srv.mode["login"] = code
            r = self.reader()
            r.poll()
            self.assertEqual((r.state, os.path.exists(self.block)), ("error", False), code)
            self.assertIn(code, r.status()["message"])
            r.poll()                              # same poll interval: no second login
            self.assertEqual(self.paths().count(("POST", "/api/user/login")), 1, code)
            self.srv.mode["login"] = "ok"
            self.now += rh.POLL_SECONDS
            r.poll()                              # next interval: one new try
            self.assertEqual((r.state, self.paths().count(("POST", "/api/user/login"))), ("ok", 2), code)
        for code in ("108001", "108002", "108006", "108007", "115002", "125002", "999999"):
            if os.path.exists(self.block):
                os.remove(self.block)
            self.srv.mode["login"] = code
            r = self.reader()
            r.poll()
            self.assertEqual(r.state, "blocked", code)

    def test_no_answer_to_the_login_counts_as_refused(self):
        self.srv.mode["login"] = "drop"
        r = self.reader()
        r.poll()
        self.assertEqual(r.state, "blocked")
        self.assertEqual(self.reader().state, "blocked")

    def test_clearing_the_password_forgets_the_block(self):
        self.srv.mode["login"] = "108006"
        self.reader().poll()
        self.assertTrue(os.path.exists(self.block))
        self.assertIsNone(rh.from_env({"ROUTER_URL": self.url, "ROUTER_PASSWORD": ""}, self.block))
        self.assertFalse(os.path.exists(self.block))

    def test_unreachable_router_is_not_a_refused_login(self):
        r = rh.RouterReader("huawei_hilink", "http://127.0.0.1:9", "admin", SENTINEL, self.block, clock=lambda: self.now)
        r.poll()
        self.assertEqual(r.state, "error")
        self.assertFalse(os.path.exists(self.block))


class PoliteTest(Base):
    def test_one_login_per_poll_interval(self):
        self.assertGreaterEqual(rh.POLL_SECONDS, 300)
        self.assertLessEqual(rh.TIMEOUT, 10)
        r = self.reader()
        first = r.poll()
        self.now += rh.POLL_SECONDS - 1
        self.assertIs(r.poll(), first)              # cached, no request
        self.assertEqual(self.paths().count(("POST", "/api/user/login")), 1)
        self.now += 1
        r.poll()
        self.assertEqual(self.paths().count(("POST", "/api/user/login")), 2)

    def test_last_good_list_kept_when_a_poll_fails(self):
        r = self.reader()
        good = r.poll()
        self.srv.mode["lists"] = "500"
        self.now += rh.POLL_SECONDS
        self.assertEqual(r.poll(), good)
        self.assertEqual(r.state, "error")


class SecretTest(Base):
    def test_password_never_in_output_status_repr_errors_or_files(self):
        seen = []
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            for mode in ({}, {"login": "108006"}, {"login": "drop"}, {"lists": "500"}, {"lists": "garbage"}, {"token": "500"}):
                self.srv.mode = dict(mode)
                if os.path.exists(self.block):
                    os.remove(self.block)
                r = self.reader()
                r.poll()
                seen += [repr(r), str(r.__dict__), json.dumps(r.status())]
                try:
                    rh.fetch_hilink(self.url, "admin", rh._Secret(SENTINEL))
                except Exception as exc:  # noqa: BLE001
                    seen += [str(exc), repr(exc), traceback.format_exc()]
                if os.path.exists(self.block):
                    with open(self.block, encoding="utf-8") as fh:
                        seen.append(fh.read())
            r = rh.RouterReader("huawei_hilink", "http://127.0.0.1:9", "admin", SENTINEL, self.block)
            r.poll()
            seen += [repr(r), json.dumps(r.status()), repr(rh._Secret(SENTINEL)), f"{rh._Secret(SENTINEL)}"]
        seen.append(out.getvalue())
        text = "\n".join(seen)
        self.assertNotIn(SENTINEL, text)
        self.assertIn("<hidden>", text)
        self.assertNotIn(SENTINEL, "".join(self.srv.bodies))  # only the challenge-response digest is sent

    def test_status_has_no_credentials(self):
        r = self.reader()
        r.poll()
        self.assertEqual(set(r.status()), {"type", "state", "message", "devices", "last_ok"})


class OffByDefaultTest(Base):
    def test_nothing_happens_without_url_and_password(self):
        for env in ({}, {"ROUTER_URL": self.url}, {"ROUTER_PASSWORD": SENTINEL}, {"ROUTER_URL": " ", "ROUTER_PASSWORD": SENTINEL}):
            self.assertIsNone(rh.from_env(env, self.block), env)
        self.assertEqual(self.srv.seen, [])
        self.assertEqual(os.listdir(self.tmp.name), [])

    def test_configured_reader_waits_for_its_first_poll(self):
        r = rh.from_env({"ROUTER_URL": self.url, "ROUTER_PASSWORD": SENTINEL}, self.block)
        self.assertEqual((r.kind, r.user, r.state), ("huawei_hilink", "admin", "waiting"))
        self.assertEqual(self.srv.seen, [])  # constructing it sends nothing
        bad = rh.from_env({"ROUTER_URL": self.url, "ROUTER_PASSWORD": SENTINEL, "ROUTER_TYPE": "other"}, self.block)
        self.assertEqual((bad.poll(), bad.state), ([], "error"))  # a hand-edited .env never crashes the scanner
        self.assertEqual(self.srv.seen, [])


if __name__ == "__main__":
    unittest.main()
