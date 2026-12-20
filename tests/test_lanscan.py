"""Run from the repo root with tests/run_unit.sh (throwaway container, tmpfs /data)."""
import os
import sys
import unittest

# Refuse to run against a live data volume (tests/run_unit.sh mounts an empty tmpfs at /data).
if os.environ.get("ISM_TEST_ALLOW_DATA") != "1" and any(
    os.path.exists(p) for p in ("/data/outages.jsonl", "/data/prometheus/wal", "/data/prometheus/chunks_head")
):
    sys.exit("refusing to run: /data holds real monitor data; use tests/run_unit.sh (or set ISM_TEST_ALLOW_DATA=1)")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "lanscan"))

import nmap  # noqa: E402

import lanscan  # noqa: E402

FIXTURE = """<?xml version="1.0"?>
<nmaprun scanner="nmap" args="nmap -sn" start="1" version="7.95">
<host><status state="up" reason="echo-reply"/><address addr="192.168.1.1" addrtype="ipv4"/>
<hostnames><hostname name="router.lan" type="PTR"/></hostnames><times srtt="2500" rttvar="1" to="100000"/></host>
<host><status state="up" reason="arp-response"/><address addr="192.168.1.20" addrtype="ipv4"/>
<address addr="AA:BB:CC:DD:EE:FF" addrtype="mac" vendor="Acme"/><hostnames/></host>
<host><status state="down" reason="no-response"/><address addr="192.168.1.99" addrtype="ipv4"/></host>
<runstats><finished time="1" timestr="now" elapsed="1" summary="x" exit="success"/><hosts up="2" down="1" total="3"/></runstats>
</nmaprun>"""


class SubnetTest(unittest.TestCase):
    def test_env_wins(self):
        self.assertEqual(lanscan.resolve_subnet("10.1.2.7/24", "192.168.1.1", "1.1.1.0/24"), ("10.1.2.0/24", "LAN_SUBNET"))

    def test_gateway_ip_is_slash24(self):
        self.assertEqual(lanscan.resolve_subnet("", "192.168.1.1", "1.1.1.0/24"), ("192.168.1.0/24", "GATEWAY_IP"))

    def test_route_fallback(self):
        self.assertEqual(lanscan.resolve_subnet(" ", "", "172.18.0.0/24"), ("172.18.0.0/24", "container route"))

    def test_detect_subnet_of_default_route_interface(self):
        from unittest import mock
        out = "default via 172.18.0.1 dev eth0\n10.9.0.0/24 dev eth1 scope link\n172.18.0.0/16 dev eth0 scope link src 172.18.0.2\n"
        with mock.patch.object(lanscan.subprocess, "check_output", return_value=out):
            self.assertEqual(lanscan._detect_lan_subnet(), "172.18.0.0/16")

    def test_route_fallback_narrows_a_big_bridge_to_our_own_24(self):
        orig = lanscan._OWN_IPS
        lanscan._OWN_IPS = {"172.18.0.2"}
        try:
            self.assertEqual(lanscan.resolve_subnet("", "", "172.18.0.0/16"), ("172.18.0.0/24", "container route"))
        finally:
            lanscan._OWN_IPS = orig

    def test_only_private_sane_subnets(self):
        for env, gw in [("0.0.0.0/0", ""), ("8.8.8.0/24", ""), ("10.0.0.0/8", ""), ("192.168.0.0/31", ""),
                        ("192.168.1.5", ""), ("2001:db8::/64", ""), ("169.254.0.0/24", ""), ("", "8.8.8.8"), ("", "nonsense")]:
            with self.subTest(env=env, gw=gw), self.assertRaises(ValueError):
                lanscan.resolve_subnet(env, gw, "")
        self.assertEqual(lanscan.resolve_subnet("172.20.0.0/20", "", "")[0], "172.20.0.0/20")

    def test_rejected_setting_falls_through_to_next_source(self):
        from unittest import mock
        with mock.patch.dict(os.environ, {"LAN_SUBNET": "0.0.0.0/0", "GATEWAY_IP": "192.168.1.1"}), \
                mock.patch.object(lanscan, "_detect_lan_subnet", return_value="172.18.0.0/24"):
            self.assertEqual(lanscan._initial_subnet(), ("192.168.1.0/24", "GATEWAY_IP"))
        with mock.patch.dict(os.environ, {"LAN_SUBNET": "8.8.8.0/24", "GATEWAY_IP": "9.9.9.9"}), \
                mock.patch.object(lanscan, "_detect_lan_subnet", return_value="1.1.1.0/24"):
            self.assertEqual(lanscan._initial_subnet(), ("", "none"))  # nothing acceptable: scan nothing

    def test_ports_cannot_inject_nmap_options(self):
        self.assertEqual(lanscan._safe_ports("22,80,8000-8100"), "22,80,8000-8100")
        for bad in ["22 --script=x", "22,-oN /tmp/x", "", "22;id", "$(id)"]:
            self.assertEqual(lanscan._safe_ports(bad), lanscan.DEFAULT_PORTS)

    def test_bad_env_raises(self):
        with self.assertRaises(ValueError):
            lanscan.resolve_subnet("nonsense", "", "")


