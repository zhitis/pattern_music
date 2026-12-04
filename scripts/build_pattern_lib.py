#!/usr/bin/env python3
"""音符级 Pattern 库提取器（PRD FR-003/FR-005 的编曲知识库底座，BR-04 确定性合规）

对 MidiCaps 168k MIDI 按（风格 × 速度带）分桶，提取每桶的四大件：
  1. 和弦进行：拍级音高集合 -> 和弦名（三和弦/七和弦），统计二元进行 Top-N
  2. 鼓组节奏型：鼓轨音符量化到 16 步网格（K=底鼓 S=军鼓 H=踩镲），统计 Top-N
  3. 旋律轮廓：主奏轨（音符最多非鼓轨）的上下行比例、跳进率、音域、分段轮廓
  4. 动机与模进：主奏轨相邻音程 4-gram 的重复次数（动机），纯音程序列的
     移位重复（模进/序列），输出 Top-N 音程句式 + 每曲动机密度

用法（midi 环境，多进程）:
  python build_pattern_lib.py --joined python/midicaps_joined.csv \
      --midi-root python/data/midicaps --out-dir python/pattern_lib \
      --per-bucket 300 --workers 8
"""
import argparse
import ast
import csv
import itertools
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ---------- 和弦命名（拍级音级集合 -> 名称） ----------
PC = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5,
      "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
PC_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

CHORD_SHAPES = {  # 相对根音的音程集合 -> (后缀, 优先级)
    (0, 4, 7): ("", 0),          # 大三和弦
    (0, 3, 7): ("m", 0),         # 小三和弦
    (0, 4, 7, 10): ("7", 1),     # 属七
    (0, 3, 7, 10): ("m7", 1),
    (0, 4, 7, 11): ("maj7", 1),
    (0, 3, 7, 11): ("m(maj7)", 1),
    (0, 3, 6): ("dim", 2),
    (0, 4, 8): ("aug", 2),
    (0, 5, 7): ("sus4", 2),
    (0, 2, 7): ("sus2", 2),
    (0, 3, 6, 10): ("m7b5", 2),
}


def name_chord(pc_set: frozenset[int]) -> str | None:
    if not pc_set:
        return None
    for root in sorted(pc_set):
        rel = tuple(sorted((p - root) % 12 for p in pc_set))
        if rel in CHORD_SHAPES:
            suffix, _ = CHORD_SHAPES[rel]
            return PC_NAMES[root] + suffix
    return None


def name_chord_beat(active: dict[int, int]) -> str | None:
    """从当前发声音符命名和弦：和声在低音区，取最低 5 个音做子集匹配。"""
    sounding = sorted({p for p, c in active.items() if c > 0})
    if not sounding:
        return None
    low = sounding[:5]
    pcs = frozenset(p % 12 for p in low)
    n = name_chord(pcs)
    if n:
        return n
    for k in (4, 3, 2):
        for combo in itertools.combinations(range(len(low)), k):
            sub = frozenset(low[i] % 12 for i in combo)
            n = name_chord(sub)
            if n:
                return n
    return None


# ---------- 单文件分析（worker 函数，多进程执行） ----------

DRUM_PITCHES = {35, 36, 38, 40, 41, 42, 43, 44, 45, 46, 47, 49, 50, 51, 52,
                53, 55, 57, 59}


def is_drumlike(tr) -> bool:
    """通道 9 标鼓，或以 GM 鼓组音高为主的轨道。"""
    if getattr(tr, "is_drum", False):
        return True
    if not tr.notes:
        return False
    hits = sum(1 for n in tr.notes if n.pitch in DRUM_PITCHES)
    return hits / len(tr.notes) >= 0.5


