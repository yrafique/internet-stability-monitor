"""Writes a week of made-up measurements as OpenMetrics text, for the README screenshots.

No value comes from a real network: names, addresses and MACs are examples (RFC 5737, RFC 7042),
the numbers are seeded random. The series are the ones app/ exports, one sample per 15 s scrape.
How to load it: docs/development.md, "Screenshots from sample data".

Usage: python3 docs/assets/sample_data.py <unix time that counts as now> > sample.om
"""
import math
import random
import sys

STEP, DAY = 15, 86400
NOW = int(sys.argv[1]) // STEP * STEP
START, END = NOW - 7 * DAY - 3600, NOW + 3 * 3600        # runs past "now", so the live tiles stay fresh
TIMES = range(START, END, STEP)
MON = 'job="monitor",instance="monitor:8000"'
LAN = 'job="lanscan",instance="host.docker.internal:8001"'
R = random.Random(20)

# (hours before now, minutes, side): the story the screenshots tell
OUTAGES = [(140, 5, "internet"), (118, 11, "lan"), (71, 7, "internet"), (33, 14, "internet"), (17.5, 9, "lan"), (9.2, 26, "internet")]
WINDOWS = [(NOW - h * 3600, NOW - h * 3600 + m * 60, s) for h, m, s in OUTAGES]

PING = [("192.168.1.1", "Router", "gateway", 2.6), ("1.1.1.1", "Cloudflare", "internet", 13),
        ("8.8.8.8", "Google", "internet", 16), ("9.9.9.9", "Quad9", "internet", 21)]
DNS = [("google.com", "Google", 7), ("cloudflare.com", "Cloudflare", 9), ("github.com", "GitHub", 12)]
HTTP = [("https://www.google.com", "Google", 115), ("https://1.1.1.1", "Cloudflare", 74)]
HOPS = [("1", "172.18.0.1", "n/a", "Docker bridge", .1), ("2", "192.168.1.1", "router", "Router", 2.7),
        ("3", "203.0.113.1", "n/a", "Example ISP", 8.4), ("4", "198.51.100.9", "n/a", "Example ISP", 10.2),
        ("6", "8.8.8.8", "dns.google", "Google", 15.8)]
DEVICES = [  # last octet, MAC tail, name, vendor, OS, type, mDNS, band, online, RTT
    (1, "53:01", "router", "Example Networks", "n/a", "Router / Modem", "n/a", "n/a", 1, 2.1),
    (10, "53:10", "Phone-A", "Randomized MAC", "android-dhcp-14", "Phone", "n/a", "5GHz", 1, 38.4),
    (11, "53:11", "Tablet-A", "Randomized MAC", "android-dhcp-14", "Tablet", "n/a", "5GHz", 1, 51.0),
    (12, "53:12", "Living-Room-TV", "Example Displays", "n/a", "TV / Streaming", "Living-Room-TV.local", "5GHz", 1, 6.3),
    (13, "53:13", "Kitchen-Speaker", "Example Audio", "n/a", "Speaker", "Kitchen-Speaker.local", "2.4GHz", 1, 12.7),
    (14, "53:14", "Office-Printer", "Example Printers", "n/a", "Printer", "Office-Printer.local", "2.4GHz", 1, 9.8),
    (15, "53:15", "Work-Laptop", "Example Computers", "MSFT 5.0", "Computer", "n/a", "5GHz", 1, 4.2),
    (17, "53:17", "Front-Door-Camera", "Example Cameras", "n/a", "Camera", "n/a", "2.4GHz", 1, 23.5),
    (20, "53:20", "Phone-B", "Randomized MAC", "android-dhcp-13", "Phone", "n/a", "n/a", 0, 0)]
PORTS = [(1, 53, "domain", "dnsmasq"), (1, 80, "http", "router http admin"), (1, 443, "https", "router http admin"),
         (12, 8008, "http", "media receiver"), (14, 631, "ipp", "printer service")]


def down(t):
    return next((s for a, b, s in WINDOWS if a <= t < b), None)


def evening(t):
    """0..1, highest at 21:00 UTC: the line gets busier, so spikes are likelier."""
    return max(0.0, math.cos((t % DAY / 3600 - 21) * math.pi / 8)) if abs(t % DAY / 3600 - 21) < 4 else 0.0


