"""Settings UI: validation, CSRF/Host guard, secret masking, .env writing. Only touches temp files."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SETTINGS_DIR = os.path.join(HERE, "..", "app", "settings")
sys.path.insert(0, SETTINGS_DIR)
import envfile  # noqa: E402

_spec = importlib.util.spec_from_file_location("settings_app", os.path.join(SETTINGS_DIR, "app.py"))
sapp = importlib.util.module_from_spec(_spec)
sys.modules["settings_app"] = sapp  # Flask finds templates/ through the module
_spec.loader.exec_module(sapp)

HOST = "localhost:8080"


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, ".env")
        with open(self.path, "w") as fh:
            fh.write("# my notes\nUNKNOWN_KEY=keep me\nTZ=UTC\n\nCALLMEBOT_APIKEY=sekret123\nCALLMEBOT_PHONE=15551230000\n")
        p = [mock.patch.object(sapp, "ENV_PATH", self.path),
             mock.patch.object(sapp, "_supervisorctl", lambda *a: "")]
        for x in p:
            x.start()
            self.addCleanup(x.stop)
        self.addCleanup(self.dir.cleanup)
        self.c = sapp.app.test_client()

    def post(self, url="/api/save", body=None, **kw):
        headers = {"X-CSRF-Token": sapp.TOKEN, "Origin": f"http://{HOST}"}
        headers.update(kw.pop("headers", {}))
        return self.c.post(url, json=body, headers=headers, base_url=f"http://{HOST}", **kw)

    def save(self, settings, **extra):
        return self.post(body={"settings": settings, **extra})

    def text(self):
        with open(self.path) as fh:
            return fh.read()


class GuardTest(Base):
    def test_post_without_token_refused(self):  # a cross-site form/fetch cannot know the per-process token
        r = self.c.post("/api/save", data='{"settings":{"TZ":"Europe/Paris"}}', base_url=f"http://{HOST}",
                        headers={"Content-Type": "text/plain", "Origin": "http://evil.example"})
        self.assertEqual(r.status_code, 403)
        self.assertIn("TZ=UTC", self.text())

    def test_foreign_origin_refused_even_with_token(self):
        r = self.post(body={"settings": {"TZ": "Europe/Paris"}}, headers={"Origin": "http://evil.example"})
        self.assertEqual(r.status_code, 403)
        self.assertIn("TZ=UTC", self.text())

    def test_non_json_refused(self):
        r = self.c.post("/api/save", data="x", base_url=f"http://{HOST}",
                        headers={"X-CSRF-Token": sapp.TOKEN, "Content-Type": "text/plain"})
        self.assertEqual(r.status_code, 415)

    def test_dns_rebinding_host_refused_on_get(self):
        self.assertEqual(self.c.get("/", base_url="http://attacker.example:8080").status_code, 400)
        for ok in ("http://192.168.1.5:8080", "http://localhost:8080", "http://[::1]:8080", "http://pi:8080", "http://pi.local:8080"):
            self.assertEqual(self.c.get("/", base_url=ok).status_code, 200, ok)

    def test_valid_request_saves_and_page_has_token_and_headers(self):
        r = self.save({"TZ": "Europe/Paris"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("TZ=Europe/Paris", self.text())
        page = self.c.get("/settings", base_url=f"http://{HOST}")
        self.assertIn(f'<meta name="csrf-token" content="{sapp.TOKEN}">', page.get_data(as_text=True))
        self.assertEqual(page.headers["X-Frame-Options"], "DENY")
        self.assertIn("frame-ancestors 'none'", page.headers["Content-Security-Policy"])


class ValidationTest(Base):
    def test_rejected_values(self):
        bad = {
            "PROBE_INTERVAL_SECONDS": ["nan", "inf", "1e999", "-5", "1"],
            "GATEWAY_IP": ["8.8.8.8", "evil.example", "192.168.1.1\nX=1", "::1"],
            "LAN_SUBNET": ["0.0.0.0/0", "8.8.8.0/24", "10.0.0.0/8", "192.168.1.0/31", "nonsense"],
            "HTTP_TARGETS": ["file:///etc/passwd", "ftp://x", "http://user:pw@x", "javascript:alert(1)"],
            "PING_TARGETS": ["-f", "a b", "$(id)", "x;y", ",".join(f"h{i}.example" for i in range(25))],
            "TZ": ["Not/AZone", "../../etc/passwd"],
            "CALLMEBOT_APIKEY": ['a b', 'x"y', "a=b"],
            "CALLMEBOT_PHONE": ["+1555", "12 34"],
            "SPEEDTEST_SERVER_ID": ["abc", "1;2"],
            "WHATSAPP_PROVIDER": ["evil"],
            "UNKNOWN_KEY": ["x"],
            "PATH": ["/tmp"],
        }
        for key, values in bad.items():
            for v in values:
                with self.subTest(key=key, value=v):
                    r = self.save({key: v})
                    self.assertEqual(r.status_code, 400)
        self.assertEqual(self.text().count("\n"), 6)  # nothing was written

    def test_good_values_are_normalised(self):
        r = self.save({"LAN_SUBNET": "192.168.1.7/24", "GATEWAY_IP": "192.168.1.1", "PING_TARGETS": " 1.1.1.1 , example.com,,",
                       "HTTP_TARGETS": "https://example.com/x?a=1", "PROBE_INTERVAL_SECONDS": "60.0", "SPEEDTEST_SERVER_ID": "1234"})
        self.assertEqual(r.status_code, 200, r.json)
        env = envfile.read(self.path)
        self.assertEqual(env["LAN_SUBNET"], "192.168.1.0/24")
        self.assertEqual(env["PING_TARGETS"], "1.1.1.1,example.com")
        self.assertEqual(env["PROBE_INTERVAL_SECONDS"], "60")

    def test_broken_number_in_env_does_not_lock_the_ui(self):
        with open(self.path, "a") as fh:
            fh.write("PING_COUNT=abc\n")
        self.assertEqual(self.save({"TZ": "Europe/Paris"}).status_code, 400)  # clear message, not a 500


class SecretTest(Base):
    def test_secrets_never_in_page(self):
        page = self.c.get("/settings", base_url=f"http://{HOST}").get_data(as_text=True)
        self.assertNotIn("sekret123", page)
        self.assertNotIn("15551230000", page)
        self.assertNotIn(sapp.MASK, page)  # write-only: not even a mask that could be sent back
        self.assertIn("A value is saved.", page)
        home = self.c.get("/", base_url=f"http://{HOST}").get_data(as_text=True)
        self.assertNotIn(sapp.TOKEN, home)  # the homepage has no POSTs, so no token
        self.assertNotIn(sapp.MASK, home)

    def test_mask_does_not_overwrite_and_blank_clears(self):
        self.assertEqual(self.save({"CALLMEBOT_APIKEY": sapp.MASK, "CALLMEBOT_PHONE": sapp.MASK}).json["saved"], [])
        self.assertIn("CALLMEBOT_APIKEY=sekret123", self.text())
        self.assertEqual(self.save({"CALLMEBOT_APIKEY": ""}).status_code, 200)
        self.assertEqual(envfile.read(self.path)["CALLMEBOT_APIKEY"], "")

    def test_changing_a_secret_restarts_the_monitor(self):  # notifier.py reads it at import
        with mock.patch.object(sapp, "_supervisorctl", lambda *a: "monitor: started") as m:
            r = self.save({"CALLMEBOT_APIKEY": "new_key-1"}, restart=True)
        self.assertEqual(r.json["restarted"], {"monitor": "restarted"})


class XssTest(Base):
    def test_env_values_are_escaped(self):
        with open(self.path, "a") as fh:
            fh.write("PING_TARGETS='\"><script>alert(1)</script>'\nSPEEDTEST_SERVER_ID='\"><img src=x onerror=alert(1)>'\n")
        page = self.c.get("/settings", base_url=f"http://{HOST}").get_data(as_text=True)
        self.assertNotIn("<script>alert(1)", page)
        self.assertNotIn("<img src=x", page)


class RestartTest(Base):
    def test_bad_bodies_and_unknown_names(self):
        for body in ([1], {"containers": "monitor"}, {"containers": [{"a": 1}]}):
            r = self.post("/api/restart", body)
            self.assertIn(r.status_code, (200, 400), body)
        self.assertEqual(self.post("/api/restart", [1]).status_code, 400)
        self.assertEqual(self.post("/api/restart", {"containers": "monitor"}).status_code, 400)
        calls = []
        with mock.patch.object(sapp, "_supervisorctl", lambda *a: calls.append(a) or f"{a[1]}: started"):
            r = self.post("/api/restart", {"containers": [{"a": 1}, "settings", "x; reboot", "lanscan"]})
        self.assertEqual(r.json, {"lanscan": "restarted"})
        self.assertEqual(calls, [("restart", "lanscan")])

    def test_status_ignores_warning_lines_in_supervisorctl_output(self):
        out = ("/usr/local/lib/python3.13/site-packages/supervisor/options.py:13: UserWarning: pkg_resources is deprecated\n"
               "  import pkg_resources\n"
               "monitor                          RUNNING   pid 12, uptime 0:01:00\n"
               "lanscan                          EXITED    Dec 19 04:00 AM\n")
        with mock.patch.object(sapp, "_supervisorctl", lambda *a: out):
            self.assertEqual(sapp.get_status(), {"monitor": "running", "lanscan": "exited"})

    def test_supervisorctl_missing_is_an_error_not_a_crash(self):
        with mock.patch.object(sapp.subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(sapp.get_status(), {})
            self.assertTrue(sapp.restart_programs(["monitor"])["monitor"].startswith("error"))


class WriteFailureTest(Base):
    def test_unwritable_env_gives_json_error(self):
        os.remove(self.path)
        os.mkdir(self.path)  # what docker creates when the bind-mount source file is missing
        r = self.save({"TZ": "Europe/Paris"})
        self.assertEqual(r.status_code, 500)
        self.assertFalse(r.json["ok"])
        self.assertNotIn("Traceback", r.get_data(as_text=True))
        self.assertEqual(self.c.get("/", base_url=f"http://{HOST}").status_code, 200)
        self.assertEqual(self.c.get("/settings", base_url=f"http://{HOST}").status_code, 200)
        self.assertEqual(self.c.get("/api/status", base_url=f"http://{HOST}").status_code, 200)


class HomeTest(Base):
    """Homepage and /api/status: read-only, never raises, no secrets or LAN identities."""
    GET = {"base_url": f"http://{HOST}"}

    def setUp(self):
        super().setUp()
        p = mock.patch.object(sapp, "STARTED", 0)  # container "started long ago": no start-up grace
        p.start()
        self.addCleanup(p.stop)

    def canned(self, **over):
        """Healthy Prometheus answers keyed by the _Q names; over= replaces an answer (None = unreachable, [] = no series)."""
        data = {"fresh": [({}, 1)], "local": [], "fault": [({}, 0)], "all_down": [({}, 0)], "any_up": [({}, 1)],
                "rtt": [({}, 42.4)], "loss": [({}, 0.0)], "gateway": [({"source": "env"}, 1)], "active": [({}, 0)],
                "since": [({}, 7200)], "bytes": [({}, 3.0e8)], "runs": [({}, 3)], "router_list": []}
        data.update(over)
        by_expr = {sapp._Q[k]: v for k, v in data.items()}
        return mock.patch.object(sapp, "_prom", lambda expr: by_expr[expr])

    def status(self, **over):
        with self.canned(**over):
            r = self.c.get("/api/status", **self.GET)
        self.assertEqual(r.status_code, 200)
        return r.get_json()

    def test_home_page_and_headers(self):
        r = self.c.get("/", **self.GET)
        self.assertEqual(r.status_code, 200)
        self.assertIn("Internet Stability Monitor", r.get_data(as_text=True))
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        self.assertIn("default-src 'none'", r.headers["Content-Security-Policy"])
        self.assertIn("connect-src 'self'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.headers["Cache-Control"], "no-store")
        self.assertIn('name="csrf-token"', self.c.get("/settings", **self.GET).get_data(as_text=True))
        self.assertIn('href="/"', self.c.get("/settings", **self.GET).get_data(as_text=True))  # way back home

    def test_post_guards_unchanged(self):
        self.assertEqual(self.c.post("/api/status", json={}, base_url=f"http://{HOST}").status_code, 403)  # no token
        self.assertEqual(self.c.post("/", json={}, headers={"X-CSRF-Token": sapp.TOKEN}, base_url=f"http://{HOST}").status_code, 405)

    def test_prometheus_unreachable_is_unknown_not_error(self):
        with mock.patch.object(sapp.urllib.request, "urlopen", side_effect=OSError("down")):
            r = self.c.get("/api/status", **self.GET)
        d = r.get_json()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(d["status"], {"state": "unknown", "latency_ms": None, "loss_ratio": None, "no_reply": False,
                                       "outage_active": None, "seconds_since_outage": None})
        self.assertEqual(d["setup"]["data"]["state"], "attention")  # container is not new, Prometheus silent
        self.assertEqual(d["setup"]["router"]["state"], "unknown")
        self.assertEqual(d["primary"], "settings")

    def test_just_started_says_it_needs_a_minute(self):
        with mock.patch.object(sapp, "STARTED", sapp.time.time()), self.canned(fresh=[], gateway=[]):
            d = self.c.get("/api/status", **self.GET).get_json()
        self.assertEqual(d["setup"]["data"]["state"], "wait")
        self.assertIn("minute", d["setup"]["data"]["why"])
        self.assertEqual(d["status"]["state"], "unknown")

    def test_healthy(self):
        d = self.status()
        self.assertEqual(d["status"]["state"], "up")
        self.assertEqual(d["status"]["latency_ms"], 42.4)
        self.assertEqual(d["status"]["loss_ratio"], 0.0)
        self.assertEqual(d["status"]["seconds_since_outage"], 7200)
        self.assertEqual([d["setup"][k]["state"] for k in ("router", "data", "speedtest")], ["ok"] * 3)
        self.assertIn("100 MB per run", d["setup"]["speedtest"]["why"])  # 3e8 bytes / 3 runs
        self.assertEqual(d["primary"], "dashboard")

    def test_fault_domains_follow_the_rules(self):
        self.assertEqual(self.status(fault=[({}, 2)])["status"]["state"], "local")
        self.assertEqual(self.status(local=[({}, 1)])["status"]["state"], "local")
        self.assertEqual(self.status(fault=[({}, 1)])["status"]["state"], "isp")
        self.assertEqual(self.status(all_down=[({}, 1)], any_up=[])["status"]["state"], "isp")
        self.assertEqual(self.status(any_up=[], all_down=[], fault=[])["status"]["state"], "unknown")  # never green without data
        stale = self.status(fresh=[({}, 0)])
        self.assertEqual((stale["status"]["state"], stale["status"]["latency_ms"]), ("unknown", None))
        self.assertEqual(stale["setup"]["data"]["state"], "attention")

    def test_failed_probes_say_no_reply_and_missing_ones_no_data(self):
        outage = self.status(rtt=[], loss=[({}, 0.83)], all_down=[({}, 1)], any_up=[])["status"]
        self.assertEqual((outage["state"], outage["latency_ms"], outage["no_reply"]), ("isp", None, True))
        self.assertFalse(self.status(rtt=[], loss=[])["status"]["no_reply"])   # nothing measured yet
        self.assertFalse(self.status(rtt=[], loss=[({}, 0.83)], fresh=[({}, 0)])["status"]["no_reply"])  # old data
        self.assertFalse(self.status()["status"]["no_reply"])                  # a normal reply
        self.assertIn("s.no_reply ? 'No reply' : 'No data yet'", self.c.get("/", **self.GET).get_data(as_text=True))

    def test_no_gateway_needs_attention(self):
        d = self.status(gateway=[])  # .env has no GATEWAY_IP and the monitor found none
        self.assertEqual(d["setup"]["router"]["state"], "attention")
        self.assertIn("local WiFi trouble from an ISP outage", d["setup"]["router"]["why"])
        self.assertEqual(d["primary"], "settings")
        with open(self.path, "a") as fh:
            fh.write("GATEWAY_IP=192.168.1.1\n")
        self.assertEqual(self.status(gateway=[])["setup"]["router"]["state"], "ok")

    def test_speedtest_row_off_and_estimate(self):
        self.assertEqual(self.status(bytes=[], runs=[])["setup"]["speedtest"]["why"].count("90 MB"), 1)  # documented estimate
        with open(self.path, "a") as fh:
            fh.write("LOADTEST_ENABLED=false\n")
        self.assertEqual(self.status()["setup"]["speedtest"]["text"], "Off.")

    def test_no_secret_mac_name_or_ip_in_status(self):
        with open(self.path, "a") as fh:
            fh.write("GATEWAY_IP=192.168.1.1\n")
        gw = [({"source": "env", "ip": "192.168.1.1", "mac": "aa:bb:cc:dd:ee:ff", "name": "Alices-iPhone"}, 1)]
        body = json.dumps(self.status(gateway=gw)) + self.c.get("/", **self.GET).get_data(as_text=True)
        for needle in ("sekret123", "15551230000", sapp.MASK, "aa:bb:cc", "Alices-iPhone", "192.168.1.1"):
            self.assertNotIn(needle, body)

    def test_format_errors_say_how_to_fix(self):
        r = self.save({"CALLMEBOT_PHONE": "+1555"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("6 to 15 digits", r.json["errors"][0])
        self.assertNotIn("invalid format", " ".join(self.save({"SPEEDTEST_SERVER_ID": "abc"}).json["errors"]))

    def test_pages_work_offline_with_their_stylesheet(self):
        css = self.c.get("/static/ui.css", **self.GET)
        self.assertEqual(css.status_code, 200)
        self.assertIn("--healthy", css.get_data(as_text=True))
        for url in ("/", "/settings"):
            r = self.c.get(url, **self.GET)
            self.assertIn("style-src 'self'", r.headers["Content-Security-Policy"])
            page = r.get_data(as_text=True)
            self.assertIn('href="/static/ui.css"', page)
            self.assertNotIn("<link rel=\"preconnect", page)
            self.assertNotRegex(page, r'(src|href)="(https?:)?//(?!localhost:3000/)')  # no CDN or web font: works offline

    def test_options_show_names_but_store_values(self):
        page = self.c.get("/settings", **self.GET).get_data(as_text=True)
        self.assertRegex(page, r'<option value="callmebot"[^>]*>CallMeBot</option>')
        self.assertRegex(page, r'<option value="huawei_hilink"[^>]*>Huawei HiLink</option>')

    def test_foreign_host_refused(self):
        for url in ("/", "/api/status", "/settings"):
            self.assertEqual(self.c.get(url, base_url="http://attacker.example:8080").status_code, 400, url)


class RouterListTest(Base):
    """Optional router device list: the password is write-only and cannot be redirected by someone who does not know it."""
    PW = "Router-Sentinel-pw-4e1"
    GET, canned, status = HomeTest.GET, HomeTest.canned, HomeTest.status

    def setUp(self):
        super().setUp()
        p = mock.patch.object(sapp, "STARTED", 0)
        p.start()
        self.addCleanup(p.stop)

    def store(self):
        with open(self.path, "a") as fh:
            fh.write(f"ROUTER_URL=https://192.168.1.1\nROUTER_PASSWORD={self.PW}\n")

    def test_password_never_returned_by_any_route(self):
        self.store()
        page = self.c.get("/settings", **self.GET).get_data(as_text=True)
        self.assertNotIn(self.PW, page)
        self.assertRegex(page, r'<input[^>]*data-key="ROUTER_PASSWORD"[^>]*value=""')  # write-only: an empty box ...
        self.assertIn('id="s-ROUTER_PASSWORD"', page)  # ... and whether one is saved
        r = self.save({"ROUTER_PASSWORD": self.PW + "-new"})
        self.assertEqual(r.json["saved"], ["ROUTER_PASSWORD"])
        self.assertNotIn(self.PW, r.get_data(as_text=True))
        bad = self.save({"ROUTER_PASSWORD": "it's-" + self.PW})  # cannot be stored: refused, not echoed
        self.assertEqual(bad.status_code, 400)
        self.assertNotIn(self.PW, bad.get_data(as_text=True))
        for state in ("ok", "blocked", "error"):
            body = json.dumps(self.status(router_list=[({"state": state}, 1)]))
            self.assertNotIn(self.PW, body)
        self.assertNotIn(self.PW, self.c.get("/", **self.GET).get_data(as_text=True))
        self.assertNotIn(self.PW, json.dumps(self.post("/api/restart", {"containers": ["lanscan"]}).json))

    def test_target_change_needs_the_password_again(self):
        self.store()
        for change in ({"ROUTER_URL": "https://192.168.1.250"}, {"ROUTER_USER": "other"},
                       {"ROUTER_URL": "https://192.168.1.250", "ROUTER_PASSWORD": sapp.MASK}):
            r = self.save(change)
            self.assertEqual(r.status_code, 400, change)
            self.assertIn("type the router password again", r.json["errors"][0])
        self.assertIn("ROUTER_URL=https://192.168.1.1\n", self.text())          # nothing was written
        r = self.save({"ROUTER_URL": "https://192.168.1.250", "ROUTER_PASSWORD": self.PW})
        self.assertEqual((r.status_code, r.json["saved"]), (200, ["ROUTER_URL"]))  # same password typed: allowed
        self.assertEqual(self.save({"ROUTER_USER": "other", "ROUTER_PASSWORD": ""}).status_code, 200)  # or cleared
        self.assertEqual(envfile.read(self.path)["ROUTER_PASSWORD"], "")
        self.assertEqual(self.save({"ROUTER_URL": "http://192.168.1.2"}).status_code, 200)  # no stored password

    def test_router_url_is_a_private_ip_and_nothing_else(self):
        self.assertEqual(sapp.check_router_url("https://192.168.1.1/"), "https://192.168.1.1")
        self.assertEqual(sapp.check_router_url("http://192.168.1.1:8080"), "http://192.168.1.1:8080")
        for bad in ("ftp://192.168.1.1", "https://8.8.8.8", "https://router.lan", "https://u:p@192.168.1.1",
                    "https://192.168.1.1/api/x", "https://192.168.1.1?a=1", "https://192.168.1.1:port", "192.168.1.1"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                sapp.check_router_url(bad)

    def test_router_settings_restart_only_lanscan(self):
        self.assertEqual(sapp.restarts_for({k: "" for k in ("ROUTER_URL", "ROUTER_TYPE", "ROUTER_USER", "ROUTER_PASSWORD")}),
                         ["lanscan"])
        self.assertIn("ROUTER_PASSWORD", sapp.SECRETS)

    def test_status_row_only_when_configured(self):
        self.assertIsNone(self.status()["setup"]["router_list"])  # off: no series, no row
        blocked = self.status(router_list=[({"state": "blocked"}, 1)])["setup"]["router_list"]
        self.assertEqual((blocked["state"], blocked["text"]), ("attention", "Login refused."))
        self.assertEqual(self.status(router_list=[({"state": "ok"}, 1)])["setup"]["router_list"]["state"], "ok")
        self.assertIsNone(self.status(router_list=None)["setup"]["router_list"])  # Prometheus down: unknown, no row


class EnvfileTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.p = os.path.join(self.d.name, ".env")

    def test_untouched_lines_and_comments_survive(self):
        src = "# head\n\nexport A=1  # c\nB='two words'\nC=\"q\\\"x\"\nweird line\nD=4"
        open(self.p, "w").write(src)
        envfile.write({"D": "5"}, self.p)
        self.assertEqual(open(self.p).read(), src.replace("D=4", "D=5") + "\n")

    def test_awkward_values_round_trip(self):
        vals = {"V1": "a=b", "V2": "x # y", "V3": "$HOME `id` $(id)", "V4": 'say "hi"', "V5": "back\\slash", "V6": "é ü", "V7": ""}
        envfile.write(vals, self.p)
        self.assertEqual(envfile.read(self.p), vals)

    def test_injection_refused(self):
        for k, v in [("A\nB", "x"), ("A=1", "x"), ("PATH", "x"), ("LD_PRELOAD", "x"), ("A", "x\ny"), ("A", "x\ry"), ("A", "it's"), ("A", "x\0"), ("A", "x\x1b[0m")]:
            with self.subTest(k=k, v=v), self.assertRaises(ValueError):
                envfile.write({k: v}, self.p)
        self.assertFalse(os.path.exists(self.p))

    def test_never_truncates_to_empty_on_shorter_content(self):
        open(self.p, "w").write("A=" + "x" * 500 + "\nB=2\n")
        envfile.write({"A": "y"}, self.p)
        self.assertEqual(open(self.p).read(), "A=y\nB=2\n")


if __name__ == "__main__":
    unittest.main()
