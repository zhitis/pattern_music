#!/usr/bin/env python3
"""描述词 → 特征词典生成器（PRD FR-001/002/BR-04 的确定性底座）

从 midicaps_joined.csv 中，按描述词匹配 caption/mood/genre，
统计每个词对应的符号特征分布，输出"特征处方"表。

用法:
  python build_descriptor_dict.py --joined python/midicaps_joined.csv \
      --out-csv python/descriptor_dict.csv --out-md python/descriptor_dict.md

原理（全部确定性计算，无任何模型自述）:
  - 匹配: 词出现在 caption 小写文本中，或命中 mood/genre 标签
  - 特征: 来自我们计算的 our_bpm / our_key_guess / our_note_density /
          以及 MidiCaps 自带 instrument_summary / duration_word
  - 处方: 中位数 + 四分位区间（BPM/密度）、调性 Top3、大小调占比、
          常用配器 Top5、常用时长词、协同高频 mood/genre
"""
import argparse
import ast
import csv
import statistics
import sys
from collections import Counter
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 目标描述词（中英对照，英文为匹配词）。共享知识库，可自行增补。
from descriptor_kb import DESCRIPTORS


def parse_list(value: str) -> list[str]:
    if not value:
        return []
    try:
        parsed = ast.literal_eval(value)
        return [str(x) for x in parsed] if isinstance(parsed, list) else [str(parsed)]
    except Exception:  # noqa: BLE001
        return [value]


def median_iqr(values: list[float]) -> tuple[float | None, float | None, float | None]:
    if not values:
        return None, None, None
    s = sorted(values)
    q25 = s[int(len(s) * 0.25)]
    q75 = s[int(len(s) * 0.75)]
    return statistics.median(s), q25, q75


def main() -> int:
    ap = argparse.ArgumentParser(description="描述词 -> 特征词典")
    ap.add_argument("--joined", type=Path, required=True)
    ap.add_argument("--out-csv", type=Path, required=True)
    ap.add_argument("--out-md", type=Path, required=True)
    args = ap.parse_args()

    stats = {cn: {"bpm": [], "density": [], "keys": Counter(),
                  "instruments": Counter(), "duration_words": Counter(),
                  "moods": Counter(), "genres": Counter(), "n": 0}
             for cn in DESCRIPTORS}

    with open(args.joined, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            caption = (row.get("caption") or "").lower()
            mood_list = [m.lower() for m in parse_list(row.get("mood") or "")]
            genre_list = [g.lower() for g in parse_list(row.get("genre") or "")]
            for cn, words in DESCRIPTORS.items():
                if any(w in caption for w in words) or any(w in mood_list for w in words):
                    st = stats[cn]
                    st["n"] += 1
                    if row.get("our_bpm"):
                        st["bpm"].append(float(row["our_bpm"]))
                    if row.get("our_note_density"):
                        st["density"].append(float(row["our_note_density"]))
                    if row.get("our_key_guess"):
                        st["keys"][row["our_key_guess"]] += 1
                    for inst in parse_list(row.get("instrument_summary") or ""):
                        st["instruments"][inst] += 1
                    if row.get("duration_word"):
                        st["duration_words"][row["duration_word"]] += 1
                    for m in mood_list:
                        st["moods"][m] += 1
                    for g in genre_list:
                        st["genres"][g] += 1

    rows = []
    for cn, st in stats.items():
        bpm_med, bpm_q25, bpm_q75 = median_iqr(st["bpm"])
        den_med, den_q25, den_q75 = median_iqr(st["density"])
        major_ratio = (sum(v for k, v in st["keys"].items() if "major" in k)
                       / (sum(st["keys"].values()) or 1))
        rows.append({
            "词": cn, "样本数": st["n"],
            "BPM中位数": round(bpm_med, 1) if bpm_med else "",
            "BPM区间": f"{round(bpm_q25)}-{round(bpm_q75)}" if bpm_q25 else "",
            "节奏密度(音符/秒)": round(den_med, 2) if den_med else "",
            "大小调占比": f"{major_ratio:.0%}",
            "调性Top3": ", ".join(f"{k}({v})" for k, v in st["keys"].most_common(3)),
            "常用配器Top5": ", ".join(k for k, _ in st["instruments"].most_common(5)),
            "常用时长词": ", ".join(k for k, _ in st["duration_words"].most_common(3)),
            "协同情绪Top3": ", ".join(k for k, _ in st["moods"].most_common(3)),
            "协同风格Top3": ", ".join(k for k, _ in st["genres"].most_common(3)),
        })

    fieldnames = list(rows[0].keys()) if rows else []
    with open(args.out_csv, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    with open(args.out_md, "w", encoding="utf-8") as f:
        f.write("# 描述词 → 特征词典（确定性统计，PRD FR-001/002/BR-04 底座）\n\n")
        f.write(f"数据源: {args.joined.name}（MidiCaps 168k 曲）\n\n")
        for r in rows:
            f.write(f"## {r['词']}（n={r['样本数']}）\n\n")
            f.write(f"- **BPM**：中位数 {r['BPM中位数']}，主区间 {r['BPM区间']}\n")
            f.write(f"- **节奏密度**：{r['节奏密度(音符/秒)']} 音符/秒\n")
            f.write(f"- **调性**：{r['调性Top3']}；大调占比 {r['大小调占比']}\n")
            f.write(f"- **常用配器**：{r['常用配器Top5']}\n")
            f.write(f"- **常用时长**：{r['常用时长词']}\n")
            f.write(f"- **协同情绪**：{r['协同情绪Top3']}\n")
            f.write(f"- **协同风格**：{r['协同风格Top3']}\n\n")
    print(f"完成: {args.out_csv} / {args.out_md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
