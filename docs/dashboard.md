# The dashboard, screen by screen

[Back to the README](../README.md)

These are real screenshots of the running dashboard, filled with [made-up sample data](development.md#screenshots-from-sample-data).
No real network appears in them.

## Home page

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/home-dark.png">
  <img src="screenshots/home-light.png" width="100%" alt="The home page: the verdict Your internet is working, a two-part path for your network and your ISP, latency, packet loss and the last outage. Sample data.">
</picture>

<sub>The home page on port 8080 says in one line whether the internet works. Further down it checks your setup. Sample data.</sub>

## Is it up, and whose side is the problem on?

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/overview-dark.png">
  <img src="screenshots/overview-light.png" width="100%" alt="Top of the dashboard during a sample outage: the ISP is down with 100% packet loss, the router is up at 2.72 ms, and the verdict tile says ISP / internet problem, beside packet loss and latency graphs for each side. Sample data.">
</picture>

<sub>The top of the dashboard answers two questions: is it up, and whose side is the problem on. Sample data, during an invented ISP outage.</sub>

## Outages

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/outages-dark.png">
  <img src="screenshots/outages-light.png" width="100%" alt="Outage timeline with separate rows for the local network and the ISP, outage counts for the selected range, and a summary table with counts and durations per side. Sample data.">
</picture>

<sub>Every outage is logged with its start, its length and its side. Sample data.</sub>

## Latency, jitter, DNS and HTTP

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/latency-dark.png">
  <img src="screenshots/latency-light.png" width="100%" alt="Latency per target, jitter, DNS resolution time and HTTP response time over 24 hours; solid lines show the average and dashed lines the worst reading. Sample data.">
</picture>

<sub>Average (solid) and worst (dashed) per interval, so short spikes stay visible on long ranges. Sample data.</sub>

## Speed and bufferbloat

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/speed-dark.png">
  <img src="screenshots/speed-light.png" width="100%" alt="Bufferbloat grade B, latency at idle and under download and upload load, download and upload speed over a week, and the latest speed. Sample data.">
</picture>

<sub>Speed tests every 3 hours, and how much latency grows while the line is full. Sample data.</sub>

## Devices

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/devices-dark.png">
  <img src="screenshots/devices-light.png" width="100%" alt="Counts of devices responding now and known devices, the last scan and subnet, a table of devices with type, name, OS hint, manufacturer, MAC address, WiFi band and online state, and a table of open ports. Example devices.">
</picture>

<sub>Devices and open ports on your subnet, typed by their names; MAC, manufacturer and band come from the optional router device list. Example devices.</sub>

## Settings

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/settings-dark.png">
  <img src="screenshots/settings-light.png" width="100%" alt="The top of the settings page: a list of sections on the left, and What to test with the router IP address, the scan range and the target lists, each with a short explanation, above a bar with Save only and Save and apply.">
</picture>

<sub>The settings page at <code>localhost:8080/settings</code> edits <code>.env</code> and restarts only what changed. Example addresses.</sub>
