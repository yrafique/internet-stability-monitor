# Tests and contributing

[Back to the README](../README.md)

Unit tests, Prometheus rule tests and a Grafana API test run in CI on every push to `main` and every pull request.

## Running the tests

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

## README images and screenshots

- `python3 docs/assets/build_assets.py` rewrites every SVG in `docs/assets/` (icon, hero and diagrams, light and
  dark) and `docs/assets/tokens.json`. It fails if an SVG is not well-formed, if a text run might
  not fit its space or if any text is below 4.5:1 contrast.
- `NODE_PATH=tests/grafana/node_modules node docs/assets/frame.js raw.png docs/screenshots/<name>.png` frames a
  screenshot (first: `cd tests/grafana && npm ci && npx playwright install chromium`).

### Screenshots from sample data

The dashboard screenshots show made-up data, so no real home network appears in them. `docs/assets/sample_data.py`
writes one week of metrics with a fixed random seed, example addresses and six invented outages.

1. `python3 docs/assets/sample_data.py` writes the metrics (see its docstring for the arguments).
2. `promtool tsdb create-blocks-from openmetrics` turns them into Prometheus blocks in an empty `/data/prometheus`.
3. `promtool tsdb create-blocks-from rules` fills in the recording rules. A rule that reads another rule needs that
   one's blocks first, so run them in dependency order.
4. Start the image on that volume without the monitor and scanner programs, and open the dashboard at 1320 px wide,
   2x scale, UTC, once in each theme.

## Repository layout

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
docs/          guides, screenshots, README images and their generator
```
