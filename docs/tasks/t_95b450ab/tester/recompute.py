"""Independent recompute of FS/WS from handcheck.json (stdlib only, no meteoman).

Run from the repo root: python3 docs/tasks/t_95b450ab/tester/recompute.py
"""

import csv
import json

d = json.load(open("tests/fixtures/tmy/handcheck.json"))
W = dict(
    db_max=1, db_min=1, db_mean=2, dp_max=1, dp_min=1, dp_mean=2, ws_max=1, ws_mean=1, ghi=5, dni=5
)
W = {k: v / 20 for k, v in W.items()}
yrs = d["years"]


def cdf(s, x):
    return sum(1 for v in s if v <= x) / len(s)


exp = {r["year"]: r for r in csv.DictReader(open("tests/fixtures/tmy/handcheck_expected.csv"))}
worst = 0.0
ws = {}
for y, idx in yrs.items():
    fsd = {}
    for k in W:
        lt = [v for yy in yrs.values() for v in yy[k]]
        c = idx[k]
        fsd[k] = sum(abs(cdf(c, x) - cdf(lt, x)) for x in c) / len(c)
        worst = max(worst, abs(fsd[k] - float(exp[y][k])))
    ws[y] = sum(W[k] * fsd[k] for k in W)
    worst = max(worst, abs(ws[y] - float(exp[y]["ws"])))
print("keys:", [k for k in d if k != "years"], "years:", list(yrs))
print("max abs diff vs CSV (all 60 FS + 6 WS):", worst)
print("WS:", {y: round(v, 9) for y, v in ws.items()})
