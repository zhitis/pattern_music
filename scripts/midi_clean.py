#!/usr/bin/env python3
"""MIDI 批量清洗 + 轻量特征抽取（StoryBeat 音乐研究用）

功能:
  1. 用 mido 解析校验每个 MIDI（坏文件直接标记 bad_parse）
  2. 硬过滤规则: 空文件 / 时长异常 / BPM 异常 / 音符过少 / 音高越界
  3. 全文件 sha256 去重（LMD 等网络曲库常见近似/完全重复）
  4. 轻量特征: 时长、BPM、音轨数、音符数、音域、调性估计(K-S)、音符密度
  5. 干净文件复制到输出目录，全部结果写入 manifest CSV

用法示例:
  python midi_clean.py --input data/lmd-cleaned --output clean --manifest manifest.csv
  python midi_clean.py --input data/lmd-cleaned data/midicaps --no-copy --workers 8

规则阈值可用 --min-seconds/--max-seconds/--min-notes/--bpm-min/--bpm-max 调整。
"""

import argparse
import csv
import hashlib
import shutil
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import mido
from tqdm import tqdm

# Windows GBK 控制台保护：强制 UTF-8 输出，避免进度条/中文打印崩溃
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Krumhansl-Schmuckler 调性模板（大调/小调各 12 个旋转）
KS_MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
KS_MINOR = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
PITCH_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

MIDI_GLOBS = ("**/*.mid", "**/*.midi", "**/*.MID", "**/*.MIDI")


def sha256_of_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def estimate_key(pitch_counter: Counter) -> str:
    """Krumhansl-Schmuckler 调性估计：返回如 'G minor'。
    pitch_counter 键为绝对音高 0-127，这里先折叠到音级 0-11。"""
    folded = Counter()
    for pitch, count in pitch_counter.items():
        folded[pitch % 12] += count
    total = sum(folded.values()) or 1
    vec = [folded.get(pc, 0) / total for pc in range(12)]
    best = (None, 0, "")
    for tonic in range(12):
        for mode, profile in (("major", KS_MAJOR), ("minor", KS_MINOR)):
            rotated = profile[-tonic:] + profile[:-tonic]
            corr = sum(a * b for a, b in zip(vec, rotated))
            if best[0] is None or corr > best[0]:
                best = (corr, tonic, mode)
    return f"{PITCH_NAMES[best[1]]} {best[2]}"


def analyze(path: Path) -> dict:
    """解析一个 MIDI，返回特征字典；不可解析时抛异常。
    优先使用 Rust 高速解析库 symusic（比 mido 快 50-100 倍），失败回退 mido。"""
    try:
        from symusic import Score
        score = Score(str(path))
        tpq = score.ticks_per_quarter or 480
        if score.tempos:
            mspq = score.tempos[0].mspq or 500_000
            bpm = round(60_000_000 / mspq, 1)
            seconds = score.end() / tpq * (mspq / 1_000_000)
        else:
            bpm = None
            seconds = score.end() / tpq * 0.5  # 无速度事件按 120 BPM 折算
        notes = 0
        pitches = Counter()
        nonempty_tracks = 0
        tracks = len(score.tracks)
        for tr in score.tracks:
            if getattr(tr, "is_drum", False):
                continue  # 鼓轨（通道9）排除，避免底鼓/踩镲污染调性估计
            if tr.notes:
                nonempty_tracks += 1
                for n in tr.notes:
                    notes += 1
                    pitches[n.pitch] += 1
    except Exception:  # noqa: BLE001  坏文件回退 mido 严格解析
        mid = mido.MidiFile(str(path), clip=True)
        seconds = float(mid.length) if mid.length else 0.0
        tempos = []
        notes = 0
        pitches = Counter()
        nonempty_tracks = 0
        tracks = len(mid.tracks)
        for track in mid.tracks:
            track_has_notes = False
            for msg in track:
                if msg.type == "set_tempo" and not tempos:
                    tempos.append(mido.tempo2bpm(msg.tempo))
                if (msg.type == "note_on" and msg.velocity > 0
                        and getattr(msg, "channel", -1) != 9):
                    notes += 1
                    pitches[msg.note] += 1
                    track_has_notes = True
            if track_has_notes:
                nonempty_tracks += 1
        bpm = round(tempos[0], 1) if tempos else None
    pitch_min = min(pitches) if pitches else None
    pitch_max = max(pitches) if pitches else None
    return {
        "seconds": round(seconds, 2),
        "bpm": bpm,
        "tracks": tracks,
        "nonempty_tracks": nonempty_tracks,
        "notes": notes,
        "pitch_min": pitch_min,
        "pitch_max": pitch_max,
        "key_guess": estimate_key(pitches) if pitches else "",
        "note_density": round(notes / seconds, 2) if seconds else None,
        "sha256": sha256_of_file(path),
    }