class ParseTest(unittest.TestCase):
    def test_discovery(self):
        nm = nmap.PortScanner()
        nm.analyse_nmap_xml_scan(FIXTURE)
        nm.get_nmap_last_output = lambda: FIXTURE  # analyse_* does not store the raw XML
        d = lanscan._parse_discovery(nm)
        self.assertEqual(set(d), {"192.168.1.1", "192.168.1.20"})  # down host dropped
        self.assertEqual(d["192.168.1.1"]["mac"], "")  # NAT: no MAC, no failure
        self.assertEqual(d["192.168.1.1"]["vendor"], "")
        self.assertEqual(d["192.168.1.1"]["hostname"], "router.lan")
        self.assertAlmostEqual(d["192.168.1.1"]["rtt_ms"], 2.5)
        self.assertEqual(d["192.168.1.20"]["mac"], "aa:bb:cc:dd:ee:ff")
        self.assertEqual(d["192.168.1.20"]["vendor"], "Acme")
        self.assertEqual(d["192.168.1.20"]["hostname"], "192.168.1.20")

    def test_dot_hostname_is_no_name(self):
        nm = nmap.PortScanner()
        nm.analyse_nmap_xml_scan(FIXTURE.replace('<hostname name="router.lan" type="PTR"/>', '<hostname name="." type="PTR"/>'))
        nm.get_nmap_last_output = lambda: FIXTURE
        self.assertEqual(lanscan._parse_discovery(nm)["192.168.1.1"]["hostname"], "192.168.1.1")  # like any unnamed host

    def test_ptr_names(self):
        sl = FIXTURE.replace('<hostnames/></host>', '<hostnames><hostname name="." type="PTR"/></hostnames></host>')
        nm = nmap.PortScanner()
        nm.analyse_nmap_xml_scan(sl)
        self.assertEqual(lanscan._parse_ptr(nm), {"192.168.1.1": "router.lan"})  # "." and unnamed dropped


class ScanFailureTest(unittest.TestCase):
    def test_failed_discovery_keeps_last_snapshot(self):
        from prometheus_client import REGISTRY

        class Broken:
            def scan(self, **kw):
                raise nmap.PortScannerError("nmap: socket troubles")

        self.assertIsNone(lanscan._nmap_discovery(Broken()))  # failure, not an empty LAN
        lanscan.DEVICES_TOTAL.set(7)
        lanscan.LAST_SUCCESS.set(123)
        orig = lanscan._nmap_discovery
        lanscan._nmap_discovery = lambda nm: None
        try:
            lanscan._scan_once()
        finally:
            lanscan._nmap_discovery = orig
        self.assertEqual(REGISTRY.get_sample_value("lan_devices_total"), 7)
        self.assertEqual(REGISTRY.get_sample_value("lan_scan_success"), 0)
        self.assertEqual(REGISTRY.get_sample_value("lan_scan_last_success_unixtime"), 123)


