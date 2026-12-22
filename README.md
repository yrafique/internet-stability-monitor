<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
    <img src="docs/assets/hero-light.svg" width="720" alt="Internet Stability Monitor. Is it your network, or your ISP? Two latency traces, one for the internet and one for the router. The internet trace spikes, then stops answering for several rounds, shown as failed probes in an outage band, while the router keeps answering. The verdict is ISP.">
  </picture>
</h1>

<p align="center">
  <a href="https://github.com/yrafique/Network-Tools-Home-Connection-Monitor/actions/workflows/tests.yml"><img src="https://github.com/yrafique/Network-Tools-Home-Connection-Monitor/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-0A84FF" alt="Licence: MIT"></a>
  <a href="docs/install.md"><img src="https://img.shields.io/badge/runs_on-Linux_%C2%B7_Raspberry_Pi_%C2%B7_macOS_%C2%B7_Windows-555" alt="Runs on Linux, Raspberry Pi, macOS and Windows"></a>
</p>

When the internet drops, the first question is whose fault it is. This monitor pings your router and the internet
every 30 seconds, logs every outage, latency spike and slowdown, and tells you whether the problem was in your local
network or at your ISP. It is one Docker container with a Grafana dashboard and 30 days of history.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/overview-dark.png">
  <img src="docs/screenshots/overview-light.png" width="100%" alt="Top of the dashboard during a sample outage: the ISP is down with 100% packet loss, the router is up at 2.72 ms, and the verdict tile says ISP / internet problem, beside packet loss and latency graphs for each side. Sample data.">
</picture>

<p align="center"><sub>The real dashboard, filled with made-up sample data, during an invented ISP outage. <a href="docs/dashboard.md">See every screen</a>.</sub></p>

## How it decides

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/local-or-isp-dark.svg">
    <img src="docs/assets/local-or-isp-light.svg" width="640" alt="The monitor pings the router, and pings 1.1.1.1, 8.8.8.8 and 9.9.9.9 and times DNS and HTTP on the internet side. Router and internet answer: all good. Router answers, internet does not: ISP. Router does not answer: local network, and the internet cannot be judged.">
  </picture>
</p>

An outage opens after three failed rounds in a row, and its start is dated back to the first one. While the local
network is down, the internet is shown as unknown, never as down.

## What it measures

| What | How |
|---|---|
| **Latency, jitter, packet loss** | 10 pings each to your router, 1.1.1.1, 8.8.8.8 and 9.9.9.9, every 30 seconds |
| **DNS and HTTP timing** | how long name lookups and a full page fetch take |
| **The path, hop by hop** | a traceroute every 10 minutes, with latency and loss per hop |
| **Speed and bufferbloat** | an Ookla speed test every 3 hours, and an A–F grade for how much latency grows under load |
| **Devices** | a scan of your own subnet every 10 minutes, with open ports |
| **Outages** | a log of each one with its side, and an optional WhatsApp message |

## Architecture

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/architecture-dark.svg">
    <img src="docs/assets/architecture-light.svg" width="640" alt="One container in which supervisord runs five programs. The monitor on port 8000 probes the router and the internet; the scanner on port 8001 probes your devices. Prometheus on port 9090 collects from both and feeds Grafana on port 3000. The web page on port 8080 shows status and edits settings. History and the outage log live in the volume at /data.">
  </picture>
</p>

[How each measurement works](docs/how-it-works.md) · [Reading the per-hop panels](docs/network-path.md)

## Quick start

You need Docker 24 or later with Compose v2.

```bash
git clone https://github.com/yrafique/Network-Tools-Home-Connection-Monitor.git
cd Network-Tools-Home-Connection-Monitor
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

## Configuration

Everything except `GATEWAY_IP` can stay at its default. These are the ones people change;
[all settings](docs/configuration.md) are in the docs, and the page at `:8080/settings` can change most of them.

| Variable | What it does |
|---|---|
| `GATEWAY_IP` | Your router's address. Blank by default. |
| `BIND_ADDRESS` | Who can open the pages: `127.0.0.1` (default) for this machine only, `0.0.0.0` for the whole network. |
| `LAN_SUBNET` | Subnet the device scan sweeps. Defaults to the /24 around `GATEWAY_IP`. |
| `LOADTEST_ENABLED` | Speed and bufferbloat tests. On by default. |
| `ALERTS_ENABLED` | WhatsApp message when an outage starts and ends. Off by default. |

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

## Tests

133 unit tests, Prometheus rule tests and a check of every Grafana panel. All three run in CI on each push to `main`
and each pull request.

```bash
tests/run_unit.sh
```

[Running the others, and the repository layout](docs/development.md) · [Troubleshooting](docs/troubleshooting.md)

## Licence

[MIT](LICENSE)
