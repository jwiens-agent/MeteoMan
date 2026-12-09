"""Compare the vendored IDD extract and writer field tables with the official 26.2 Energy+.idd.in.

Usage: uv run python docs/tasks/t_8815f7d5/tester/check_idd.py /path/to/Energy+.idd.in
"""

import re
import sys

from meteoman.ddy.writer import DESIGN_DAY_FIELDS, SITE_LOCATION_FIELDS

off = open(sys.argv[1], encoding="utf-8").read().split("\n")
fx = open("tests/fixtures/ddy/designday_idd_26_2.txt", encoding="utf-8").read().split("\n")
sep = [k for k, line in enumerate(fx) if line.startswith("!---")][0]
body = fx[sep + 1 :]
while body and body[-1] == "":
    body.pop()


def obj(start):
    j = start + 1
    while j < len(off) and not (off[j] and not off[j][0].isspace() and not off[j].startswith("!")):
        j += 1
    return off[start:j]


s0 = off.index("Site:Location,")
d0 = off.index("SizingPeriod:DesignDay,")
site, dd = obj(s0), obj(d0)
exp = site + dd
while exp and exp[-1].strip() == "":
    exp.pop()
print("fixture body lines", len(body), "official lines", len(exp), "identical:", exp == body)


def fields(lines):
    out, cur = [], None
    for line in lines:
        m = re.match(r"\s+([AN]\d+)\s*[,;]\s*\\field (.*)", line)
        if m:
            cur = [m.group(2).strip(), ""]
            out.append(cur)
        m = re.match(r"\s+\\units (\S+)", line)
        if m and cur:
            cur[1] = m.group(1)
    return [tuple(x) for x in out]


f = fields(dd)
print("design day IDD fields", len(f), "writer fields", len(DESIGN_DAY_FIELDS))
print("design day names+units match:", f == list(DESIGN_DAY_FIELDS))
for a, b in zip(f, DESIGN_DAY_FIELDS, strict=False):
    if a != b:
        print(" diff", a, b)
sf = fields(site)
print("site IDD fields", len(sf), "writer", len(SITE_LOCATION_FIELDS))
print("site first 5 match:", sf[:5] == list(SITE_LOCATION_FIELDS))