class ScanOnceTest(unittest.TestCase):
    def _run(self, devices, subnet="192.168.1.0/24", details=None):
        from unittest import mock
        with mock.patch.object(lanscan, "LAN_SUBNET", subnet), \
                mock.patch.object(lanscan, "_nmap_discovery", lambda nm: devices), \
                mock.patch.object(lanscan, "_nmap_details", lambda nm, ips: details or {}):
            lanscan._scan_once()

    @staticmethod
    def _info():
        from prometheus_client import REGISTRY
        return [s.labels for m in REGISTRY.collect() if m.name == "lan_device_info" for s in m.samples]

    @staticmethod
    def _dev(ip, hostname, mac=""):
        return {ip: {"mac": mac, "vendor": "", "hostname": hostname, "rtt_ms": 1.0, "up": True}}

    def test_one_series_per_device_even_when_its_type_changes_between_scans(self):
        ports = {"192.168.1.5": {"ports": [{"port": "80", "service": "http", "product": ""}], "os_family": ""}}
        self._run(self._dev("192.168.1.5", "192.168.1.5"), details=ports)
        self.assertEqual([l["device_type"] for l in self._info()], ["Web Device"])
        self._run(self._dev("192.168.1.5", "192.168.1.5"))  # next scan: nmap found no ports this time
        self.assertEqual([l["device_type"] for l in self._info()], ["Unknown"])  # replaced, not added

    def test_mac_style_name_is_shown_as_mac_not_as_hostname(self):
        from unittest import mock
        with mock.patch.object(lanscan, "_oui_db", {"aa:bb:cc": "Acme Corp"}):
            self._run({**self._dev("192.168.1.6", "AA-AA-AA-AA-AA-01"), **self._dev("192.168.1.7", "AA-BB-CC-00-11-22")})
        by_ip = {l["ip"]: l for l in self._info()}
        private = by_ip["192.168.1.6"]  # 0xAA has the locally-administered bit: a randomised "private address"
        self.assertEqual((private["hostname"], private["mac"], private["vendor"], private["device_type"]),
                         ("", "aa:aa:aa:aa:aa:01", "Randomized MAC", "Mobile Device"))
        real = by_ip["192.168.1.7"]
        self.assertEqual((real["hostname"], real["mac"], real["vendor"]), ("", "aa:bb:cc:00:11:22", "Randomized MAC"))
        # 0xAA also has the local bit; a globally administered one is looked up in the OUI table:
        with mock.patch.object(lanscan, "_oui_db", {"a8:bb:cc": "Acme Corp"}):
            self._run(self._dev("192.168.1.8", "A8-BB-CC-00-11-22"))
        self.assertEqual(self._info()[0]["vendor"], "Acme Corp")

    def test_scan_does_not_say_arp_is_available_for_router_supplied_macs(self):
        from prometheus_client import REGISTRY
        self._run(self._dev("192.168.1.6", "AA-AA-AA-AA-AA-01"))
        self.assertEqual(REGISTRY.get_sample_value("lan_scan_info", {"subnet": "192.168.1.0/24", "source": lanscan.SUBNET_SOURCE,
                                                                     "mac_available": "false"}), 1)

    def test_name_decides_the_type_in_a_scan(self):
        self._run(self._dev("192.168.1.9", "Alexs-iPhone"))
        self.assertEqual(self._info()[0]["device_type"], "Phone")

    def test_empty_lan_is_success_with_zero_devices(self):
        from prometheus_client import REGISTRY
        self._run({})
        self.assertEqual(REGISTRY.get_sample_value("lan_devices_total"), 0)
        self.assertEqual(REGISTRY.get_sample_value("lan_scan_success"), 1)

    def test_no_subnet_scans_nothing_and_reports_failure(self):
        from prometheus_client import REGISTRY
        called = []
        from unittest import mock
        with mock.patch.object(lanscan, "LAN_SUBNET", ""), mock.patch.object(lanscan, "_nmap_discovery", lambda nm: called.append(1)):
            lanscan._scan_once()
        self.assertEqual(called, [])
        self.assertEqual(REGISTRY.get_sample_value("lan_scan_success"), 0)

    def test_dhcp_name_follows_the_mac_when_the_ip_was_released_to_another_device(self):
        from prometheus_client import REGISTRY
        lanscan._dhcp_names["192.168.1.77"] = "old-laptop"           # stale: this IP was re-leased
        lanscan._mac_names["aa:aa:aa:aa:aa:77"] = "new-phone"
        dev = {"192.168.1.77": {"mac": "aa:aa:aa:aa:aa:77", "vendor": "", "hostname": "192.168.1.77", "rtt_ms": 1.0, "up": True}}
        self._run(dev)
        names = [s.labels["hostname"] for m in REGISTRY.collect() if m.name == "lan_device_info" for s in m.samples]
        self.assertEqual(names, ["new-phone"])

    def test_nmap_gets_a_timeout(self):
        seen = []

        class Fake:
            def scan(self, **kw):
                seen.append(kw.get("timeout"))
                raise nmap.PortScannerTimeout("t")

        self.assertIsNone(lanscan._nmap_discovery(Fake()))
        self.assertEqual(seen, [lanscan.NMAP_TIMEOUT])


