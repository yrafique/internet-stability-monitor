# Install

[Back to the README](../README.md)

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

## Platform notes: Linux and Raspberry Pi, macOS, Windows

| Host | Notes |
|---|---|
| Linux / Raspberry Pi | Install Docker: `curl -fsSL https://get.docker.com \| sh`. 64-bit OS recommended. Set `GATEWAY_IP`. |
| macOS / Windows (Docker Desktop, WSL2 on Windows) | Set `GATEWAY_IP`. On Windows use `copy .env.example .env`. |
| All | The container sits behind Docker's NAT, so the scanner itself finds devices by ping and sees no MAC addresses, Bonjour or UPnP, and the per-hop path starts with the Docker bridge hop. A MAC address and its manufacturer still show for a device the router names by its MAC, and for every device the router knows when the optional [router device list](configuration.md#router-device-list) is on, which also adds the WiFi band. On Docker Desktop (macOS/Windows) the path trace cannot show the real hops between your machine and the target (it showed only the bridge and the target), so the per-hop view needs Linux with native Docker. Device names still give most devices a type (Phone, Tablet, Watch, TV / Streaming, Speaker, Game Console, Camera, Computer) where MAC addresses, Bonjour and UPnP are hidden, as on Docker Desktop for Mac. |

Scripts use LF line endings on every OS (`.gitattributes`).

## Update, stop and uninstall

| To | Run |
|---|---|
| Update | `git pull && docker compose up -d --build` |
| Stop | `docker compose stop` (`docker compose start` resumes) |
| Uninstall | `docker compose down -v --rmi local`, then delete the directory |

> `docker compose down -v --rmi local` removes the container, the image and **all collected history** (volume
> `internet-stability-monitor_ism-data`); without `-v` the history stays.

## Upgrading from the older multi-container version

Its volumes are not reused (history starts fresh). Old `.env` keys such as `PROMETHEUS_URL`, `OUTAGE_LOG_PATH`
and `GRAFANA_USER` / `GRAFANA_PASSWORD` are ignored and can be deleted.
