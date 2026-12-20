<h1 align="center">Internet Stability Monitor</h1>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
    <img src="docs/assets/hero-light.svg" width="640" alt="Two latency traces, one for the internet and one for the router. The internet trace spikes, then stops answering for several rounds, shown as failed probes in an outage band, while the router keeps answering. The verdict is ISP.">
  </picture>
  <br><br>
  <a href="https://github.com/yrafique/Network-Tools-Home-Connection-Monitor/actions/workflows/tests.yml"><img src="https://github.com/yrafique/Network-Tools-Home-Connection-Monitor/actions/workflows/tests.yml/badge.svg" alt="Tests"></a> <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-blue" alt="Licence: MIT"></a> <a href="#install"><img src="https://img.shields.io/badge/Docker-one_container-2496ED?logo=docker&amp;logoColor=white" alt="Docker: one container"></a> <a href="#platform-notes"><img src="https://img.shields.io/badge/runs_on-Linux_%C2%B7_Raspberry_Pi_%C2%B7_macOS_%C2%B7_Windows-555" alt="Runs on Linux, Raspberry Pi, macOS and Windows"></a>
</p>

<p align="center"><b>Every drop, latency spike, packet-loss burst and slowdown on your internet connection, and whether it was your local network or your ISP.</b></p>

<p align="center"><a href="#install"><b>Install</b></a> · <a href="#what-you-get"><b>What you get</b></a> · <a href="#screenshots"><b>Screenshots</b></a> · <a href="#settings"><b>Settings</b></a> · <a href="#troubleshooting"><b>Troubleshooting</b></a></p>

## <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/section-install-dark.svg"><img src="docs/assets/section-install-light.svg" width="34" height="28" align="absmiddle" alt=""></picture>Install

| You need | |
|---|---|
| Docker | 24+ with the Compose v2 plugin (`docker compose`) |
| CPU | amd64 or arm64 (Raspberry Pi 4/5 with a 64-bit OS; 32-bit is untested) |
| Disk and memory | about 1 GB of disk and 0.7 GB of RAM |

```bash
git clone https://github.com/yrafique/Network-Tools-Home-Connection-Monitor.git internet-stability-monitor
cd internet-stability-monitor
cp .env.example .env        # Windows: copy .env.example .env
# edit .env: set GATEWAY_IP to your router's IP (see below)
docker compose up -d
```

