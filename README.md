<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
    <img src="docs/assets/hero-light.svg" width="100%" alt="Internet Stability Monitor: every drop, spike and slowdown, and which side of your router caused it. Two latency traces, one for the internet and one for the router. The internet trace spikes, then drops out with failed probes while the router keeps answering, so the verdict is ISP. An outage opens after 3 failed rounds in a row; a round runs every 30 seconds.">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/yrafique/Network-Tools-Home-Connection-Monitor/actions/workflows/tests.yml"><img src="https://github.com/yrafique/Network-Tools-Home-Connection-Monitor/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-blue" alt="Licence: MIT"></a>
</p>

**Internet Stability Monitor** watches a home or office internet connection around the clock and shows
every drop, latency spike, packet-loss burst and slowdown in a Grafana dashboard.
For each problem it tells you where it was: in your local network (WiFi, LAN or router) or at your ISP.

One Docker container. Runs on Linux, a Raspberry Pi, macOS and Windows (Docker Desktop).

## Install

Needs Docker 24+ with the Compose v2 plugin (`docker compose`), amd64 or arm64 (Raspberry Pi 4/5 with a
64-bit OS; 32-bit is untested), about 1 GB of disk and 0.7 GB of RAM.

```bash
git clone https://github.com/yrafique/Network-Tools-Home-Connection-Monitor.git internet-stability-monitor
cd internet-stability-monitor
cp .env.example .env        # Windows: copy .env.example .env
# edit .env: set GATEWAY_IP to your router's IP (see below)
docker compose up -d
```

