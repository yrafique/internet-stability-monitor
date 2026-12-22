# Troubleshooting

[Back to the README](../README.md)

## `env file .../.env not found`

Run `cp .env.example .env` first (`copy` on Windows).

## `port is already allocated`

Another program uses 3000, 8080 or 9090. In `docker-compose.yml` change the first port number on that line (for
example `"${BIND_ADDRESS:-127.0.0.1}:3001:3000"`) and run `docker compose up -d` again.

## Dashboard empty or "No fresh data"

Wait 1-2 minutes after start; check `docker compose ps` says `healthy` and read `docker logs internet-stability-monitor`.

## No router row, or the local-network-versus-ISP split is off

`GATEWAY_IP` is blank. An auto-detected gateway inside `172.16.0.0/12` (Docker's own bridge) is ignored, so nothing
is probed as the router. On a Docker bridge outside that range the row would show Docker's bridge and is always up.
An explicit `GATEWAY_IP` always wins, including a `172.x` value (needed on a host-network install whose real router
is inside `172.16.0.0/12`). `docker logs internet-stability-monitor` shows which gateway was used.

## The first `docker compose up -d --build` fails with a DNS or download error

For example "DNS: transient error" from apk or pip: that is the network during the build, not the project. Run the
same command again.

## A panel shows no data, or a graph has gaps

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
