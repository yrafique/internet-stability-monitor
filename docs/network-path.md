# Reading the per-hop panels

The **Per-Hop Latency** and **Per-Hop Packet Loss** panels trace the path from the monitor to
`PATH_TARGETS` (default `8.8.8.8`) every `PATH_INTERVAL_SECONDS`. This page shows how to read them.
The table is an **example** (documentation IP addresses, a made-up ISP); your hops will differ, and the
path can change between runs because of load balancing and rerouting.

| Hop | Example IP | Whose it is | Whose problem if it is bad |
|----:|------------|-------------|----------------------------|
| 1 | `172.18.0.1` | Docker bridge (the container's own gateway) | Nobody: an internal Docker hop, ignore it |
| 2 | `192.168.1.1` | Your router (`GATEWAY_IP`) | **You**: WiFi, router, local network |
| 3 | `203.0.113.1` | Your ISP, first hop (access network) | **Your ISP** |
| 4-6 | `198.51.100.x` | Your ISP, aggregation and core | **Your ISP** |
| 7 | *(no reply)* | Often a peering router that does not answer traces | Normal to be blank |
| 8-9 | | The destination's network (here Google) | Rarely actionable for you |
| 10 | `8.8.8.8` | The destination | |

Hop numbers shift if your network has more or fewer devices before the ISP. Reverse DNS names
and the owner column in the dashboard tell you where your ISP's part of the path starts.

## What you will see on Docker

The monitor runs on Docker's bridge network (Docker Desktop, and by default on Linux), so the trace starts at
the Docker bridge hop. On Docker Desktop (macOS/Windows) the real home and ISP hops are hidden behind the VM:
the trace there showed only the bridge and the target (hop 2 was the target itself), so it cannot show the real
hops between your machine and the target. The per-hop view needs Linux (native Docker).

Per-hop loss is coarse with the default `PATH_COUNT=3`: it can only be 0, 33 % or 50 %. The tracer stops probing a
hop at its first unanswered probe, and hops that never answer are omitted rather than drawn as loss.

## Packet loss panel

ICMP loss at a single middle hop is **often harmless**: routers deprioritise replies to trace probes, so
one hop can show 10-40% "loss" while traffic *through* it is fine.

- Loss that appears at a hop and **disappears at later hops** is cosmetic (ICMP rate limiting). Ignore it.
- Loss that **starts at a hop and continues through every later hop to the destination** is real. The
  problem is at or after that hop.

So: real loss starting at your router (hop 2) points at WiFi or the router; starting inside the ISP's
hops points at the ISP (timestamps and the hop IP are the evidence to give them); only in the
destination's hops it is usually not actionable.

## Latency panel

Latency should climb gently hop by hop. Look for a step that then persists:

- A jump at hop 2 is local; WiFi is the prime suspect (a wired host should be flat there).
- A jump inside the ISP's hops is the ISP.
- A large jump where the ISP hands over to the destination's network is normal (distance, handoff).
