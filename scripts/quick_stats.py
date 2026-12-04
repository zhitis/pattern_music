#!/usr/bin/env python3
"""读取 manifest CSV，输出特征分布快照（调性 / BPM / 时长）。"""
import argparse
import collections
import csv
import statistics
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    ap = argparse.ArgumentParser(description="manifest 特征分布快照")
    ap.add_argument("manifest", help="midi_clean.py 输出的 CSV")
    ap.add_argument("--top", type=int, default=10, help="调性 TopN（默认 10）")
    args = ap.parse_args()

    with open(args.manifest, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    ok = [r for r in rows if r["status"] == "ok"]
    print(f"总数 {len(rows)}，ok {len(ok)}（{len(ok) / len(rows) * 100:.1f}%）")

    keys = collections.Counter(r["key_guess"] for r in ok).most_common(args.top)
    print(f"\n调性 Top{args.top}:")
    for k, n in keys:
        print(f"  {k:10s} {n:>6d}  {'#' * (n // (keys[0][1] // 40 + 1))}")

    bpm = [float(r["bpm"]) for r in ok if r["bpm"]]
    if bpm:
        buckets = collections.Counter()
        for b in bpm:
            lo = int(b // 20) * 20
            buckets[f"{lo:>3}-{lo + 19}"] += 1
        print(f"\nBPM 分布（每 20 一档，共 {len(bpm)} 首有速度信息）:")
        for label, n in sorted(buckets.items(), key=lambda x: int(x[0].split("-")[0])):
            print(f"  {label}: {n:>6d}  {'#' * (n // (max(buckets.values()) // 40 + 1))}")
        print(f"\nBPM 中位数: {statistics.median(bpm):.1f}")

    durs = [float(r["duration_s"]) for r in ok if r["duration_s"]]
    if durs:
        print(f"时长中位数: {statistics.median(durs):.1f} s，"
              f"P90: {sorted(durs)[int(len(durs) * 0.9)]:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
