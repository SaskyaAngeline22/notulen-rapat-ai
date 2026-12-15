import csv
import statistics as st
import sys


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(p / 100 * (len(v) - 1))))]


def show(label, rows):
    lat = [float(r[3]) for r in rows if r[5] == "1"]
    err = sum(1 for r in rows if r[5] != "1")
    if not lat:
        print(f"{label:<28} tidak ada data")
        return
    pods = len({r[4] for r in rows if r[5] == "1"})
    print(f"{label:<28} n={len(lat):<3} p50={st.median(lat):6.2f}  p95={pct(lat, 95):6.2f}  "
          f"max={max(lat):6.2f}  pod={pods}  error={err}")


for path in sys.argv[1:]:
    rows = [r for r in csv.reader(open(path)) if len(r) == 6 and r[0] and r[1].isdigit()]
    if not rows:
        print(path, "kosong")
        continue
    scen = rows[0][0]
    show(f"{scen} keseluruhan", rows)
    for lo, hi in ((0, 90), (90, 10**9)):
        part = [r for r in rows if lo <= float(r[2]) < hi]
        if part:
            show(f"{scen}  detik {lo}-{hi if hi < 10**9 else 'akhir'}", part)
