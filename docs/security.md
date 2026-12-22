# Security and privacy

[Back to the README](../README.md)

Nothing here has a login, and by default every port is reachable only from the machine running Docker.

## Reaching it from another device

The home page and settings page (`:8080`) and Grafana (`:3000`) have no login. By default every port is reachable
only from the machine running Docker. To reach them from another device, either:

- set `BIND_ADDRESS=0.0.0.0` in `.env` (then recreate with `docker compose up -d`) and accept that **anyone on that
  network can change the settings**, or
- keep the default and use an SSH tunnel (for a headless Pi, run this on your laptop, then open
  <http://localhost:8080>): `ssh -L 3000:localhost:3000 -L 8080:localhost:8080 pi@<pi-address>`, or
- put an authenticating reverse proxy in front.

## Grafana and the settings page

- **Grafana is view-only** (anonymous Viewer role). Signing in is switched off (no login form, no basic auth), so
  not even the admin account can log in; its password is a new random value on every start. The dashboard and
  data source are provisioned from files and cannot be edited in the UI.
- **Settings page access.** Open it by IP address, `localhost`, a single-label name, or a `.local`, `.lan` or
  `.home.arpa` name; any other host name (for example a public domain pointing at it) is refused with HTTP 400.
  A saved alert key and phone number are never sent back to the page, which only says that a value is saved: leave the field empty to keep it, type to replace it, or use Remove to delete it.

## The network scan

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

## Container privileges and what leaves your machine

- **The container runs as root** with the `NET_RAW` capability (raw ICMP for ping/traceroute and the scan)
  and `no-new-privileges`.
- **What leaves your machine:** pings, DNS and HTTP requests to the targets you configure; the Ookla speedtest
  servers (if `LOADTEST_ENABLED=true`); `ipinfo.io` lookups (if `ENRICH=true`) of public IPs that no built-in rule
  recognised (private IPs and the well-known public resolvers are never sent); the WhatsApp provider (only if
  `ALERTS_ENABLED=true`). Grafana update checks and usage reporting are off.
- **Your `.env` may hold alert keys and the router password**: it is git-ignored, never commit it.