def verdict(feat: dict, args) -> tuple[str, str]:
    """返回 (status, reason)。status: ok / <拒绝原因>"""
    if feat["notes"] == 0:
        return "empty", "无音符事件"
    if feat["seconds"] < args.min_seconds:
        return "too_short", f"时长 {feat['seconds']:.1f}s < {args.min_seconds}s"
    if feat["seconds"] > args.max_seconds:
        return "too_long", f"时长 {feat['seconds']:.1f}s > {args.max_seconds}s"
    if feat["notes"] < args.min_notes:
        return "few_notes", f"音符数 {feat['notes']} < {args.min_notes}"
    if feat["bpm"] is not None and not (args.bpm_min <= feat["bpm"] <= args.bpm_max):
        return "bpm_out_of_range", f"BPM {feat['bpm']} 不在 [{args.bpm_min}, {args.bpm_max}]"
    if feat["pitch_min"] is not None and (feat["pitch_min"] < 0 or feat["pitch_max"] > 127):
        return "pitch_out_of_range", f"音高 {feat['pitch_min']}-{feat['pitch_max']} 越界"
    return "ok", ""


def collect_inputs(inputs: list[Path]) -> list[Path]:
    found, seen = [], set()
    for base in inputs:
        for glob in MIDI_GLOBS:
            for p in base.glob(glob):
                if p.is_file() and p not in seen:
                    seen.add(p)
                    found.append(p)
    return sorted(found)


def main() -> int:
    ap = argparse.ArgumentParser(description="MIDI 批量清洗 + 轻量特征抽取")
    ap.add_argument("--input", nargs="+", type=Path, required=True,
                    help="输入目录（可多个，递归扫描 *.mid/*.midi）")
    ap.add_argument("--output", type=Path, default=Path("clean"),
                    help="干净文件输出目录（默认 ./clean）")
    ap.add_argument("--manifest", type=Path, default=Path("manifest.csv"),
                    help="结果清单 CSV 路径")
    ap.add_argument("--no-copy", action="store_true", help="只出报告，不复制文件")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--min-seconds", type=float, default=3.0)
    ap.add_argument("--max-seconds", type=float, default=1800.0)
    ap.add_argument("--min-notes", type=int, default=10)
    ap.add_argument("--bpm-min", type=float, default=30.0)
    ap.add_argument("--bpm-max", type=float, default=300.0)
    args = ap.parse_args()

    files = collect_inputs(args.input)
    if not files:
        print("未找到任何 MIDI 文件，请检查 --input 路径")
        return 1
    print(f"共找到 {len(files)} 个 MIDI 文件，开始解析（{args.workers} 线程）...")

    args.output.mkdir(parents=True, exist_ok=True)
    seen_hashes: dict[str, Path] = {}
    rows: list[dict] = []

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(analyze, p): p for p in files}
        for fut in tqdm(as_completed(futures), total=len(files), desc="解析"):
            path = futures[fut]
            row = {"path": str(path), "status": "", "reason": "", "duration_s": "",
                   "bpm": "", "tracks": "", "notes": "", "pitch_min": "",
                   "pitch_max": "", "key_guess": "", "note_density": "", "sha256": ""}
            try:
                feat = fut.result()
                status, reason = verdict(feat, args)
                if status == "ok" and feat["sha256"] in seen_hashes:
                    status, reason = "duplicate", f"与 {seen_hashes[feat['sha256']].name} 内容完全相同"
                row.update({"status": status, "reason": reason,
                            "duration_s": feat["seconds"], "bpm": feat["bpm"] or "",
                            "tracks": feat["tracks"], "notes": feat["notes"],
                            "pitch_min": feat["pitch_min"] or "",
                            "pitch_max": feat["pitch_max"] or "",
                            "key_guess": feat["key_guess"],
                            "note_density": feat["note_density"] or "",
                            "sha256": feat["sha256"]})
                if status == "ok":
                    seen_hashes[feat["sha256"]] = path
                    if not args.no_copy:
                        dest = args.output / f"{feat['sha256'][:8]}__{path.name}"
                        if not dest.exists():
                            shutil.copy2(path, dest)
            except Exception as e:  # noqa: BLE001
                row.update({"status": "bad_parse", "reason": f"{type(e).__name__}: {e}"[:200]})
            rows.append(row)

    fieldnames = ["path", "status", "reason", "duration_s", "bpm", "tracks",
                  "notes", "pitch_min", "pitch_max", "key_guess",
                  "note_density", "sha256"]
    with open(args.manifest, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    from collections import Counter as C
    stats = C(r["status"] for r in rows)
    print(f"\n完成。清单已写入 {args.manifest}")
    for s, n in stats.most_common():
        print(f"  {s:20s} {n:>7d}")
    if not args.no_copy:
        print(f"干净文件已复制到 {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
