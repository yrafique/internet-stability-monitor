#!/usr/bin/env python3
"""Merge out/api_results.json + out/visual_results.json into out/report.md and print the summary table."""
import json, os, datetime
O = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
def load(n):
    try: return {(r[0], r[1]): r for r in json.load(open(os.path.join(O, n)))}
    except Exception: return {}
api, vis = load("api_results.json"), load("visual_results.json")
lines = ["| dashboard | panel | API | visual | reason |", "|---|---|---|---|---|"]
bad = 0
for k in list(api) + [k for k in vis if k not in api]:
    a, v = api.get(k), vis.get(k)
    st = [x[2] if x else "n/a" for x in (a, v)]
    why = "; ".join(f"{n}: {x[3]}" for n, x in (("api", a), ("visual", v)) if x and x[3])
    bad += "FAIL" in st
    lines.append(f"| {k[0]} | {k[1]} | {st[0]} | {st[1]} | {why.replace('|', '/')} |")
if not api or not vis: bad += 1; lines.append("| (run) | missing results | FAIL | FAIL | api or visual test did not produce results |")
txt = f"# Grafana panel report {datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n\n" + "\n".join(lines) + f"\n\n{bad} failing\n"
open(os.path.join(O, "report.md"), "w", encoding="utf-8").write(txt)
print(txt)
raise SystemExit(1 if bad else 0)