class RouterListMergeTest(unittest.TestCase):
    """The optional router device list fills gaps by IP; the scanner's own data and online probe always win."""
    _run = ScanOnceTest._run
    _info, _dev = staticmethod(ScanOnceTest._info), staticmethod(ScanOnceTest._dev)

    def _run_with(self, router_devices, devices, details=None, state="ok"):
        from types import SimpleNamespace
        from unittest import mock
        fake = SimpleNamespace(poll=lambda: router_devices, state=state, message=f"test {state}")
        with mock.patch.object(lanscan, "ROUTER", fake), \
                mock.patch.object(lanscan, "_oui_db", {"00:00:5e": "Icann, Iana Department"}):
            self._run(devices, details=details)

    @staticmethod
    def _r(ip, mac, name="", band="5GHz", vendor_class="", active=True):
        return {"ip": ip, "mac": mac, "name": name, "active": active, "band": band, "vendor_class": vendor_class}

    def test_off_changes_nothing(self):
        from prometheus_client import REGISTRY
        self.assertIsNone(lanscan.ROUTER)  # no ROUTER_URL / ROUTER_PASSWORD in the test environment
        lanscan.ROUTER_STATUS.clear()  # other tests share the registry
        self._run(self._dev("192.168.1.9", "Alexs-iPhone"))
        self.assertEqual(self._info(), [{"ip": "192.168.1.9", "mac": "", "hostname": "Alexs-iPhone", "vendor": "",
                                         "os_family": "", "device_type": "Phone", "mdns_name": "", "band": ""}])
        self.assertEqual([m for m in REGISTRY.collect() if m.name == "lan_router_list_status"][0].samples, [])

    def test_router_fills_mac_vendor_name_band_and_os_hint(self):
        nat = {**self._dev("192.168.1.20", "192.168.1.20"), **self._dev("192.168.1.21", "192.168.1.21"),
               **self._dev("192.168.1.22", "192.168.1.22")}  # Docker Desktop: no MAC, no name
        self._run_with([self._r("192.168.1.20", "00:00:5e:00:53:01", "Living-Room-TV", "2.4GHz", "android-dhcp-14"),
                        self._r("192.168.1.21", "aa:bb:cc:00:53:02", "", vendor_class="android-dhcp-14"),
                        self._r("192.168.1.22", "00:00:5e:00:53:03", "", vendor_class="MSFT 5.0")], nat)
        by_ip = {l["ip"]: l for l in self._info()}
        self.assertEqual(by_ip["192.168.1.20"], {"ip": "192.168.1.20", "mac": "00:00:5e:00:53:01", "hostname": "Living-Room-TV",
                                                 "vendor": "Icann, Iana Department", "os_family": "android-dhcp-14",
                                                 "device_type": "TV / Streaming", "mdns_name": "", "band": "2.4GHz"})
        self.assertEqual((by_ip["192.168.1.21"]["vendor"], by_ip["192.168.1.21"]["device_type"]),
                         ("Randomized MAC", "Google / Android"))  # vendor class beats "private MAC"
        self.assertEqual(by_ip["192.168.1.22"]["device_type"], "Windows PC")

    def test_local_data_wins_and_mac_available_stays_the_scanners_own(self):
        from prometheus_client import REGISTRY
        lanscan._mdns_names["192.168.1.30"] = "tv.local"
        try:
            dev = {"192.168.1.30": {"mac": "aa:aa:aa:aa:aa:30", "vendor": "Acme", "hostname": "192.168.1.30", "rtt_ms": 1.0, "up": True}}
            self._run_with([self._r("192.168.1.30", "aa:bb:cc:00:53:30", "Other-Name", "5GHz")], dev)
        finally:
            del lanscan._mdns_names["192.168.1.30"]
        l = self._info()[0]
        self.assertEqual((l["mac"], l["vendor"], l["hostname"], l["band"]), ("aa:aa:aa:aa:aa:30", "Acme", "tv.local", "5GHz"))
        self._run_with([self._r("192.168.1.31", "aa:bb:cc:00:53:31", "Phone")], self._dev("192.168.1.31", "192.168.1.31"))
        self.assertEqual(REGISTRY.get_sample_value("lan_scan_info", {"subnet": "192.168.1.0/24", "source": lanscan.SUBNET_SOURCE,
                                                                     "mac_available": "false"}), 1)

    def test_router_never_sets_online_and_adds_no_device(self):
        from prometheus_client import REGISTRY
        asleep = {"192.168.1.40": {"mac": "", "vendor": "", "hostname": "192.168.1.40", "rtt_ms": 0.0, "up": False}}
        self._run_with([self._r("192.168.1.40", "aa:bb:cc:00:53:40", "Pixel-7", active=True),
                        self._r("192.168.1.41", "aa:bb:cc:00:53:41", "Router-Only", active=True)], asleep)
        self.assertEqual([l["ip"] for l in self._info()], ["192.168.1.40"])
        self.assertEqual(REGISTRY.get_sample_value("lan_device_online", {"ip": "192.168.1.40"}), 0)
        self.assertEqual(REGISTRY.get_sample_value("lan_devices_total"), 1)
        self.assertEqual(REGISTRY.get_sample_value("lan_devices_online"), 0)

    def test_router_name_keeps_a_named_host_from_being_typed_by_its_ports(self):
        ports = {"192.168.1.50": {"ports": [{"port": p, "service": "", "product": ""} for p in ("3000", "9090")], "os_family": ""}}
        self._run_with([self._r("192.168.1.50", "aa:bb:cc:00:53:50", "Mac")], self._dev("192.168.1.50", "192.168.1.50"), ports)
        self.assertEqual(self._info()[0]["device_type"], "Computer")  # PTR gave only the IP; ports alone say "Monitoring"

    def test_reader_state_is_a_metric(self):
        from prometheus_client import REGISTRY
        self._run_with([], {}, state="blocked")
        self.assertEqual(REGISTRY.get_sample_value("lan_router_list_status", {"state": "blocked"}), 1)
        self._run_with([], {}, state="ok")
        self.assertIsNone(REGISTRY.get_sample_value("lan_router_list_status", {"state": "blocked"}))  # one state at a time