Open <http://localhost:8080>: the home page checks your setup, shows the current status and links to the
dashboard (<http://localhost:3000>) and the settings (<http://localhost:8080/settings>). The first build takes a
few minutes (5-10 on a Pi). The container restarts after crashes and on boot until you run `docker compose stop`.

> [!IMPORTANT]
> **Set `GATEWAY_IP` in `.env` to your router's IP (for example `192.168.1.1`) on every platform, Linux included.**
> Inside the container the default route is Docker's own bridge (for example `172.18.0.1`), not your router,
> so auto-detection cannot find the router. Without `GATEWAY_IP` there is no router row and no
> local-network-or-ISP verdict. Find the address with `ip route | awk '/default/ {print $3}'` (Linux),
> `route -n get default | grep gateway` (macOS) or the "Default Gateway" line of `ipconfig` (Windows).

## What you get

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/features-dark.svg">
    <img src="docs/assets/features-light.svg" width="760" alt="Six measurements, listed below.">
  </picture>
</p>

- **Latency, jitter and packet loss**: 10 pings to your router and to 1.1.1.1, 8.8.8.8 and 9.9.9.9, every 30 seconds.
- **DNS and HTTP timing**: how long name lookups and a full HTTP GET take, per host.
- **The path, hop by hop**: a traceroute to 8.8.8.8 every 10 minutes, with latency and loss per hop.
- **Speed and bufferbloat**: an Ookla speed test every 3 hours and an A–F grade for how much latency grows under
  load. It uses real data (about 90 MB per run on a 50/25 Mbps line, gigabytes on gigabit); turn it off on metered links.
- **Devices on the network**: an nmap, mDNS, SSDP and DHCP scan of your subnet every 10 minutes, with open ports.
- **Outage log and alerts**: every outage, labelled local network or ISP, kept in a log file; an optional
  WhatsApp message when one starts and ends.

Prometheus keeps 30 days of history.

## Local network or ISP?

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/local-or-isp-dark.svg">
    <img src="docs/assets/local-or-isp-light.svg" width="720" alt="The monitor pings the router and three internet targets. Router and internet answer: all good. Router answers, internet does not: ISP. Router does not answer: local network, and the internet cannot be judged.">
  </picture>
</p>

The monitor pings your router as well as the internet. The full rule: it blames the **local network** when the
router stops answering, or when the router loses at least half of its pings while every internet target fails
at the same time; it blames the **ISP** only when every internet target fails while the router answers well.
Heavy loss to the router while the internet still answers is not counted as an outage of either kind.
While the local network is down the internet is shown as unknown, never as down. An outage opens after
3 failed rounds in a row, and its start is dated back to the first failed round.

## Screenshots

<!-- SHOT: overview -->
<p align="center"><img src="docs/screenshots/overview.png" width="100%" alt="Top of the dashboard: Connection Status, Current Avg Latency, Current Packet Loss, Uptime % and Measured tiles, the 'Is it your local network or your ISP?' verdict, and packet loss and latency for the local network versus the ISP."></p>
<p align="center"><sub>The top of the dashboard answers two questions: is it up, and whose side is the problem on.</sub></p>

<!-- SHOT: outages -->
<p align="center"><img src="docs/screenshots/outages.png" width="100%" alt="Outage Timeline with separate rows for the local network and the ISP, outage counts for the selected range, and the Outage Summary per Scope table with counts and durations per side."></p>
<p align="center"><sub>Every outage is logged with its start, its length and its side.</sub></p>

<details>
<summary><b>More screenshots</b>: home page, latency, speed, devices, settings</summary>
<br>

<!-- SHOT: home -->
<p align="center"><img src="docs/screenshots/home.png" width="100%" alt="The home page on port 8080: the current status, a setup check for the router, data and speed test, and buttons to open the dashboard and the settings."></p>
<p align="center"><sub>The home page on port 8080 says whether the setup is complete and where to go next.</sub></p>

<!-- SHOT: latency -->
<p align="center"><img src="docs/screenshots/latency.png" width="100%" alt="Latency per target, jitter, DNS resolution time and HTTP response time over 24 hours; solid lines show the average and dashed lines the worst reading."></p>
<p align="center"><sub>Average (solid) and worst (dashed) per interval, so short spikes stay visible on long ranges.</sub></p>

<!-- SHOT: speed -->
<p align="center"><img src="docs/screenshots/speed.png" width="100%" alt="Bufferbloat grade, latency at idle and under download and upload load, download and upload speed over time, and the data used by load tests."></p>
<p align="center"><sub>Speed tests every 3 hours, and how much latency grows while the line is full.</sub></p>

<!-- SHOT: devices -->
<p align="center"><img src="docs/screenshots/devices.png" width="100%" alt="Counts of devices responding now and known devices from the router's list, the last scan time and subnet, and tables of devices on the local network and their open ports and services. Example data."></p>
<p align="center"><sub>Devices and open ports on your subnet. Example data.</sub></p>

<!-- SHOT: settings -->
<p align="center"><img src="docs/screenshots/settings.png" width="100%" alt="The top of the settings page: the Services sidebar, Probe Targets and Probe Timing, each with a short explanation."></p>
<p align="center"><sub>The settings page at <code>localhost:8080/settings</code> edits <code>.env</code> and restarts only what changed.</sub></p>

</details>

## How it works

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
    <img src="docs/assets/architecture-light.svg" width="720" alt="One Docker container; supervisord runs five programs: the monitor, the network scan, Prometheus, Grafana and the settings page, with data in the ism-data volume. Ports in the table below.">
  </picture>
</p>

| URL | What |
|---|---|
| `:8080` | Home page (setup check, status, links); settings form at `/settings` (edits `.env`, restarts the affected program) |
| `:3000` | Grafana dashboard |
| `:9090` | Prometheus |
| `:8000/metrics`, `:8001/metrics` | raw monitor / network-scan metrics |

By default all five ports are published on `127.0.0.1` only, so these URLs work on the machine running Docker.
To open them to your home network, see [Security and privacy](#security-and-privacy).

Update: `git pull && docker compose up -d --build`. Stop: `docker compose stop` (`docker compose start`
resumes). Uninstall: `docker compose down -v --rmi local` removes the container, the image and **all collected
history** (volume `internet-stability-monitor_ism-data`); without `-v` the history stays. Then delete the directory.

Outages are appended to `/data/outages.jsonl` in the volume:
`docker exec internet-stability-monitor cat /data/outages.jsonl`.

### How the measurements work

- **DNS time** is a lookup through the container's resolver (Docker's embedded DNS, then your upstream), so it
  mostly measures how fast the upstream answers from its cache.
- **HTTP time** is a fresh connection each time: DNS + TCP + TLS + the full body, redirects followed. An HTTP
  error status (404, 500...) still counts as a timed success; only a failure to connect or a timeout counts as down.
- **Per-hop path** (`PATH_TARGETS`): inside Docker's bridge network (always on Docker Desktop, and by default on
  Linux) the trace starts at the Docker bridge hop, and on Docker Desktop the real home and ISP hops are hidden
  behind the VM. With `PATH_COUNT=3`, per-hop loss is coarse (0, 33 % or 50 %); a hop is not probed further after
  its first unanswered probe, and hops that never answer are left out rather than shown as loss. See
  [docs/network-path.md](docs/network-path.md).
- **Bufferbloat grade** is the latency added while the line is saturated: A under 30 ms, B under 60, C under 200,
  D under 400, F 400 or more.
