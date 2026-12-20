#!/usr/bin/env python3
"""Ringkas data mentah eksperimen (hasil/skenario-*_u*_r*) menjadi tabel dan grafik untuk laporan.

Pakai: python3 scripts/analyze_results.py [--dir hasil] [--out docs/hasil-eksperimen]
Keluaran: ringkasan_run.csv, ringkasan_skenario.csv, ringkasan.md, dan grafik .png di folder --out.
Skrip ini hanya membaca data; angka tidak diisi dari asumsi. Run dengan job selesai < 20 diberi tanda
karena p95/p99 tidak bermakna pada sampel sekecil itu.
"""
import argparse, glob, os, re, statistics as st
import pandas as pd


def parse_cpustat(path):
    """-> {pod: {nr_periods, nr_throttled, throttled_usec}} dari berkas snapshot run_skenario.sh."""
    res = {}
    if not os.path.isfile(path):
        return res
    for line in open(path):
        parts = line.split()
        if len(parts) < 3:
            continue
        kv = dict(zip(parts[1::2], parts[2::2]))
        res[parts[0].split("/")[-1]] = {k: int(kv.get(k, 0)) for k in ("nr_periods", "nr_throttled", "throttled_usec")}
    return res


def throttle(prefix):
    b, a = parse_cpustat(prefix + ".cpustat_before.txt"), parse_cpustat(prefix + ".cpustat_after.txt")
    d = {"nr_periods": 0, "nr_throttled": 0, "throttled_usec": 0}
    for pod, after in a.items():
        before = b.get(pod, {k: 0 for k in d})   # pod baru (HPA): cgroup mulai dari 0
        for k in d:
            d[k] += max(after[k] - before[k], 0)
    d["throttle_ratio"] = d["nr_throttled"] / d["nr_periods"] if d["nr_periods"] else float("nan")
    return d


def restarts(prefix):
    n, oom = 0, 0
    p = prefix + ".restarts.txt"
    if os.path.isfile(p):
        for line in open(p):
            m = re.search(r"restart=(\d+) lastReason=(\S+)", line)
            if m:
                n += int(m.group(1)); oom += m.group(2) == "OOMKilled"
    return n, oom


def scale_up_seconds(prefix):
    p = prefix + ".replicas.txt"
    if not os.path.isfile(p):
        return float("nan")
    rows = [(int(l.split()[0]), l.split("=")[1].strip() or "0") for l in open(p) if "replika=" in l]
    rows = [(t, int(r) if r.isdigit() else 0) for t, r in rows]
    if not rows:
        return float("nan")
    t0 = rows[0][0]
    for t, r in rows:
        if r >= 2:
            return t - t0
    return float("nan")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="hasil"); ap.add_argument("--out", default="docs/hasil-eksperimen")
    a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    rows = []
    for stats in sorted(glob.glob(os.path.join(a.dir, "skenario-*_stats.csv"))):
        prefix = stats[: -len("_stats.csv")]
        m = re.search(r"skenario-([a-e])_u(\d+)_r(\d+)", os.path.basename(prefix))
        if not m:
            continue
        df = pd.read_csv(stats); job = df[df["Name"] == "job_selesai"]
        if job.empty:
            continue
        j = job.iloc[0]
        jobs = pd.read_csv(prefix + ".jobs.csv") if os.path.isfile(prefix + ".jobs.csv") else pd.DataFrame()
        done = jobs[jobs["status"] == "done"] if not jobs.empty else jobs
        th, (rs, oom) = throttle(prefix), restarts(prefix)
        n_ok = int(j["Request Count"] - j["Failure Count"])
        rows.append(dict(skenario=m[1].upper(), pengguna=int(m[2]), ulangan=int(m[3]), job_selesai=n_ok, job_gagal=int(j["Failure Count"]),
                         p50_s=j["50%"] / 1000, p95_s=j["95%"] / 1000, p99_s=j["99%"] / 1000,
                         job_per_menit=j["Requests/s"] * 60,
                         rtf_median=float(done["rtf"].median()) if not done.empty and done["rtf"].notna().any() else float("nan"),
                         replika_berbeda=int(done["worker"].nunique()) if not done.empty else 0,
                         throttle_ratio=th["throttle_ratio"], nr_throttled=th["nr_throttled"], throttled_detik=th["throttled_usec"] / 1e6,
                         restart=rs, oom_killed=oom, scale_up_detik=scale_up_seconds(prefix),
                         sampel_kecil=n_ok < 20))
    if not rows:
        raise SystemExit(f"tidak ada data skenario-*_stats.csv di {a.dir}/ (jalankan scripts/run_skenario.sh dulu)")
    run = pd.DataFrame(rows).sort_values(["skenario", "pengguna", "ulangan"])
    run.to_csv(os.path.join(a.out, "ringkasan_run.csv"), index=False)
    num = ["job_selesai", "job_gagal", "p50_s", "p95_s", "p99_s", "job_per_menit", "rtf_median", "throttle_ratio", "nr_throttled", "restart", "oom_killed", "scale_up_detik"]
    agg = run.groupby(["skenario", "pengguna"])[num].median().round(3)
    agg.insert(0, "n_ulangan", run.groupby(["skenario", "pengguna"]).size())
    agg.to_csv(os.path.join(a.out, "ringkasan_skenario.csv"))

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    for col, title, fn in (("p50_s", "Latency job p50 (detik)", "latency_p50"), ("throttle_ratio", "Rasio periode CFS yang di-throttle", "throttling"),
                           ("rtf_median", "RTF median (proses / durasi audio)", "rtf")):
        pv = run.groupby(["pengguna", "skenario"])[col].median().unstack("skenario")
        if pv.dropna(how="all").empty:
            continue
        pv = pv.rename(columns={"E": "E (adil)"})
        ax = pv.plot(kind="bar", figsize=(8, 4)); ax.set_ylabel(title); ax.set_xlabel("pengguna konkuren"); ax.set_title(title); plt.xticks(rotation=0)
        for c in ax.containers: ax.bar_label(c, labels=[f"{v:.3g}" if v == v else "" for v in c.datavalues], fontsize=7, padding=1)
        ax.legend(title="skenario", loc="upper left", bbox_to_anchor=(1.01, 1))
        plt.tight_layout(); plt.savefig(os.path.join(a.out, fn + ".png"), dpi=150, bbox_inches="tight"); plt.close()

    with open(os.path.join(a.out, "ringkasan.md"), "w") as f:
        f.write("# Ringkasan eksperimen (dibuat otomatis oleh scripts/analyze_results.py)\n\nMedian antar-ulangan. n_ulangan kecil = jangan digeneralisasi.\n\n")
        f.write(agg.reset_index().to_markdown(index=False)); f.write("\n\n## Per run\n\n"); f.write(run.round(3).to_markdown(index=False))
        small = run[run.sampel_kecil]
        if not small.empty:
            f.write("\n\nCatatan: run dengan < 20 job selesai (p95/p99 tidak bermakna): " + ", ".join(f"{r.skenario}/{r.pengguna}u/r{r.ulangan}" for r in small.itertuples()) + "\n")
    print(agg.to_string()); print("\ntersimpan di", a.out)


if __name__ == "__main__":
    main()
