# Settings

[Back to the README](../README.md)

All optional, in `.env`. Changes apply on `docker compose up -d` or from the settings page at
<http://localhost:8080/settings>. Set `GATEWAY_IP` (see [Install](install.md)); everything else can stay at its default.

## All settings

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
| `ENRICH` | `true` | Label IPs with owner names (rDNS, then ipinfo.io for public IPs no built-in rule matched; see [Security and privacy](security.md)). |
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

## Router device list

Optional, for Huawei HiLink routers: MAC, manufacturer and WiFi band from the router.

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