- **Uptime %** is internet (ISP) uptime over the time that could be measured. Local-network outages and time when
  the monitor was offline are left out; **Measured** shows how much of the range had fresh data.
- **Anomaly z-score** compares each target's latency with its own median over the last 6 hours, scaled by the
  spread of that window, so one spike does not move the baseline.

## Settings

All optional, in `.env`. Changes apply on `docker compose up -d` or from the settings page.

| Variable | Default | What it does |
|---|---|---|
| `BIND_ADDRESS` | `127.0.0.1` | Address the five ports are published on (read by Compose, not the app). `0.0.0.0` = whole network. |
| `GATEWAY_IP` | blank | Router IP, pinged as `role="gateway"` to split local-network faults (WiFi, LAN, router) from ISP faults. **Set it**: auto-detect only finds Docker's own bridge (which is ignored), not your router; blank means no router row and no local-vs-ISP split. |
| `LAN_SUBNET` | `GATEWAY_IP`/24 | Subnet the network scanner sweeps. |
| `PING_TARGETS` | `1.1.1.1,8.8.8.8,9.9.9.9` | Internet ping targets (the gateway is always added). |
| `DNS_TARGETS` | `google.com,cloudflare.com,github.com` | Hosts timed for DNS resolution. |
| `HTTP_TARGETS` | `https://www.google.com,https://1.1.1.1` | URLs timed with an HTTP GET. |
| `PATH_TARGETS` | `8.8.8.8` | Traced hop by hop every `PATH_INTERVAL_SECONDS` (600). |
| `PROBE_INTERVAL_SECONDS` | `30` | Seconds between ping/DNS/HTTP rounds. |
| `OUTAGE_FAIL_THRESHOLD` | `3` | Failed rounds in a row before an outage opens (start is backdated). |
| `PING_COUNT` / `PING_PACKET_INTERVAL_SECONDS` / `PING_PACKET_TIMEOUT_SECONDS` | `10` / `0.5` / `2` | Pings per round and their pacing. |
| `HTTP_TIMEOUT_SECONDS` | `5` | Timeout of each HTTP probe. |
| `LOADTEST_ENABLED` | `true` | Speedtest + bufferbloat. **Uses real data**: about 90 MB per run at 50/25 Mbps (about 0.5 GB a day at the default interval), more as your line gets faster (gigabytes per run on gigabit). Set `false` on metered links. |
| `LOADTEST_INTERVAL_SECONDS` | `10800` | 3 h; first run 30 s after start. Skipped while the link is busy (`LOADTEST_BUSY_FACTOR`=3 x median RTT). |
| `SPEEDTEST_SERVER_ID` | blank | Pin an Ookla server. |
| `LAN_SCAN_INTERVAL_SECONDS` | `600` | Network scan period (minimum 60). `OS_SCAN_ENABLED=true` adds nmap OS detection. |
| `ENRICH` | `true` | Label IPs with owner names (rDNS, then ipinfo.io for public IPs no built-in rule matched; see [Security and privacy](#security-and-privacy)). |
| `TZ` | `UTC` | Local timezone for logs, alerts and the seasonal (hour-of-week) baseline; data is stored in UTC. |
| `ALERTS_ENABLED` | `false` | WhatsApp alert on outage start and end, for `ALERT_TARGETS` (`internet` = all providers down). |
| `WHATSAPP_PROVIDER` | `callmebot` | `callmebot` (`CALLMEBOT_PHONE`, `CALLMEBOT_APIKEY`) or `twilio` (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM`, `TWILIO_WHATSAPP_TO`). |

Fine-tuning knobs with safe defaults (`PROBE_DEADLINE_SECONDS`, `STALL_THRESHOLD_SECONDS`,
`WATCHDOG_INTERVAL_SECONDS`, `SEASONAL_*`, `LOADTEST_START_DELAY_SECONDS`, `LOADTEST_RETRY_SECONDS`,
`LOADTEST_BASELINE_SAMPLES`, `PATH_MAX_HOPS`, `PATH_HOP_TIMEOUT_SECONDS`, `PATH_COUNT`, `LAN_PORTS`,
`ALERT_HTTP_TIMEOUT_SECONDS`) are read where they are used in `app/`; their defaults are in the code.

## Platform notes

| Host | Notes |
|---|---|
| Linux / Raspberry Pi | Install Docker: `curl -fsSL https://get.docker.com \| sh`. 64-bit OS recommended. Set `GATEWAY_IP`. |
| macOS / Windows (Docker Desktop, WSL2 on Windows) | Set `GATEWAY_IP`. On Windows use `copy .env.example .env`. |
| All | The container sits behind Docker's NAT, so the network scan uses ping discovery only (no MAC addresses or vendors) and the per-hop path starts with the Docker bridge hop. On Docker Desktop (macOS/Windows) the path trace cannot show the real hops between your machine and the target (it showed only the bridge and the target), so the per-hop view needs Linux with native Docker. |

Scripts use LF line endings on every OS (`.gitattributes`).

## Security and privacy

- **No logins.** The home page and settings page (`:8080`) and Grafana (`:3000`) have no login. By default every
  port is reachable only from the machine running Docker. To reach them from another device, either set
  `BIND_ADDRESS=0.0.0.0` in `.env` (then recreate with `docker compose up -d`) and accept that **anyone on that
  network can change the settings**, or keep the default and use an SSH tunnel (for a headless Pi, run this on your
  laptop, then open <http://localhost:8080>): `ssh -L 3000:localhost:3000 -L 8080:localhost:8080 pi@<pi-address>`,
  or put an authenticating reverse proxy in front.
- **Grafana is view-only** (anonymous Viewer role; the login form is disabled). Dashboards are provisioned from
  files, so nobody edits them in the UI.
- **Settings page access.** Open it by IP address, `localhost`, a single-label name, or a `.local`, `.lan` or
  `.home.arpa` name; any other host name (for example a public domain pointing at it) is refused with HTTP 400.
  A saved alert key and phone number show as hidden: leave the field alone to keep the value, clear it to remove it.
- **Scan ranges.** `LAN_SUBNET` and `GATEWAY_IP` must be private (RFC 1918) addresses, and the subnet between /20 and
  /30; anything else is ignored with a log line and nothing is scanned.
- **The network scan** pings every address in `LAN_SUBNET` every `LAN_SCAN_INTERVAL_SECONDS` (default 600, minimum
  60), then sends `nmap -sV` service probes to the ports in `LAN_PORTS` on every device that answered (OS
  fingerprinting only if `OS_SCAN_ENABLED=true`). There is no setting to switch the scanner off; raise
  `LAN_SCAN_INTERVAL_SECONDS` to slow it down. Scan only networks you own or have permission to scan. Device names
  and MAC addresses appear in the *Devices on the local network* panel and stay in your own Prometheus data.
- **The container runs as root** with the `NET_RAW` capability (raw ICMP for ping/traceroute and the scan)
  and `no-new-privileges`.
- **What leaves your machine:** pings, DNS and HTTP requests to the targets you configure; the Ookla speedtest
  servers (if `LOADTEST_ENABLED=true`); `ipinfo.io` lookups (if `ENRICH=true`) of public IPs that no built-in rule
  recognised (private IPs and the well-known public resolvers are never sent); the WhatsApp provider (only if
  `ALERTS_ENABLED=true`). Grafana update checks and usage reporting are off. Your `.env` may hold alert keys: it
  is git-ignored, never commit it.

## Troubleshooting

- **`env file .../.env not found`**: run `cp .env.example .env` first (`copy` on Windows).
- **`port is already allocated`**: another program uses 3000, 8080 or 9090. In `docker-compose.yml` change the first port
  number on that line (for example `"${BIND_ADDRESS:-127.0.0.1}:3001:3000"`) and run `docker compose up -d` again.
- **Dashboard empty or "No fresh data"**: wait 1-2 minutes after start; check `docker compose ps` says
  `healthy` and read `docker logs internet-stability-monitor`.
- **No router row, or the local-network-versus-ISP split is off**: `GATEWAY_IP` is blank. An auto-detected gateway
  inside `172.16.0.0/12` (Docker's own bridge) is ignored, so nothing is probed as the router. On a Docker bridge
  outside that range the row would show Docker's bridge and is always up. An explicit `GATEWAY_IP` always wins,
  including a `172.x` value (needed on a host-network install whose real router is inside `172.16.0.0/12`).
  `docker logs internet-stability-monitor` shows which gateway was used.
- **The first `docker compose up -d --build` fails with a DNS or download error** (for example "DNS: transient error"
  from apk or pip): that is the network during the build, not the project. Run the same command again.

### Why a panel shows no data

The dashboard keeps four causes apart:

| Cause | What you see |
|---|---|
| Monitor offline or stalled | Live tiles say "No fresh data: the monitor is offline or its probe loop stalled", graphs have gaps, timelines are dark grey ("NO DATA", see the *Monitor* row of the timeline). **Measured** shows how much of the selected range had fresh data; **Uptime %** covers only that measured time. |
| Local network down | The router shows DOWN; the internet shows grey UNKNOWN (it can't be seen), never DOWN. Local-network outages have their own timeline row. |
| Not enough history yet | The panel says so: the z-score uses a rolling 6 h window, the seasonal baseline needs ~7 days (a rolling 24 h median until then), speed/bufferbloat need the first load test (every 3 h). |
| Feature disabled | Bufferbloat Grade and Latest Speed say "Disabled (LOADTEST_ENABLED=false)"; the throughput and bufferbloat graphs list it in their legend. While load tests are on but have not run yet they say "Waiting for first speed test (every 3 h)". |

The latency, loss, jitter, DNS and HTTP graphs draw the average (solid) and the worst reading (dashed) of each
graph interval, so short spikes stay visible on long ranges. Every graph and timeline breaks wherever the monitor
was not producing data: Prometheus down for 20 s or more (even a quick rebuild), two failed scrapes in a row, or a
stalled probe loop. Graphs show a gap there and timelines a dark grey "NO DATA (monitor offline)"; on long ranges
the whole graph interval that holds the outage is blank. A single missed or late reading is bridged. Lines that
belong to a target (latency, loss, jitter, DNS, HTTP, z-score, seasonal ratio, outage count) are one line per
target, named after its current owner, even if the owner label changed over time.

### Upgrading from the older multi-container version

Its volumes are not reused (history starts fresh). Old `.env` keys such as `PROMETHEUS_URL`, `OUTAGE_LOG_PATH`
and `GRAFANA_USER` / `GRAFANA_PASSWORD` are ignored and can be deleted.

## Tests

```bash
# Unit tests: builds the image and runs pytest in a throwaway container with the repo mounted
# read-only and an empty tmpfs at /data, so the live data volume is never touched (tests refuse to
# run if /data holds real data unless ISM_TEST_ALLOW_DATA=1). Needs .env (cp .env.example .env).
tests/run_unit.sh
# Prometheus rule tests (local network vs ISP outage split, fault verdict, stale monitor, seasonal gate,
# graph gaps when the monitor is offline, load-test Disabled state)
docker run --rm -v "$PWD/config/prometheus:/p" --entrypoint promtool prom/prometheus:v2.55.1 test rules /p/rules_test.yml

# every Grafana panel over 15m/1h/6h/24h/7d/30d: query ok, no NaN, Uptime/Measured 0-100,
# integer counts, instant values equal to Prometheus (stack running a few minutes; python3 >= 3.8)
# A fresh install has no 7-day or 30-day history yet, so on day one run it with RANGES=15m,1h
# (env vars: GRAFANA_URL, RANGES): RANGES=15m,1h GRAFANA_URL=http://localhost:3000 python3 tests/grafana/api_test.py
GRAFANA_URL=http://localhost:3000 python3 tests/grafana/api_test.py
# plus screenshots of every panel (needs node): tests/grafana/run.sh  (Windows: run.ps1)
```

CI (`.github/workflows/tests.yml`) runs the unit, Prometheus rule and Grafana API tests on every push to `main`
and every pull request (not the screenshot tests); because the runner is a new install it runs the API test with `RANGES=15m,1h`, load tests off and the Docker bridge as `GATEWAY_IP`.

README images: `python3 docs/assets/build_assets.py` rewrites the light and dark SVGs in `docs/assets/`.
`NODE_PATH=tests/grafana/node_modules node docs/assets/frame.js raw.png docs/screenshots/<name>.png` frames a
screenshot (first: `cd tests/grafana && npm ci && npx playwright install chromium`).

<details>
<summary><b>Repository layout</b></summary>

```
Dockerfile, docker-compose.yml, .env.example
app/
  monitor/     probe loop (monitor.py), gateway detection, outage log, speedtest, traceroute, seasonal baseline, alerts
  lanscan/     nmap + mDNS + SSDP + DHCP local-network device scanner
  settings/    Flask home page and settings UI
  requirements.txt
config/
  entrypoint.sh, supervisord.conf   run all five programs in one container
  prometheus/                       scrape config, recording rules, alerts
  grafana/provisioning/             datasource + dashboard
  install_speedtest.py              build step: Ookla CLI
tests/         unit tests + tests/grafana panel tests
docs/          screenshots, README images and their generator, per-hop path guide
```

</details>

## License

MIT. See [LICENSE](LICENSE).