class ClassifyTest(unittest.TestCase):
    def _name(self, hostname, ports=(), products=""):
        return lanscan._classify_device("", "", "", "", list(ports), hostname=hostname, products=products)

    def test_names_say_what_a_device_is(self):
        for name, want in [
            ("iPhone", "Phone"), ("Alexs-iPhone", "Phone"), ("iPad", "Tablet"), ("Galaxy-Tab-S9", "Tablet"),
            ("Apple-Watch", "Watch"), ("Watch", "Watch"), ("Pixel-Watch", "Watch"), ("Apple-TV-2", "TV / Streaming"),
            ("Living-Room-TV", "TV / Streaming"), ("Chromecast", "TV / Streaming"), ("Echo-Dot", "Speaker"),
            ("Kitchen-Soundbar", "Speaker"), ("PS5-1234", "Game Console"), ("HPPrinter", "Printer"),
            ("Front-Door-Cam", "Camera"), ("Hall-Plug", "Smart Home / IoT"), ("homerouter.cpe", "Router / Modem"),
            ("Wifi-Repeater", "Network Device"), ("android-0123456789abcdef", "Google / Android"),
            ("DESKTOP-ABC1234", "Windows PC"), ("Alexs-MBP", "Computer"), ("Mac", "Computer"), ("iMac", "Computer"),
            ("Johns-MacBook-Pro", "Computer"),
        ]:
            with self.subTest(name=name):
                self.assertEqual(self._name(name), want)

    def test_short_keywords_must_be_whole_words(self):
        for name in ["settings-hub", "machine-room", "sunpcb", "192.168.1.20", "", "box"]:
            with self.subTest(name=name):
                self.assertEqual(self._name(name), "Unknown")

    def test_name_beats_ports_ports_beat_nothing(self):
        # a laptop that happens to run Grafana/Prometheus is still a computer; an unnamed box with those ports is "Monitoring"
        self.assertEqual(self._name("Mac", ports=["9090", "3000"]), "Computer")
        self.assertEqual(self._name("", ports=["9090", "3000"]), "Monitoring")
        self.assertEqual(self._name("192.168.1.20", ports=["80"]), "Web Device")

    def test_name_beats_vendor_and_mdns_text(self):
        self.assertEqual(lanscan._classify_device("Apple, Inc.", "", "", "", [], hostname="Alexs-iPad"), "Tablet")
        self.assertEqual(lanscan._classify_device("Apple, Inc.", "", "", "", []), "Apple Device")  # no name: vendor decides
        self.assertEqual(lanscan._classify_device("", "", "tv.local", "", []), "TV / Streaming")  # mDNS name counts

    def test_service_banner_beats_ports_but_not_vendor(self):
        self.assertEqual(self._name("", ports=["80"], products="Acme router http admin"), "Router / Modem")
        self.assertEqual(self._name("", ports=["80", "445"], products="Acme Laserjet 4510 series printer http config"), "Printer")
        self.assertEqual(self._name("", ports=["80"], products="MiniUPnP"), "Network Device")
        self.assertEqual(lanscan._classify_device("Raspberry Pi Foundation", "", "", "", [], products="Acme router"), "Raspberry Pi")

    def test_unchanged_without_names_or_banners(self):
        self.assertEqual(lanscan._classify_device("", "", "", "", ["22"]), "Linux / Server")
        self.assertEqual(lanscan._classify_device("Randomized MAC", "", "", "", []), "Mobile Device")
        self.assertEqual(lanscan._classify_device("", "", "", "", []), "Unknown")