def analyze_one(midi_path: str) -> dict:
    try:
        from symusic import Score
        score = Score(midi_path)
    except Exception:  # noqa: BLE001
        return {}
    tpq = score.ticks_per_quarter or 480
    beat = tpq
    tracks = score.tracks
    if not tracks:
        return {}

    # 1) 和弦：按拍聚合所有非鼓轨音符
    active: dict[int, int] = {}  # pitch -> off tick
    events: list[tuple[int, int, int]] = []  # (tick, pitch, on=1/off=-1)
    for tr in tracks:
        if is_drumlike(tr):
            continue
        for n in tr.notes:
            events.append((n.time, n.pitch, 1))
            events.append((n.time + n.duration, n.pitch, -1))
    events.sort()
    chord_seq: list[str] = []
    if events:
        ei = 0
        end = max(e[0] for e in events) + beat
        for t0 in range(0, end, beat):
            while ei < len(events) and events[ei][0] < t0:
                _, p, d = events[ei]
                if d == 1:
                    active[p] = active.get(p, 0) + 1
                else:
                    active[p] = max(active.get(p, 0) - 1, 0)
                ei += 1
            pcs = frozenset(p % 12 for p, c in active.items() if c > 0)
            name = name_chord_beat(active)
            if name:
                chord_seq.append(name)
    chord_bigrams = Counter()
    for a, b in zip(chord_seq, chord_seq[1:]):
        if a != b:
            chord_bigrams[f"{a}->{b}"] += 1

    # 2) 鼓组节奏型：16 步网格（从首个鼓音符所在小节起取 4 小节，避开无鼓前奏）
    drum_tracks = [t for t in tracks if is_drumlike(t)]
    patterns: Counter = Counter()
    if drum_tracks:
        step = max(tpq // 4, 1)
        bar_len = 4 * tpq
        first_time = min(n.time for tr in drum_tracks for n in tr.notes)
        start_bars = [first_time // bar_len, first_time // bar_len + 4]
        for sb in start_bars:
            for bar in range(sb, sb + 4):
                t0, t1 = bar * bar_len, (bar + 1) * bar_len
                grid = ["."] * 16
                for tr in drum_tracks:
                    for n in tr.notes:
                        if t0 <= n.time < t1:
                            i = (n.time - t0) // step
                            if 0 <= i < 16:
                                ch = "."
                                if n.pitch in (35, 36):
                                    ch = "K"
                                elif n.pitch in (38, 40):
                                    ch = "S"
                                elif n.pitch in (42, 44, 46):
                                    ch = "H"
                                elif n.pitch in (49, 55, 57, 52):
                                    ch = "C"
                                elif n.pitch in (51, 59, 53):
                                    ch = "R"
                                if ch != "." and (grid[i] == "." or ch == "K"):
                                    grid[i] = ch
                pat = "".join(grid).rstrip(".")
                if pat.count("K") >= 2 and pat.count("S") >= 1:  # 过滤太稀疏的
                    patterns[pat] += 1
            if patterns:
                break

    # 3) 旋律轮廓：主奏轨 = 非鼓轨中音符最多者
    lead = None
    for tr in tracks:
        if is_drumlike(tr):
            continue
        if lead is None or len(tr.notes) > len(lead.notes):
            lead = tr
    contour: dict = {}
    if lead and len(lead.notes) >= 16:
        ns = sorted(lead.notes, key=lambda n: n.time)
        ivs = [ns[i + 1].pitch - ns[i].pitch for i in range(len(ns) - 1)]
        up = sum(1 for x in ivs if x > 0) / len(ivs)
        down = sum(1 for x in ivs if x < 0) / len(ivs)
        same = 1 - up - down
        leaps = sum(1 for x in ivs if abs(x) >= 5) / len(ivs)
        contour = {
            "up_ratio": round(up, 3), "down_ratio": round(down, 3),
            "same_ratio": round(same, 3), "leap_ratio": round(leaps, 3),
            "range": max(n.pitch for n in ns) - min(n.pitch for n in ns),
            "mean_abs_iv": round(sum(abs(x) for x in ivs) / len(ivs), 2),
        }

    # 4) 动机与模进：主奏轨音程 n-gram（含时长比值）
    motifs: Counter = Counter()
    sequences: Counter = Counter()
    if lead and len(lead.notes) >= 12:
        ns = sorted(lead.notes, key=lambda n: n.time)
        step = max(tpq // 4, 1)
        toks = []
        for i in range(len(ns) - 1):
            a, b = ns[i], ns[i + 1]
            iv = b.pitch - a.pitch
            if iv == 0:
                continue
            d_ratio = min(max(round((b.duration or 1) / (a.duration or 1), 1), 1), 4)
            toks.append((iv, d_ratio))
        seen_m: Counter = Counter()
        seen_s: Counter = Counter()
        for i in range(len(toks) - 3):
            m = tuple(toks[i:i + 4])
            s = tuple(x[0] for x in m)
            if all(abs(x[0]) <= 12 for x in m):
                seen_m[m] += 1
                seen_s[s] += 1
        for k, v in seen_m.items():
            if v >= 2:
                motifs[k] += 1
        for k, v in seen_s.items():
            if v >= 2:
                sequences[k] += 1

    return {
        "chord_bigrams": dict(chord_bigrams),
        "drum_patterns": dict(patterns),
        "contour": contour,
        "motifs": dict(motifs),
        "sequences": dict(sequences),
    }


def parse_list(value: str) -> list[str]:
    try:
        parsed = ast.literal_eval(value)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except Exception:  # noqa: BLE001
        return []


def fmt_motif(m) -> str:
    return ", ".join(f"{iv:+d}(x{r})" if r > 1 else f"{iv:+d}"
                     for iv, r in m)


def main() -> int:
    ap = argparse.ArgumentParser(description="音符级 Pattern 库提取器")
    ap.add_argument("--joined", type=Path, required=True)
    ap.add_argument("--midi-root", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--per-bucket", type=int, default=300)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--top-genres", type=int, default=8)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    # 分桶：主风格（Top-N + other） × 速度带
    bands = [(0, 89, "慢速 60-89"), (90, 119, "中速 90-119"),
             (120, 149, "快速 120-149"), (150, 999, "极快 150+")]

    bucket_files: dict[tuple, list[tuple[str, str]]] = defaultdict(list)
    genre_counts: Counter = Counter()
    print("扫描 joined 表建桶索引...")
    with open(args.joined, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row.get("status") != "ok":
                continue
            genres = parse_list(row.get("genre") or "")
            if not genres:
                continue
            genre_counts[genres[0].lower()] += 1
    top_genres = {g for g, _ in genre_counts.most_common(args.top_genres)}

    with open(args.joined, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row.get("status") != "ok":
                continue
            genres = parse_list(row.get("genre") or "")
            if not genres:
                continue
            g = genres[0].lower()
            if g not in top_genres:
                g = "other"
            try:
                bpm = float(row.get("tag_tempo") or row.get("our_bpm") or 0)
            except ValueError:
                continue
            band = next((b for b in bands if b[0] <= bpm <= b[1]), bands[1])
            loc = (row.get("location") or "").replace("\\", "/")
            if not loc:
                continue
            bucket_files[(g, band[0])].append((loc, g))

    buckets = {}
    tasks = []
    print(f"分桶完成: {len(bucket_files)} 桶")
    for (g, lo), files in bucket_files.items():
        sample = files[: args.per_bucket]
        buckets[(g, lo)] = {"genre": g, "band": next(b[2] for b in bands if b[0] == lo),
                            "sampled": len(sample), "total": len(files)}
        for loc, _ in sample:
            tasks.append((g, lo, str(args.midi_root / loc)))

    print(f"待分析文件: {len(tasks)}，{args.workers} 进程并行...")
    done = 0
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for (g, lo, path), feat in zip(tasks, pool.map(analyze_one, [t[2] for t in tasks])):
            done += 1
            if not feat:
                continue
            b = buckets[(g, lo)]
            for k in ("chord_bigrams", "drum_patterns", "motifs", "sequences"):
                b.setdefault(k, Counter())
                b[k].update(feat.get(k, {}))
            if feat.get("contour"):
                b.setdefault("contours", []).append(feat["contour"])
            if done % 2000 == 0:
                print(f"  已分析 {done}/{len(tasks)}")
    print(f"分析完成: {done}")

    # 聚合与汇总
    report_lines = ["# 音符级 Pattern 库（确定性提取，PRD BR-04 合规）\n",
                    f"来源: {args.joined.name}，抽样 {done} 首 MIDI\n"]
    for key in sorted(buckets, key=lambda k: -buckets[k]["total"]):
        b = buckets[key]
        if not b.get("chord_bigrams"):
            continue
        top_chords = b["chord_bigrams"].most_common(8)
        top_drums = b["drum_patterns"].most_common(5)
        top_motifs = b["motifs"].most_common(5)
        top_seqs = b["sequences"].most_common(5)
        cs = b.get("contours") or []
        if cs:
            n = len(cs)
            c_avg = {k: round(sum(c[k] for c in cs) / n, 3)
                     for k in ("up_ratio", "down_ratio", "same_ratio", "leap_ratio")}
            range_avg = round(sum(c["range"] for c in cs) / n, 1)
        else:
            c_avg, range_avg = {}, 0

        report_lines.append(f"\n## {b['genre']} × {b['band']}"
                            f"（抽样 {b['sampled']} / 桶内共 {b['total']}）\n")
        report_lines.append("**典型和弦进行（拍级二元）**: "
                            + "；".join(f"{c} ×{n}" for c, n in top_chords) + "\n")
        report_lines.append("**典型鼓组节奏型（16步，K底鼓/S军鼓/H踩镲）**: "
                            + "；".join(f"`{p}` ×{n}" for p, n in top_drums) + "\n")
        if c_avg:
            report_lines.append(
                f"**旋律轮廓**: 上行 {c_avg['up_ratio']:.0%} / 下行 {c_avg['down_ratio']:.0%}"
                f" / 同音 {c_avg['same_ratio']:.0%}，跳进率 {c_avg['leap_ratio']:.0%}，"
                f"平均音域 {range_avg:.0f} 半音\n")
        if top_motifs:
            report_lines.append("**高频动机句式（音程×时值比，重复≥2次）**: "
                                + "；".join(f"{fmt_motif(m)} ×{n}" for m, n in top_motifs) + "\n")
        if top_seqs:
            report_lines.append("**模进/移位重复句式（纯音程序列）**: "
                                + "；".join(f"[{', '.join(f'{x:+d}' for x in m)}] ×{n}"
                                            for m, n in top_seqs) + "\n")
        b["summary"] = {"top_chords": top_chords, "top_drums": top_drums,
                        "contour_avg": c_avg, "range_avg": range_avg,
                        "top_motifs": [(fmt_motif(m), n) for m, n in top_motifs],
                        "top_sequences": [([f"{x:+d}" for x in m], n)
                                          for m, n in top_seqs]}

    (args.out_dir / "pattern_lib.md").write_text(
        "\n".join(report_lines), encoding="utf-8")
    json_out = {f"{k[0]}__{k[1]}": {kk: vv for kk, vv in v.items()
                                    if kk not in ("chord_bigrams", "drum_patterns",
                                                  "motifs", "sequences", "contours")}
                for k, v in buckets.items()}
    (args.out_dir / "pattern_lib.json").write_text(
        json.dumps(json_out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"完成: {args.out_dir / 'pattern_lib.md'} / pattern_lib.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