Then open <http://localhost:8080>: the home page checks your setup, shows the current status and links to the
dashboard (<http://localhost:3000>) and the settings (<http://localhost:8080/settings>). The first build takes a
few minutes (5-10 on a Pi). The container restarts after crashes and on boot until you run `docker compose stop`.

> [!IMPORTANT]
> **Set `GATEWAY_IP` in `.env` to your router's IP (for example `192.168.1.1`) on every platform, Linux included.**
> Inside the container the default route is Docker's own bridge (for example `172.18.0.1`), not your router,
> so auto-detection cannot find the router. Without `GATEWAY_IP` there is no router row and no
> local-network-or-ISP verdict. Find the address with `ip route | awk '/default/ {print $3}'` (Linux),
> `route -n get default | grep gateway` (macOS) or the "Default Gateway" line of `ipconfig` (Windows).

<a id="platform-notes"></a>
<details>
<summary><b>Platform notes</b>: Linux and Raspberry Pi, macOS, Windows</summary>
<br>

| Host | Notes |
|---|---|
| Linux / Raspberry Pi | Install Docker: `curl -fsSL https://get.docker.com \| sh`. 64-bit OS recommended. Set `GATEWAY_IP`. |
| macOS / Windows (Docker Desktop, WSL2 on Windows) | Set `GATEWAY_IP`. On Windows use `copy .env.example .env`. |
| All | The container sits behind Docker's NAT, so the scanner itself finds devices by ping and sees no MAC addresses, Bonjour or UPnP, and the per-hop path starts with the Docker bridge hop. A MAC address and its manufacturer still show for a device the router names by its MAC, and for every device the router knows when the optional [router device list](#router-device-list) is on, which also adds the WiFi band. On Docker Desktop (macOS/Windows) the path trace cannot show the real hops between your machine and the target (it showed only the bridge and the target), so the per-hop view needs Linux with native Docker. Device names still give most devices a type (Phone, Tablet, Watch, TV / Streaming, Speaker, Game Console, Camera, Computer) where MAC addresses, Bonjour and UPnP are hidden, as on Docker Desktop for Mac. |

Scripts use LF line endings on every OS (`.gitattributes`).

</details>

<details>
<summary><b>Update, stop and uninstall</b></summary>
<br>

| To | Run |
|---|---|
| Update | `git pull && docker compose up -d --build` |
| Stop | `docker compose stop` (`docker compose start` resumes) |
| Uninstall | `docker compose down -v --rmi local`, then delete the directory |

> `docker compose down -v --rmi local` removes the container, the image and **all collected history** (volume
> `internet-stability-monitor_ism-data`); without `-v` the history stays.

</details>

<details>
<summary><b>Upgrading from the older multi-container version</b></summary>
<br>

Its volumes are not reused (history starts fresh). Old `.env` keys such as `PROMETHEUS_URL`, `OUTAGE_LOG_PATH`
and `GRAFANA_USER` / `GRAFANA_PASSWORD` are ignored and can be deleted.

</details>

## <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/section-features-dark.svg"><img src="docs/assets/section-features-light.svg" width="34" height="28" align="absmiddle" alt=""></picture>What you get

**Internet Stability Monitor** watches a home or office internet connection around the clock and shows every drop,
latency spike, packet-loss burst and slowdown in a Grafana dashboard. For each problem it tells you where it was:
in your local network (WiFi, LAN or router) or at your ISP. One Docker container. Runs on Linux, a Raspberry Pi,
macOS and Windows (Docker Desktop). Prometheus keeps 30 days of history.

<table>
<tr>
<td width="50%" valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/feature-latency-dark.svg"><img src="docs/assets/feature-latency-light.svg" width="44" height="44" alt=""></picture><br><b>Latency, jitter and packet loss</b><br>10 pings to your router and to 1.1.1.1, 8.8.8.8 and 9.9.9.9, every 30 seconds.</td>
<td width="50%" valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/feature-timing-dark.svg"><img src="docs/assets/feature-timing-light.svg" width="44" height="44" alt=""></picture><br><b>DNS and HTTP timing</b><br>How long name lookups and a full HTTP GET take, per host.</td>
</tr>
<tr>
<td width="50%" valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/feature-path-dark.svg"><img src="docs/assets/feature-path-light.svg" width="44" height="44" alt=""></picture><br><b>The path, hop by hop</b><br>A traceroute to 8.8.8.8 every 10 minutes, with latency and loss per hop.</td>
<td width="50%" valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/feature-speed-dark.svg"><img src="docs/assets/feature-speed-light.svg" width="44" height="44" alt=""></picture><br><b>Speed and bufferbloat</b><br>An Ookla speed test every 3 hours and an A–F grade for how much latency grows under load.</td>
</tr>
<tr>
<td width="50%" valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/feature-devices-dark.svg"><img src="docs/assets/feature-devices-light.svg" width="44" height="44" alt=""></picture><br><b>Devices on the network</b><br>An nmap, mDNS, SSDP and DHCP scan of your subnet every 10 minutes, with open ports. Each device is typed by its name first, then by MAC vendor, OS, mDNS or SSDP, service banners and open ports.</td>
<td width="50%" valign="top"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/feature-outages-dark.svg"><img src="docs/assets/feature-outages-light.svg" width="44" height="44" alt=""></picture><br><b>Outage log and alerts</b><br>Every outage, labelled local network or ISP, kept in a log file; an optional WhatsApp message when one starts and ends.</td>
</tr>
</table>

> [!WARNING]
> **The speed test uses real data**: about 90 MB per run on a 50/25 Mbps line (about 0.5 GB a day at the default
> interval), gigabytes per run on gigabit. Turn it off on metered links with `LOADTEST_ENABLED=false`.

## <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/section-verdict-dark.svg"><img src="docs/assets/section-verdict-light.svg" width="34" height="28" align="absmiddle" alt=""></picture>Local network or ISP?

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/local-or-isp-dark.svg">
    <img src="docs/assets/local-or-isp-light.svg" width="640" alt="The monitor pings the router, and pings 1.1.1.1, 8.8.8.8 and 9.9.9.9 and times DNS and HTTP on the internet side. Router and internet answer: all good. Router answers, internet does not: ISP. Router does not answer: local network, and the internet cannot be judged.">
  </picture>
</p>

The monitor pings your router as well as the internet, so it can tell whose side a problem is on.

- It blames the **local network** when the router stops answering, or when the router loses at least half of its
  pings while every internet target fails at the same time.
- It blames the **ISP** only when every internet target fails while the router answers well.
- Heavy loss to the router while the internet still answers is not counted as an outage of either kind.
- While the local network is down the internet is shown as unknown, never as down.
- An outage opens after 3 failed rounds in a row (a round runs every 30 seconds by default), and its start is dated back to
  the first failed round.

<sub>Colours in these diagrams and icons: blue is your side (local network), violet the ISP's, green healthy, orange degraded or caution, red an outage or a problem. Every colour also comes with a word or a symbol.</sub>

## <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/section-screens-dark.svg"><img src="docs/assets/section-screens-light.svg" width="34" height="28" align="absmiddle" alt=""></picture>Screenshots

<p align="center"><img src="docs/screenshots/overview.png" width="1496" height="596" alt="Top of the dashboard: Connection Status, Current Avg Latency, Current Packet Loss, Uptime % and Measured tiles, the 'Is it your local network or your ISP?' verdict, and packet loss and latency for the local network versus the ISP."></p>
<p align="center"><sub>The top of the dashboard answers two questions: is it up, and whose side is the problem on.</sub></p>

<p align="center"><img src="docs/screenshots/outages.png" width="1496" height="634" alt="Outage Timeline with separate rows for the local network and the ISP, outage counts for the selected range, and the Outage Summary per Scope table with counts and durations per side."></p>
<p align="center"><sub>Every outage is logged with its start, its length and its side.</sub></p>

<details>
<summary><b>Five more screenshots</b>: home page, latency, speed, devices, settings</summary>
<br>

<p align="center"><img src="docs/screenshots/home.png" width="1496" height="1087" alt="The home page on port 8080: the verdict Your internet is working, a two-part path for your network and your ISP, latency, packet loss and the last outage, a setup check for the router, data, speed test and router device list, and buttons to open the dashboard and the settings."></p>
<p align="center"><sub>The home page on port 8080 says whether the setup is complete and where to go next.</sub></p>

<p align="center"><img src="docs/screenshots/latency.png" width="1496" height="748" alt="Latency per target, jitter, DNS resolution time and HTTP response time over 24 hours; solid lines show the average and dashed lines the worst reading."></p>
<p align="center"><sub>Average (solid) and worst (dashed) per interval, so short spikes stay visible on long ranges.</sub></p>

<p align="center"><img src="docs/screenshots/speed.png" width="1496" height="862" alt="Bufferbloat grade, latency at idle and under download and upload load, download and upload speed over time, and the data used by load tests."></p>
<p align="center"><sub>Speed tests every 3 hours, and how much latency grows while the line is full.</sub></p>

<p align="center"><img src="docs/screenshots/devices.png" width="1496" height="976" alt="Counts of devices responding now and known devices, the last scan time and subnet, a table of devices with their type, name, OS hint, manufacturer, MAC address, WiFi band, online state and round-trip time, and a table of open ports and services. Example data."></p>
<p align="center"><sub>Devices and open ports on your subnet, typed by their names; MAC, manufacturer and band come from the optional router device list. Example data.</sub></p>

<p align="center"><img src="docs/screenshots/settings.png" width="1496" height="1427" alt="The top of the settings page: a list of sections on the left, and What to test with the router IP address, the scan range and the target lists, each with a short explanation, above a bar with Save only and Save and apply."></p>
<p align="center"><sub>The settings page at <code>localhost:8080/settings</code> edits <code>.env</code> and restarts only what changed.</sub></p>

</details>

## <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/section-how-dark.svg"><img src="docs/assets/section-how-light.svg" width="34" height="28" align="absmiddle" alt=""></picture>How it works

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
    <img src="docs/assets/architecture-light.svg" width="640" alt="One Docker container; supervisord runs five programs. The monitor and the network scan feed Prometheus, which feeds Grafana; the settings page edits .env; history and the outage log live in the data volume at /data. Ports in the table below.">
  </picture>
</p>

| URL | What |
|---|---|
| `:8080` | Home page (setup check, status, links); settings form at `/settings` (edits `.env`, restarts the affected program) |
| `:3000` | Grafana dashboard |
| `:9090` | Prometheus |
| `:8000/metrics`, `:8001/metrics` | raw monitor / network-scan metrics |

> [!NOTE]
> By default all five ports are published on `127.0.0.1` only, so these URLs work on the machine running Docker.
> To open them to your home network, see [Security and privacy](#security-and-privacy).

Outages are appended to `/data/outages.jsonl` in the volume:
`docker exec internet-stability-monitor cat /data/outages.jsonl`.

<details>
<summary><b>How the measurements work</b>: DNS, HTTP, per-hop path, bufferbloat grade, uptime, anomaly z-score</summary>
<br>

| Measurement | How |
|---|---|
| **DNS time** | A lookup through the container's resolver (Docker's embedded DNS, then your upstream), so it mostly measures how fast the upstream answers from its cache. |
| **HTTP time** | A fresh connection each time: DNS + TCP + TLS + the full body, redirects followed. An HTTP error status (404, 500...) still counts as a timed success; only a failure to connect or a timeout counts as down. |
| **Per-hop path** (`PATH_TARGETS`) | Inside Docker's bridge network (always on Docker Desktop, and by default on Linux) the trace starts at the Docker bridge hop, and on Docker Desktop the real home and ISP hops are hidden behind the VM. With `PATH_COUNT=3`, per-hop loss is coarse (0, 33 % or 50 %); a hop is not probed further after its first unanswered probe, and hops that never answer are left out rather than shown as loss. See [docs/network-path.md](docs/network-path.md). |
| **Bufferbloat grade** | The latency added while the line is saturated: A under 30 ms, B under 60, C under 200, D under 400, F 400 or more. |
| **Uptime %** | Internet (ISP) uptime over the time that could be measured. Local-network outages and time when the monitor was offline are left out; **Measured** shows how much of the range had fresh data. |
| **Anomaly z-score** | Compares each target's latency with its own median over the last 6 hours, scaled by the spread of that window, so one spike does not move the baseline. |

</details>

## <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/section-settings-dark.svg"><img src="docs/assets/section-settings-light.svg" width="34" height="28" align="absmiddle" alt=""></picture>Settings

All optional, in `.env`. Changes apply on `docker compose up -d` or from the settings page at
<http://localhost:8080/settings>. Set `GATEWAY_IP` (see [Install](#install)); everything else can stay at its default.

<details>
<summary><b>All settings</b>: every variable with its default, and the fine-tuning knobs</summary>
<br>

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
| `ROUTER_URL` | blank | Optional [router device list](#router-device-list): the router's address, for example `https://192.168.1.1`. Off unless this and `ROUTER_PASSWORD` are set. Changing any `ROUTER_` setting restarts only the network scan. |
| `ROUTER_TYPE` | `huawei_hilink` | Router type; Huawei HiLink is the only one so far. |
| `ROUTER_USER` | `admin` | Router admin user. |
| `ROUTER_PASSWORD` | blank | Router admin password, stored in plain text in `.env`. |
| `WHATSAPP_PROVIDER` | `callmebot` | `callmebot` (`CALLMEBOT_PHONE`, `CALLMEBOT_APIKEY`) or `twilio` (`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_WHATSAPP_FROM`, `TWILIO_WHATSAPP_TO`). |

Fine-tuning knobs with safe defaults (`PROBE_DEADLINE_SECONDS`, `STALL_THRESHOLD_SECONDS`,
`WATCHDOG_INTERVAL_SECONDS`, `SEASONAL_*`, `LOADTEST_START_DELAY_SECONDS`, `LOADTEST_RETRY_SECONDS`,
`LOADTEST_BASELINE_SAMPLES`, `PATH_MAX_HOPS`, `PATH_HOP_TIMEOUT_SECONDS`, `PATH_COUNT`, `LAN_PORTS`,
`ALERT_HTTP_TIMEOUT_SECONDS`) are read where they are used in `app/`; their defaults are in the code.

</details>

<a id="router-device-list"></a>
<details>
<summary><b>Router device list</b> (optional, Huawei HiLink routers): MAC, manufacturer and WiFi band from the router</summary>
<br>

On Docker Desktop the scanner cannot see MAC addresses, so the devices table has no manufacturer and weaker names.
A Huawei HiLink router keeps its own list of devices, and the scanner can read it.

**Turn it on** in Settings → Router Device List: the router's address (for example `https://192.168.1.1`), the user
(usually `admin`) and the admin password. It is off by default: nothing is read without an address and a password.

**What it does.** Once per network scan, and at most every 5 minutes, the scanner logs in to the router's web API,
reads its device lists and logs out. Those are the only requests it sends; any other address on the router is refused
before it is sent, because some of the router's settings pages return the WiFi password. It never changes anything
on the router.

**What it adds:** the MAC address, the manufacturer (from the MAC; private addresses show "Randomized MAC"), the
name the router knows, the WiFi band (the *Band* column) and the DHCP vendor class as an OS hint. Where the scanner
has its own MAC, mDNS or DHCP name, that wins. *Online* is still the scanner's own probe: the router remembers
sleeping and departed devices, so it never marks a device online and never adds one.

| Safety | How it is handled |
|---|---|
| Password | Stored in plain text in `.env` (the Settings page writes it) and never shown again; use Remove, then save, to delete it. Like every `.env` setting it is in the container's process environment, and in `docker inspect` once the container is recreated. |
| Wrong password | After one refused login the scanner stops trying, also after a restart (it keeps a salted hash in `/data`, never the password), so the router cannot lock its admin account. The home page shows *Router device list: Login refused*. To try the same password again, use Remove, save, then enter it again. A busy or already-logged-in answer only skips one try. |
| No login on the Settings page | With a password stored, changing the router address, type or user needs the password typed again in the same save, so nobody can send it to another address. |
| Certificate | The router's self-signed HTTPS certificate is not checked. |
| Your own admin session | In testing, the scanner's login and logout did not sign out an admin session that was already open (a scripted session, not a browser tab). |

</details>

## <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/section-security-dark.svg"><img src="docs/assets/section-security-light.svg" width="34" height="28" align="absmiddle" alt=""></picture>Security and privacy

Nothing here has a login, and by default every port is reachable only from the machine running Docker.
Open the topic you need.

<details>
<summary><b>Reaching it from another device</b>: <code>BIND_ADDRESS</code>, SSH tunnel or reverse proxy</summary>
<br>

The home page and settings page (`:8080`) and Grafana (`:3000`) have no login. By default every port is reachable
only from the machine running Docker. To reach them from another device, either:

- set `BIND_ADDRESS=0.0.0.0` in `.env` (then recreate with `docker compose up -d`) and accept that **anyone on that
  network can change the settings**, or
- keep the default and use an SSH tunnel (for a headless Pi, run this on your laptop, then open
  <http://localhost:8080>): `ssh -L 3000:localhost:3000 -L 8080:localhost:8080 pi@<pi-address>`, or
- put an authenticating reverse proxy in front.

</details>

<details>
<summary><b>Grafana and the settings page</b>: view-only dashboard, which host names are accepted, hidden secrets</summary>
<br>

- **Grafana is view-only** (anonymous Viewer role). Signing in is switched off (no login form, no basic auth), so
  not even the admin account can log in; its password is a new random value on every start. The dashboard and
  data source are provisioned from files and cannot be edited in the UI.
- **Settings page access.** Open it by IP address, `localhost`, a single-label name, or a `.local`, `.lan` or
  `.home.arpa` name; any other host name (for example a public domain pointing at it) is refused with HTTP 400.
  A saved alert key and phone number are never sent back to the page, which only says that a value is saved: leave the field empty to keep it, type to replace it, or use Remove to delete it.

</details>

<details>
<summary><b>The network scan</b>: what it probes, how often, and which ranges it accepts</summary>
<br>

- **Scan ranges.** `LAN_SUBNET` and `GATEWAY_IP` must be private (RFC 1918) addresses, and the subnet between /20 and
  /30; anything else is ignored with a log line and nothing is scanned.
- **What it does.** It pings every address in `LAN_SUBNET` every `LAN_SCAN_INTERVAL_SECONDS` (default 600, minimum
  60), then sends `nmap -sV` service probes to the ports in `LAN_PORTS` on every device that answered (OS
  fingerprinting only if `OS_SCAN_ENABLED=true`). There is no setting to switch the scanner off; raise
  `LAN_SCAN_INTERVAL_SECONDS` to slow it down.

> [!CAUTION]
> Scan only networks you own or have permission to scan.

Device names and MAC addresses appear in the *Devices on the local network* panel and stay in your own Prometheus data.
A name that is really a MAC address is shown as a MAC with its vendor, or "Randomized MAC" for private addresses.

</details>

<details>
<summary><b>Container privileges and what leaves your machine</b></summary>
<br>

- **The container runs as root** with the `NET_RAW` capability (raw ICMP for ping/traceroute and the scan)
  and `no-new-privileges`.
- **What leaves your machine:** pings, DNS and HTTP requests to the targets you configure; the Ookla speedtest
  servers (if `LOADTEST_ENABLED=true`); `ipinfo.io` lookups (if `ENRICH=true`) of public IPs that no built-in rule
  recognised (private IPs and the well-known public resolvers are never sent); the WhatsApp provider (only if
  `ALERTS_ENABLED=true`). Grafana update checks and usage reporting are off.
- **Your `.env` may hold alert keys and the router password**: it is git-ignored, never commit it.

</details>

## <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/section-trouble-dark.svg"><img src="docs/assets/section-trouble-light.svg" width="34" height="28" align="absmiddle" alt=""></picture>Troubleshooting

Open the symptom you see.

<details>
<summary><b><code>env file .../.env not found</code></b></summary>
<br>

Run `cp .env.example .env` first (`copy` on Windows).

</details>

<details>
<summary><b><code>port is already allocated</code></b></summary>
<br>

Another program uses 3000, 8080 or 9090. In `docker-compose.yml` change the first port number on that line (for
example `"${BIND_ADDRESS:-127.0.0.1}:3001:3000"`) and run `docker compose up -d` again.

</details>

<details>
<summary><b>Dashboard empty or "No fresh data"</b></summary>
<br>

Wait 1-2 minutes after start; check `docker compose ps` says `healthy` and read `docker logs internet-stability-monitor`.

</details>

<details>
<summary><b>No router row, or the local-network-versus-ISP split is off</b></summary>
<br>

`GATEWAY_IP` is blank. An auto-detected gateway inside `172.16.0.0/12` (Docker's own bridge) is ignored, so nothing
is probed as the router. On a Docker bridge outside that range the row would show Docker's bridge and is always up.
An explicit `GATEWAY_IP` always wins, including a `172.x` value (needed on a host-network install whose real router
is inside `172.16.0.0/12`). `docker logs internet-stability-monitor` shows which gateway was used.

</details>

<details>
<summary><b>The first <code>docker compose up -d --build</code> fails with a DNS or download error</b></summary>
<br>

For example "DNS: transient error" from apk or pip: that is the network during the build, not the project. Run the
same command again.

</details>

<details>
<summary><b>A panel shows no data, or a graph has gaps</b>: the four causes and how to tell them apart</summary>
<br>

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

</details>

## <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/section-tests-dark.svg"><img src="docs/assets/section-tests-light.svg" width="34" height="28" align="absmiddle" alt=""></picture>Tests and contributing

Unit tests, Prometheus rule tests and a Grafana API test run in CI on every push to `main` and every pull request.
All README images are generated: `python3 docs/assets/build_assets.py` rewrites every light and dark SVG in
`docs/assets/` and their contrast measurements in `docs/assets/tokens.json`.

<details>
<summary><b>Running the tests</b></summary>
<br>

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
and every pull request (not the screenshot tests); because the runner is a new install it runs the API test with
`RANGES=15m,1h` and load tests off, with a CI-only compose override (`.github/ci/compose.yml`) that makes the
Docker bridge the gateway and three small containers the internet ping targets, because ICMP to public addresses
from a hosted runner is unreliable. DNS and HTTP probes still use the real internet.

</details>

<details>
<summary><b>README images and screenshots</b></summary>
<br>

- `python3 docs/assets/build_assets.py` rewrites every SVG in `docs/assets/` (hero, diagrams, section and feature
  icons, light and dark) and `docs/assets/tokens.json`. It fails if an SVG is not well-formed, if a text run might
  not fit its space or if any text is below 4.5:1 contrast.
- `NODE_PATH=tests/grafana/node_modules node docs/assets/frame.js raw.png docs/screenshots/<name>.png` frames a
  screenshot (first: `cd tests/grafana && npm ci && npx playwright install chromium`).

</details>

<details>
<summary><b>Repository layout</b></summary>

```
Dockerfile, docker-compose.yml, .env.example
app/
  monitor/     probe loop (monitor.py), gateway detection, outage log, speedtest, traceroute, seasonal baseline, alerts
  lanscan/     nmap + mDNS + SSDP + DHCP local-network device scanner, optional router device list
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

## <picture><source media="(prefers-color-scheme: dark)" srcset="docs/assets/section-license-dark.svg"><img src="docs/assets/section-license-light.svg" width="34" height="28" align="absmiddle" alt=""></picture>License

MIT. See [LICENSE](LICENSE).
