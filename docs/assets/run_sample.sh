#!/bin/sh
# Starts the real image on the made-up week from sample_data.py, for the README screenshots.
# The monitor and scanner programs are left out, so it probes and scans nothing.
#
# Usage, from the repo root: docs/assets/run_sample.sh [seconds until the last sample outage starts, default 300]
#   http://127.0.0.1:13000 dashboard, http://127.0.0.1:18080 home page
# Stop it: docker rm -f ism-sample && docker volume rm ism-sample-data
set -eu
cd "$(dirname "$0")/../.."
NAME=ism-sample VOL=ism-sample-data PROM=prom/prometheus:v2.55.1
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
docker rm -f $NAME >/dev/null 2>&1 || true
docker volume rm $VOL >/dev/null 2>&1 || true
docker build -q -t $NAME . >/dev/null

# The last sample outage starts 9.2 h before the "now" given to sample_data.py.
NOW=$(( $(date +%s) + ${1:-300} + 33120 ))
python3 docs/assets/sample_data.py $NOW > "$WORK/sample.om"

# Nothing to scrape: every value on screen comes from the sample file.
printf 'global: {scrape_interval: 15s}\n' > "$WORK/prometheus.yml"
# Recording rules read each other up to four deep, so they are evaluated in four passes over the result of the last.
cat > "$WORK/load.sh" <<'EOF'
set -e
mkdir -p /data/prometheus /tmp/pass
promtool tsdb create-blocks-from openmetrics /work/sample.om /data/prometheus >/dev/null
ls /data/prometheus > /tmp/base
for pass in 1 2 3 4; do
  prometheus --config.file=/work/prometheus.yml --storage.tsdb.path=/data/prometheus --storage.tsdb.retention.time=30d >/tmp/prom.log 2>&1 &
  until wget -qO /dev/null http://localhost:9090/-/ready 2>/dev/null; do sleep 1; done
  rm -rf /tmp/pass/*
  promtool tsdb create-blocks-from rules --start=$1 --end=$2 --eval-interval=15s --output-dir=/tmp/pass /rules.yml >/tmp/rules.log 2>&1 || { tail /tmp/rules.log; exit 1; }
  kill $!; wait $! || true
  for d in /data/prometheus/01*; do grep -q "$(basename $d)" /tmp/base || rm -rf "$d"; done
  mv /tmp/pass/* /data/prometheus/
  echo "rules pass $pass done"
done
EOF
docker run --rm --name $NAME-load --user root --entrypoint sh -v $VOL:/data -v "$WORK:/work:ro" \
  -v "$PWD/config/prometheus/rules.yml:/rules.yml:ro" $PROM /work/load.sh $((NOW - 604800)) $((NOW + 7200))
# The event log, written by the app's own OutageLog
docker run --rm --network none -e ENRICH=false --entrypoint python -v $VOL:/data -v "$WORK:/work:ro" \
  -v "$PWD/docs/assets/sample_log.py:/sample_log.py:ro" $NAME /sample_log.py /work/sample.om /data/outages.jsonl >/dev/null

# supervisord without [program:monitor] and [program:lanscan]
awk '/^\[/{skip = /program:(monitor|lanscan)/} !skip' config/supervisord.conf > "$WORK/supervisord.conf"
sed 's/^GATEWAY_IP=.*/GATEWAY_IP=192.168.1.1/' .env.example > "$WORK/env"
docker create --name $NAME -p 127.0.0.1:13000:3000 -p 127.0.0.1:18080:8080 -v $VOL:/data $NAME >/dev/null
docker cp -q "$WORK/supervisord.conf" $NAME:/etc/supervisord.conf
docker cp -q "$WORK/prometheus.yml" $NAME:/etc/prometheus/prometheus.yml
mkdir "$WORK/config"; cp "$WORK/env" "$WORK/config/.env"; docker cp -q "$WORK/config" $NAME:/
docker start $NAME >/dev/null
echo "sample outage starts at $(( NOW - 33120 )) (unix), week ends at $NOW"
