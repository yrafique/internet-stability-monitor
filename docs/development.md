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

`python3 docs/assets/build_assets.py` rewrites every SVG in `docs/assets/` (icon, hero, event log and diagrams; light and
dark; wide and phone) and `docs/assets/tokens.json`. It fails if an SVG is not well-formed, if a text run might not fit its
space or if any text is below 4.5:1 contrast.

### Screenshots from sample data

The screenshots show made-up data, so no real home network appears in them.

```bash
docs/assets/run_sample.sh          # about 5 minutes; prints when the last sample outage starts
python3 docs/assets/shoot.py       # while that outage is open; needs playwright and Pillow
docker rm -f ism-sample && docker volume rm ism-sample-data
```

1. `sample_data.py` writes one week of metrics with a fixed random seed, example addresses and six invented outages.
2. `run_sample.sh` loads them into an empty Prometheus with `promtool`, evaluates the real `rules.yml` over them, and starts
   the image on that volume as `ism-sample`, on ports 13000 and 18080. The monitor and scanner programs are left out, so
   it probes and scans nothing.
3. `sample_log.py` feeds the same week to the app's own `OutageLog`, which writes the event log. The event log picture is
   drawn from its closed outages:
   `docker exec ism-sample cat /data/outages.jsonl | jq -c 'select(.scope and .event=="outage_end")' > docs/assets/event-log.jsonl`
4. `shoot.py` captures the pages at 2x or 3x in both themes and puts them in a frame that says "sample data".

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
