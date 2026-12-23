# How it works

[Back to the README](../README.md) · [The path, hop by hop](network-path.md)

**Internet Stability Monitor** watches a home or office internet connection around the clock and shows every drop,
latency spike, packet-loss burst and slowdown in a Grafana dashboard. For each problem it tells you where it was:
in your local network (WiFi, LAN or router) or at your ISP. One Docker container. Runs on Linux, a Raspberry Pi,
macOS and Windows (Docker Desktop). Prometheus keeps 30 days of history.

## What it measures

| What | How |
|---|---|
| **Latency, jitter and packet loss** | 10 pings to your router and to 1.1.1.1, 8.8.8.8 and 9.9.9.9, every 30 seconds. |
| **DNS and HTTP timing** | How long name lookups and a full HTTP GET take, per host. |
| **The path, hop by hop** | A traceroute to 8.8.8.8 every 10 minutes, with latency and loss per hop. |
| **Speed and bufferbloat** | An Ookla speed test every 3 hours and an A–F grade for how much latency grows under load. |
| **Devices on the network** | An nmap, mDNS, SSDP and DHCP scan of your subnet every 10 minutes, with open ports. Each device is typed by its name first, then by MAC vendor, OS, mDNS or SSDP, service banners and open ports. |
| **Outage log and alerts** | Every outage, labelled local network or ISP, kept in a log file; an optional WhatsApp message when one starts and ends. |

> [!WARNING]
> **The speed test uses real data**: about 90 MB per run on a 50/25 Mbps line (about 0.5 GB a day at the default
> interval), gigabytes per run on gigabit. Turn it off on metered links with `LOADTEST_ENABLED=false`.

## Local network or ISP?

<picture>
  <source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="assets/decision-phone-dark.svg">
  <source media="(max-width: 600px)" srcset="assets/decision-phone-light.svg">
  <source media="(prefers-color-scheme: dark)" srcset="assets/decision-dark.svg">
  <img src="assets/decision-light.svg" width="100%" alt="Each 30 second round is judged in order. If the router does not answer, it is your network, and the internet side is on hold. If any internet target answers, the internet is up. If none does and the router lost at least half its pings, it is your network; otherwise it is the ISP. Three failures in a row open an outage, dated back to the first; the first reply closes it. If no round finishes for 60 seconds the data is blanked and shown as no data, never as down.">
</picture>

The monitor pings your router as well as the internet, so it can tell whose side a problem is on.

- It blames the **local network** when the router stops answering, or when the router loses at least half of its
  pings while every internet target fails at the same time.
- It blames the **ISP** only when every internet target fails while the router answers well.
- Heavy loss to the router while the internet still answers is not counted as an outage of either kind.
- While the local network is down the internet is shown as unknown, never as down.
- An outage opens after 3 failed rounds in a row (a round runs every 30 seconds by default), and its start is dated back to
  the first failed round.

<sub>Colours in the pictures: blue is your side (local network), violet the ISP's, green healthy, orange degraded or caution, red an outage or a problem. Every colour also comes with a word or a symbol.</sub>

## Pages and ports

| URL | What |
|---|---|
| `:8080` | Home page (setup check, status, links); settings form at `/settings` (edits `.env`, restarts the affected program) |
| `:3000` | Grafana dashboard |
| `:9090` | Prometheus |
| `:8000/metrics`, `:8001/metrics` | raw monitor / network-scan metrics |

> [!NOTE]
> By default all five ports are published on `127.0.0.1` only, so these URLs work on the machine running Docker.
> To open them to your home network, see [Security and privacy](security.md).

Outages are appended to `/data/outages.jsonl` in the volume:
`docker exec internet-stability-monitor cat /data/outages.jsonl`.

## How each measurement works

| Measurement | How |
|---|---|
| **DNS time** | A lookup through the container's resolver (Docker's embedded DNS, then your upstream), so it mostly measures how fast the upstream answers from its cache. |
| **HTTP time** | A fresh connection each time: DNS + TCP + TLS + the full body, redirects followed. An HTTP error status (404, 500...) still counts as a timed success; only a failure to connect or a timeout counts as down. |
| **Per-hop path** (`PATH_TARGETS`) | Inside Docker's bridge network (always on Docker Desktop, and by default on Linux) the trace starts at the Docker bridge hop, and on Docker Desktop the real home and ISP hops are hidden behind the VM. With `PATH_COUNT=3`, per-hop loss is coarse (0, 33 % or 50 %); a hop is not probed further after its first unanswered probe, and hops that never answer are left out rather than shown as loss. See [The path, hop by hop](network-path.md). |
| **Bufferbloat grade** | The latency added while the line is saturated: A under 30 ms, B under 60, C under 200, D under 400, F 400 or more. |
| **Uptime %** | Internet (ISP) uptime over the time that could be measured. Local-network outages and time when the monitor was offline are left out; **Measured** shows how much of the range had fresh data. |
| **Anomaly z-score** | Compares each target's latency with its own median over the last 6 hours, scaled by the spread of that window, so one spike does not move the baseline. |
