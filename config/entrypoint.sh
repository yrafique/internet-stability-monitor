#!/bin/sh
# Container entrypoint, and the wrapper supervisord starts each Python program with.
# .env (mounted at /config/.env) is re-read on every (re)start, so a Settings-UI save
# applies as soon as that program is restarted. It is loaded as literal KEY=value data
# by envfile.py, never sourced: a saved value must not run as shell code.
if [ $# -eq 0 ]; then
  mkdir -p /data/prometheus /data/grafana
  set -- supervisord -n -c /etc/supervisord.conf
fi
exec python -I /app/settings/envfile.py "$@"