class SsdpTest(unittest.TestCase):
    def test_location_must_point_at_the_announcing_device(self):
        from unittest import mock
        with mock.patch.object(lanscan._OPENER, "open", side_effect=AssertionError("must not fetch")):
            for loc in ["http://169.254.169.254/latest/meta-data", "http://192.168.1.1:8080/x", "file:///etc/passwd", "ftp://192.168.1.5/x"]:
                self.assertEqual(lanscan._fetch_upnp_name(loc, "192.168.1.5"), "")

    def test_same_host_is_fetched(self):
        from unittest import mock
        xml = b"<root xmlns='urn:schemas-upnp-org:device-1-0'><device><friendlyName>TV</friendlyName></device></root>"
        resp = mock.MagicMock()
        resp.__enter__.return_value.read.return_value = xml
        with mock.patch.object(lanscan._OPENER, "open", return_value=resp):
            self.assertEqual(lanscan._fetch_upnp_name("http://192.168.1.5:49152/d.xml", "192.168.1.5"), "TV")


def _dhcp_ack(server_mac: bytes, client_mac: bytes, yiaddr: str, hostname: bytes) -> bytes:
    import socket
    import struct
    bootp = bytes([2, 1, 6, 0]) + b"\0" * 8 + b"\0" * 4 + socket.inet_aton(yiaddr) + b"\0" * 8
    bootp += client_mac + b"\0" * 10 + b"\0" * 192 + b"\x63\x82\x53\x63"
    bootp += bytes([53, 1, 5, 12, len(hostname)]) + hostname + bytes([255])
    udp = struct.pack("!HHHH", 67, 68, 8 + len(bootp), 0) + bootp
    ip = bytes([0x45, 0, 0, 0, 0, 0, 0, 0, 64, 17]) + b"\0" * 10
    return client_mac + server_mac + b"\x08\x00" + ip + udp


class DhcpTest(unittest.TestCase):
    def test_ack_names_the_client_not_the_router(self):
        router, phone = bytes.fromhex("aabbcc000001"), bytes.fromhex("112233445566")
        lanscan._parse_dhcp(_dhcp_ack(router, phone, "192.168.1.50", b"pixel"))
        self.assertEqual(lanscan._mac_names.get("11:22:33:44:55:66"), "pixel")
        self.assertNotIn("aa:bb:cc:00:00:01", lanscan._mac_names)
        self.assertEqual(lanscan._dhcp_names.get("192.168.1.50"), "pixel")


class MdnsTest(unittest.TestCase):
    def test_172_lan_accepted_by_subnet_membership(self):
        import socket
        from types import SimpleNamespace
        info = SimpleNamespace(server="tv.local.", addresses=[socket.inet_aton("172.16.1.20"), socket.inet_aton("172.17.0.2")])
        zc = SimpleNamespace(get_service_info=lambda *a, **k: info)
        orig = lanscan.LAN_SUBNET
        lanscan.LAN_SUBNET = "172.16.1.0/24"
        try:
            lanscan._MDNSListener().add_service(zc, "_airplay._tcp.local.", "tv._airplay._tcp.local.")
        finally:
            lanscan.LAN_SUBNET = orig
        self.assertEqual(lanscan._mdns_names.get("172.16.1.20"), "tv.local")
        self.assertNotIn("172.17.0.2", lanscan._mdns_names)  # Docker bridge, outside the LAN


if __name__ == "__main__":
    unittest.main()
