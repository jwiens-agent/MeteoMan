"""Independent expected-value calculation for handcheck.json (plain Python only).

Deliberately shares no code with meteoman: no numpy, no pandas, no meteoman import.
Run from the repo root:  python3 tests/fixtures/tmy/gen_handcheck.py
It (re)writes handcheck.json (inputs), handcheck_expected.csv (FS/WS per year) and
handcheck_ranking.csv (candidates, ranking, persistence). Inputs are small integers
(many repeated, to exercise ties), so every CDF value is an exact fraction k/n and the
numbers can be re-derived by hand or in a spreadsheet.
"""

import csv
import json
import random
from pathlib import Path

HERE = Path(__file__).parent
NAMES = [
    "db_max", "db_min", "db_mean", "dp_max", "dp_min", "dp_mean",
    "ws_max", "ws_mean", "ghi", "dni",
]  # fmt: skip
W = {  # in twentieths
    "db_max": 1, "db_min": 1, "db_mean": 2, "dp_max": 1, "dp_min": 1, "dp_mean": 2,
    "ws_max": 1, "ws_mean": 1, "ghi": 5, "dni": 5,
}  # fmt: skip
YEARS = [2001, 2002, 2003, 2004, 2005, 2006]
NDAYS = 30
MONTH = 6


def make_inputs():
    rnd = random.Random(21)
    base = {
        "db_max": 25, "db_min": 12, "db_mean": 18, "dp_max": 15, "dp_min": 6,
        "dp_mean": 10, "ws_max": 8, "ws_mean": 4, "ghi": 5000, "dni": 6000,
    }  # fmt: skip
    spread = {
        "db_max": 6, "db_min": 5, "db_mean": 5, "dp_max": 5, "dp_min": 5,
        "dp_mean": 5, "ws_max": 4, "ws_mean": 3, "ghi": 1500, "dni": 2500,
    }  # fmt: skip
    data = {}
    for yi, y in enumerate(YEARS):
        shift = (yi - 2.5) / 2.5  # years differ systematically
        data[str(y)] = {
            k: [
                base[k] + round(spread[k] * (shift * rnd.random() + rnd.randint(-5, 5) / 5))
                for _ in range(NDAYS)
            ]
            for k in NAMES
        }
    return {"month": MONTH, "ndays": NDAYS, "years": data}


def cdf(sample, x):
    return sum(1 for s in sample if s <= x) / len(sample)


def quantile(sample, q):  # linear interpolation, same definition as numpy's default
    s = sorted(sample)
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def runs(flags):
    n = longest = cur = 0
    for f in flags:
        if f:
            if not cur:
                n += 1
            cur += 1
            longest = max(longest, cur)
        else:
            cur = 0
    return n, longest


def main():
    inp = make_inputs()
    (HERE / "handcheck.json").write_text(json.dumps(inp, indent=1) + "\n")
    years = inp["years"]
    pooled = {k: [x for y in years for x in years[y][k]] for k in NAMES}

    fs = {
        y: {
            k: sum(abs(cdf(years[y][k], x) - cdf(pooled[k], x)) for x in years[y][k])
            / len(years[y][k])
            for k in NAMES
        }
        for y in years
    }
    ws = {y: sum(W[k] / 20 * fs[y][k] for k in NAMES) for y in years}
    with open(HERE / "handcheck_expected.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["year", *NAMES, "ws"])
        for y in years:
            w.writerow([y, *[repr(fs[y][k]) for k in NAMES], repr(ws[y])])

    pre = sorted(years, key=lambda y: (ws[y], y))[:5]
    lt_mean = sum(pooled["ghi"]) / len(pooled["ghi"])
    lt_med = quantile(pooled["ghi"], 0.5)
    dm = {y: abs(sum(years[y]["ghi"]) / NDAYS - lt_mean) for y in pre}
    dd = {y: abs(quantile(years[y]["ghi"], 0.5) - lt_med) for y in pre}

    def rk(d):
        return {y: sorted(d.values()).index(d[y]) + 1 for y in d}

    rm, rd = rk(dm), rk(dd)
    ranked = sorted(pre, key=lambda y: (rm[y] + rd[y], ws[y], y))

    hot = quantile(pooled["db_mean"], 0.67)
    cold = quantile(pooled["db_mean"], 0.33)
    lo = quantile(pooled["ghi"], 0.33)
    dlo = quantile(pooled["dni"], 0.33)
    st = {}
    for y in pre:
        st[y] = {
            "db_hot": runs([x > hot for x in years[y]["db_mean"]]),
            "db_cold": runs([x < cold for x in years[y]["db_mean"]]),
            "ghi_low": runs([x < lo for x in years[y]["ghi"]]),
            "dni_low": runs([x < dlo for x in years[y]["dni"]]),
        }
    excl = {y: [] for y in pre}
    for c in ("db_hot", "db_cold", "ghi_low", "dni_low"):
        mx_l = max(st[y][c][1] for y in pre)
        ns = sorted((st[y][c][0] for y in pre), reverse=True)
        mx_n = ns[0] if ns[0] > 0 and ns[0] > ns[1] else None  # unique maximum only
        for y in pre:
            n, longest = st[y][c]
            if mx_l > 0 and longest == mx_l:
                excl[y].append(f"longest_run:{c}")
            if mx_n is not None and n == mx_n:
                excl[y].append(f"most_runs:{c}")
            if n == 0:
                excl[y].append(f"zero_runs:{c}")
    survivors = [y for y in ranked if not excl[y]]
    chosen = survivors[0] if survivors else ranked[0]
    with open(HERE / "handcheck_ranking.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["rank", "year", "ghi_mean_diff", "ghi_median_diff", "exclusions", "chosen"])
        for i, y in enumerate(ranked, 1):
            w.writerow([i, y, repr(dm[y]), repr(dd[y]), ";".join(excl[y]), int(y == chosen)])
    print("ws", {y: round(ws[y], 6) for y in ws})
    print("ranked", ranked, "excl", excl, "chosen", chosen)


if __name__ == "__main__":
    main()
