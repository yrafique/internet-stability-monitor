<h1 align="center">
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/assets/hero-phone-dark.svg">
  <source media="(max-width: 600px)" srcset="docs/assets/hero-phone-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <img src="docs/assets/hero-light.svg" width="100%" alt="Internet Stability Monitor. It’s not you. It’s your ISP. A live signal runs from your network into the router and out the other side, spikes, and stops. A red pin marks the break on the ISP side: three rounds with no reply, while the router still answers.">
</picture>
</h1>

When the internet drops, this monitor says whose fault it is: it probes both sides of your router every 30 seconds,
and records the outages, spikes and slowdowns it sees.

**[See it](#see-it) · [How it decides](#how-it-decides) · [Architecture](#architecture) · [Under the hood](#under-the-hood) · [Quick start](#quick-start)**

<a href="https://github.com/yrafique/internet-stability-monitor/actions/workflows/tests.yml"><img src="https://github.com/yrafique/internet-stability-monitor/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-0A84FF" alt="Licence: MIT"></a>
<a href="docs/install.md"><img src="https://img.shields.io/badge/runs_on-Linux_%C2%B7_Raspberry_Pi_%C2%B7_macOS_%C2%B7_Windows-555" alt="Runs on Linux, Raspberry Pi, macOS and Windows"></a>

## See it

**One page answers the question.** Your half of the line is intact; the gap is in theirs.

<p align="center">
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/screenshots/home-phone-dark.webp">
  <source media="(max-width: 600px)" srcset="docs/screenshots/home-phone-light.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/home-dark.webp">
  <img src="docs/screenshots/home-light.webp" width="100%" alt="The home page on a desktop and a phone during the same sample outage. It says The problem is at your ISP, and draws the path with your network intact and a gap in the ISP half. Sample data.">
</picture>
</p>

**The dashboard has the evidence.** Loss and latency for each side, and a verdict tile that turns violet for the ISP and
blue for your own network.

<p align="center">
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/screenshots/overview-phone-dark.webp">
  <source media="(max-width: 600px)" srcset="docs/screenshots/overview-phone-light.webp">
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/overview-dark.webp">
  <img src="docs/screenshots/overview-light.webp" width="100%" alt="The Grafana dashboard during a sample outage: ISP / internet is DOWN with 100% packet loss, the local network is UP, and the verdict tile says ISP / internet problem, beside 12 hours of packet loss and latency for each side. Sample data.">
</picture>
</p>

**The log keeps the record.** Every outage with its start, its side and its length, ready for a call to the provider.

<p align="center">
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/assets/event-log-phone-dark.svg">
  <source media="(max-width: 600px)" srcset="docs/assets/event-log-phone-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/event-log-dark.svg">
  <img src="docs/assets/event-log-light.svg" width="100%" alt="Six closed outages from the sample week, each with its start, the side it was pinned to and its length: ISP 5 minutes, your network 11, ISP 7, ISP 14, your network 9, ISP 26. Sample data.">
</picture>
</p>

<details>
<summary><b>More screens:</b> latency, jitter, DNS and HTTP · speed and bufferbloat</summary>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/latency-dark.webp">
  <img src="docs/screenshots/latency-light.webp" width="100%" alt="Latency and packet loss per target, a connection state timeline with one row per target, jitter, DNS time and HTTP time over 24 hours. An evening of spikes and two outages are visible. Sample data.">
</picture>
</p>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/speed-dark.webp">
  <img src="docs/screenshots/speed-light.webp" width="100%" alt="Bufferbloat grade B, latency idle and under load, download and upload speed over six days, and the latest speed. Sample data.">
</picture>
</p>

</details>

<sub>Real screens of the running app, filled with <a href="docs/development.md#screenshots-from-sample-data">made-up sample data</a>
and showing an invented outage. The log picture is drawn from the file the app's own logger wrote for that week. No real network appears here.
<a href="docs/dashboard.md">Every screen, with devices and settings</a>.</sub>

## How it decides

<p align="center">
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/assets/decision-phone-dark.svg">
  <source media="(max-width: 600px)" srcset="docs/assets/decision-phone-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/decision-dark.svg">
  <img src="docs/assets/decision-light.svg" width="100%" alt="Each 30 second round is judged in order. If the router does not answer, it is your network, and the internet side is on hold. If any internet target answers, the internet is up. If none does and the router lost at least half its pings, it is your network; otherwise it is the ISP. Three failures in a row open an outage, dated back to the first; the first reply closes it. If no round finishes for 60 seconds the data is blanked and shown as no data, never as down.">
</picture>
</p>

This is [`OutageLog.record()`](app/monitor/outage_logger.py), step for step. While your router is silent the internet
cannot be seen through it, so the ISP is never blamed for your WiFi. That needs `GATEWAY_IP`: without it the router is
never asked, and every full outage is logged as `internet`.

## Architecture

<p align="center">
<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="docs/assets/architecture-phone-dark.svg">
  <source media="(max-width: 600px)" srcset="docs/assets/architecture-phone-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
  <img src="docs/assets/architecture-light.svg" width="100%" alt="One Docker container in which supervisord runs five programs. The monitor on port 8000 probes the router, ping targets, DNS names, websites, the route to 8.8.8.8 and an Ookla server. The scanner on port 8001 finds devices on your subnet. Prometheus on port 9090 scrapes both /metrics pages every 15 seconds and its rules compare both sides. Grafana on port 3000 and a Flask page on port 8080 query it with PromQL and serve your browser. The volume at /data keeps 30 days of metrics and outages.jsonl.">
</picture>
</p>

One image, no cloud account, no login. All five ports listen on `127.0.0.1` until you change `BIND_ADDRESS`.

## Under the hood

### A round that always finishes

A hung probe is the worst failure a monitor can have: the gauges freeze at their last healthy value, and a real outage
looks like a good day. So every ping, DNS lookup and HTTP fetch runs in a thread pool against one shared deadline, 25.5
seconds by default. What misses it is recorded as down, and a probe that is still stuck is not started twice.

```python
# app/monitor/monitor.py, run_cycle()
result = fut.result(timeout=max(0.0, deadline - time.monotonic()))
```

If the loop itself stops, a watchdog thread clears the gauges after 60 seconds and the heartbeat goes stale. The rules turn that
into *no data* and an alert. The monitor's own downtime never counts as an outage.

### Two verdicts, on purpose

The **log** reacts to three failed rounds. The **dashboard tile** looks at average loss over ten minutes, so it also catches
a line that is lossy but not dead, and one lost round cannot flip it:

```yaml
# config/prometheus/rules.yml
# 0 = fine, 1 = ISP, 2 = your network, 3 = lossy, but the router is not measured
- record: ism:fault_domain
  expr: |
    clamp_max(
      2 * (ism:loss_ratio:gateway_10m >= bool 0.10)
        + ((ism:loss_ratio:internet_10m >= bool 0.10) or vector(0)),
      2)
    or 3 * (ism:loss_ratio:internet_10m >= bool 0.10)
    or vector(0)
```

Your network outweighs the ISP, because everything behind a bad router looks bad too. `internet_10m` is the *lowest*
loss of all targets, so one struggling provider is not called an ISP fault.

### Spikes measured against your own normal

- **Anomaly score.** Each target against its own last six hours, as `(rtt - median) / (IQR / 1.35)`. Median and IQR
  ignore the spikes they are meant to find; a mean and standard deviation get pulled up by them.
- **Seasonal baseline.** [`analyzer.py`](app/monitor/analyzer.py) reads 14 days back from Prometheus and takes the median for this hour
  of this weekday. A slow Monday evening is compared with Monday evenings. Until a week of history exists it uses a 24-hour median and says so.
- **Bufferbloat.** Latency added while the Ookla test fills the line: A under 30 ms, B under 60, C under 200, D under
  400, then F. A run is skipped if the line is already busy, at more than three times its usual latency.

### What each part is there for

| Part | Its job here | Why this one |
|---|---|---|
| [`icmplib`](app/monitor/monitor.py) | 10 echoes per target per round, and the traceroute | Loss, jitter and round-trip times as numbers, with no `ping` output to parse |
| [`prometheus-client`](app/monitor/monitor.py) | `/metrics` on `:8000` and `:8001` | The collectors hold no history; Prometheus pulls it |
| [Prometheus 2.55](config/prometheus/rules.yml) | 30 days of storage, verdict rules, 4 alert rules | The logic is PromQL, so it has [its own tests](config/prometheus/rules_test.yml) |
| [Grafana 11.3](config/grafana/provisioning) | The dashboard, provisioned from JSON, read-only | Lives in git; nothing to click together |
| [Flask](app/settings/app.py) | Home page and settings on `:8080` | CSRF token, `Host` check and a strict CSP, since there is no login |
| [`python-nmap`, `zeroconf`](app/lanscan/lanscan.py) | Devices and open ports on your subnet | nmap sees hosts; mDNS, SSDP and DHCP give them names |
| [`defusedxml`](app/lanscan/lanscan.py) | Reads device descriptions | That XML comes from any gadget on the network, so it is untrusted |
| [Ookla CLI](config/install_speedtest.py) | Speed and loaded latency | Pinned version, checked by SHA-256 at build |
| [`supervisord`](config/supervisord.conf) | Runs and restarts the five programs | One container is easier on a Raspberry Pi than five |

<details>
<summary><b>Every interval, threshold and limit</b></summary>

| What | Default | Where |
|---|---|---|
| Probe round | every 30 s, 10 pings 0.5 s apart, 2 s timeout each | `monitor.py` |
| Round deadline | 25.5 s, the worst case for those pings plus 1 s | `monitor.py` |
| Watchdog | checks every 5 s, blanks the data after 60 s without a round | `monitor.py` |
| Outage opens | 3 failed rounds in a row, dated back to the first | `outage_logger.py` |
| Router counts as impaired | 50 % loss or more while every internet target is down | `outage_logger.py` |
| Verdict tile | 10 % average loss over 10 minutes | `rules.yml` |
| Anomaly window | 6 h, scale never below 0.5 ms | `rules.yml` |
| Seasonal baseline | 14 days, refreshed every 10 min, at least 12 samples | `analyzer.py` |
| Traceroute | every 10 min, 3 probes a hop, 30 hops at most | `path.py` |
| Speed test | every 3 h, one retry after 5 min | `loadtest.py` |
| Device scan | every 10 min, private ranges from /20 to /30 only | `lanscan.py` |
| Scrape and rules | every 15 s; rule groups every 15 or 30 s | `prometheus.yml`, `rules.yml` |
| Retention | 30 days of metrics; the outage log is never trimmed | `supervisord.conf`, `outage_logger.py` |

</details>

<details>
<summary><b>What one line of the log looks like</b></summary>

```json
{"event": "outage_end", "scope": "internet", "start": 1797921270.0, "end": 1797922110.0, "duration_seconds": 840.0, "start_iso": "2026-12-22T06:34:30+00:00", "end_iso": "2026-12-22T06:48:30+00:00"}
```

Sample data. `scope` is `internet` or `lan`; single targets are logged too, with `target` instead. If the monitor is restarted
mid-outage, the record ends at the last sign of life and is marked `"interrupted": true`. Read your own with
`docker exec internet-stability-monitor cat /data/outages.jsonl`.

</details>

More: [how each measurement works](docs/how-it-works.md) · [reading the per-hop panels](docs/network-path.md)

## Quick start

You need Docker 24 or later with Compose v2.

```bash
git clone https://github.com/yrafique/internet-stability-monitor.git
cd internet-stability-monitor
cp .env.example .env        # then set GATEWAY_IP to your router's address
docker compose up -d
```

Open <http://localhost:8080>. The page checks your setup and links to the dashboard. The first build takes a few minutes.

> [!IMPORTANT]
> Set `GATEWAY_IP`, for example `192.168.1.1`. Inside a container the default route is Docker's own bridge, so your
> router cannot be detected. Without it there is no local-network-or-ISP verdict.
> [How to find it, and notes per platform](docs/install.md).

> [!WARNING]
> Speed tests use real data: about 0.5 GB a day on a 50/25 Mbps line, and gigabytes per run on gigabit.
> Set `LOADTEST_ENABLED=false` on metered links.

Everything except `GATEWAY_IP` can stay at its default. These are the ones people change;
[all settings](docs/configuration.md) are in the docs, and the page at `:8080/settings` can change most of them.

| Variable | What it does |
|---|---|
| `GATEWAY_IP` | Your router's address. Blank by default. |
| `BIND_ADDRESS` | Who can open the pages: `127.0.0.1` (default) for this machine only, `0.0.0.0` for the whole network. |
| `LAN_SUBNET` | Subnet the device scan sweeps. Defaults to the /24 around `GATEWAY_IP`. |
| `LOADTEST_ENABLED` | Speed and bufferbloat tests. On by default. |
| `ALERTS_ENABLED` | WhatsApp message when an outage starts and ends. Off by default. |

## Tests

```bash
tests/run_unit.sh     # 133 passed
```

Beside the unit tests, `promtool` runs the verdict rules against made-up outages, and an API test queries every Grafana
panel and compares the instant values with Prometheus. All three run in CI on each push to `main` and each pull request.
[Running the others, and the repository layout](docs/development.md) · [Troubleshooting](docs/troubleshooting.md)

## Design decisions and limits

- **"Unknown" is a state.** Gaps in the monitor's own data are shown as "no data", never as downtime, and uptime
  counts only the time that was measured.
- **One container, five programs.** It is easier to run on a Raspberry Pi than a stack of services. The cost is that
  they are updated and restarted together, and the container runs as root with `NET_RAW` to ping and scan.
- **No login, so nothing is exposed.** Every port listens on this machine only until you change `BIND_ADDRESS`.
  [Security and privacy](docs/security.md) covers the choices, and what leaves your machine.
- **Docker hides part of the network.** Behind Docker's NAT the scanner sees no MAC addresses, and on Docker Desktop
  the traceroute cannot show the real hops. That view needs Linux.
- **It scans the subnet it is given.** Use it only on networks you own or may scan.

## Licence

[MIT](LICENSE)
