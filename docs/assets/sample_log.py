"""Feeds the sample week, one 30 s round at a time, to the app's own OutageLog, so the event log is what the
real code writes. Runs inside the image (see run_sample.sh): python sample_log.py <sample.om> <outages.jsonl>
"""
import re
import sys
from collections import defaultdict

sys.path.insert(0, "/app/monitor")
from outage_logger import OutageLog  # noqa: E402

GATEWAY = "192.168.1.1"
LINE = re.compile(r'(internet_up|internet_ping_packet_loss_ratio)\{target="([^"]+)".*\} (\S+) (\d+)$')
rounds = defaultdict(lambda: ({}, {}))
with open(sys.argv[1]) as fh:
    for m in filter(None, map(LINE.match, fh)):
        if int(m[4]) % 30 == 0:
            rounds[int(m[4])][m[1] != "internet_up"][m[2]] = float(m[3])
log = OutageLog(path=sys.argv[2], gateway_ip=GATEWAY)
for t in sorted(rounds):
    up, loss = rounds[t]
    log.record({k: int(v) for k, v in up.items()}, now=float(t), gw_loss=loss[GATEWAY])