def spike(t):
    """Extra ms shared by every internet target, per 30 s probe round."""
    r = random.Random(t // 30)
    return r.expovariate(1 / 55) if r.random() < .004 + .05 * evening(t) else 0.0


series = {}


def put(name, labels, t, v):
    series.setdefault(name, {}).setdefault(labels, []).append(f"{'NaN' if v != v else round(v, 4)} {t}")


runs = {"down": 0.0, "up": 0.0}
speed = dict(d=48.0, u=24.0, idle=14.0, ld=45.0, lu=61.0)
rtt = {}
for t in TIMES:
    side, probe = down(t), t % 30 == 0 or t == START
    put("up", MON, t, 1)
    put("up", LAN, t, 1)
    if probe:                                            # a probe round every 30 s; scrapes repeat its values
        beat, extra = t, spike(t)
        for target, _, role, base in PING:
            dead = side == "lan" or (side == "internet" and role == "internet")
            avg = base * R.uniform(.94, 1.09) + (extra + 7 * evening(t) if role == "internet" else extra * .03)
            loss = 1.0 if dead else (R.choice([.1, .1, .2]) if extra > 70 and role == "internet" else 0.0)
            nan = math.nan
            rtt[target] = (dead, loss, *((nan,) * 4 if dead else
                           (avg * .9, avg, avg * R.uniform(1.1, 1.5) + extra * .6, avg * R.uniform(.05, .12) + extra * .3)))
        web = {k: math.nan if side else b * R.uniform(.85, 1.25) + extra * 1.5 for k, _, b in DNS + HTTP}
    for target, owner, role, _ in PING:
        lab = f'target="{target}",owner="{owner}",role="{role}",{MON}'
        dead, loss, lo, avg, hi, jit = rtt[target]
        for name, v in (("internet_ping_rtt_min_ms", lo), ("internet_ping_rtt_avg_ms", avg), ("internet_ping_rtt_max_ms", hi),
                        ("internet_ping_jitter_ms", jit), ("internet_ping_packet_loss_ratio", loss),
                        ("internet_up", 1 - dead), ("internet_probe_success", 1 - dead)):
            put(name, lab, t, v)
        hit = [b for a, b, s in WINDOWS if (s == "lan") == (role == "gateway") and b <= t]
        put("internet_outages_total", f'target="{target}",owner="{owner}",role="{role}",{MON}', t, len(hit))
    for host, owner, _ in DNS:
        put("internet_dns_lookup_ms", f'host="{host}",owner="{owner}",role="internet",{MON}', t, web[host])
    for url, owner, _ in HTTP:
        put("internet_http_response_ms", f'url="{url}",owner="{owner}",role="internet",{MON}', t, web[url])
    put("internet_probe_heartbeat_unixtime", MON, t, beat)
    put("ism_probe_stale_after_seconds", MON, t, 90)
    put("ism_gateway_info", f'ip="192.168.1.1",source="env",{MON}', t, 1)
    put("ism_feature_enabled", f'feature="loadtest",{MON}', t, 1)
    for scope in ("lan", "internet"):
        mine = [(a, b) for a, b, s in WINDOWS if s == scope]
        done = [b - a for a, b in mine if b <= t]
        lab = f'scope="{scope}",{MON}'
        put("ism_outage_active", lab, t, int(any(a + 60 <= t < b for a, b in mine)))   # opens on the 3rd failed round
        put("ism_outages_total", lab, t, len(done))
        put("ism_outage_last_duration_seconds", lab, t, done[-1] if done else 0)
    if (t - START) % 10800 == 0 and not side:            # a speed test every 3 h
        busy = evening(t)
        speed = dict(d=50 * R.uniform(.92, 1.02) - 9 * busy, u=25 * R.uniform(.93, 1.02) - 2 * busy, idle=R.uniform(13, 16),
                     ld=R.uniform(36, 50) + 20 * busy, lu=R.uniform(52, 66) + 25 * busy)
        runs["down"] += speed["d"] * 1.25e6
        runs["up"] += speed["u"] * 1.25e6
    worse = max(speed["ld"], speed["lu"]) - speed["idle"]
    for name, v in (("internet_speedtest_download_mbps", speed["d"]), ("internet_speedtest_upload_mbps", speed["u"]),
                    ("internet_speedtest_download_bytes_total", runs["down"]), ("internet_speedtest_upload_bytes_total", runs["up"]),
                    ("internet_bufferbloat_idle_latency_ms", speed["idle"]), ("internet_bufferbloat_down_latency_ms", speed["ld"]),
                    ("internet_bufferbloat_up_latency_ms", speed["lu"]), ("ism_loadtest_skipped_total", 0),
                    ("internet_bufferbloat_grade", 5 if worse < 30 else 4 if worse < 60 else 3)):
        put(name, MON, t, v)
    for hop, addr, host, owner, base in HOPS:
        lab = f'target="8.8.8.8",hop="{hop}",address="{addr}",host="{host}",owner="{owner}",{MON}'
        put("internet_path_hop_rtt_avg_ms", lab, t, base * (1 + .05 * math.sin(t // 600 + base)))
        put("internet_path_hop_loss_ratio", lab, t, 0)
    if t < NOW - DAY:                                    # the devices panels only show the latest scan
        continue
    for last, mac, name, vendor, system, kind, mdns, band, on, ms in DEVICES:
        ip = f"192.168.1.{last}"
        put("lan_device_info", f'ip="{ip}",mac="00:00:5e:00:{mac}",hostname="{name}",vendor="{vendor}",os_family="{system}",'
            f'device_type="{kind}",mdns_name="{mdns}",band="{band}",{LAN}', t, 1)
        put("lan_device_online", f'ip="{ip}",{LAN}', t, on)
        if on:                                           # lanscan exports no RTT for a device that did not answer
            put("lan_device_rtt_ms", f'ip="{ip}",{LAN}', t, ms)
    for last, port, service, product in PORTS:
        put("lan_device_open_port", f'ip="192.168.1.{last}",port="{port}",service="{service}",product="{product}",{LAN}', t, 1)
    for name, v in (("lan_devices_total", len(DEVICES)), ("lan_devices_online", sum(d[8] for d in DEVICES)),
                    ("lan_scan_duration_seconds", 94), ("lan_scan_success", 1), ("lan_scan_last_success_unixtime", t // 600 * 600)):
        put(name, LAN, t, v)
    put("lan_scan_info", f'subnet="192.168.1.0/24",source="LAN_SUBNET",mac_available="false",{LAN}', t, 1)
    put("lan_router_list_status", f'state="ok",{LAN}', t, 1)

for name, by_labels in series.items():
    for labels, samples in by_labels.items():
        for s in samples:
            print(f"{name}{{{labels}}} {s}")
print("# EOF")
