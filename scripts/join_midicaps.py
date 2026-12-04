#!/usr/bin/env python3
"""把 midi_clean.py 的 manifest 与 MidiCaps 的 train.json 关联成一张研究主表。

train.json 为 JSONL：每行一个 dict，location 形如 "lmd_full/1/<md5>.mid"
（相对 data/midicaps/ 的路径），与 manifest 中的路径一一对应。

用法:
  python join_midicaps.py --manifest python/manifest_midicaps.csv \
      --tags python/data/midicaps/train.json \
      --out python/midicaps_joined.csv

输出列（每行 = 一首曲子的完整研究记录）:
  location, status, caption, genre, mood, tag_key, our_key_guess, time_signature,
  tag_tempo, our_bpm, tag_duration_s, duration_word, tempo_word, chord_summary,
  instrument_summary, our_notes, our_note_density, sha256
"""
import argparse
import csv
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FIELD_MAP = {
    "location": "location",
    "status": "status",
    "caption": "caption",
    "genre": "genre",
    "mood": "mood",
    "key": "tag_key",
    "key_guess": "our_key_guess",
    "time_signature": "time_signature",
    "tempo": "tag_tempo",
    "bpm": "our_bpm",
    "duration": "tag_duration_s",
    "duration_word": "duration_word",
    "tempo_word": "tempo_word",
    "chord_summary": "chord_summary",
    "instrument_summary": "instrument_summary",
    "notes": "our_notes",
    "note_density": "our_note_density",
    "sha256": "sha256",
}


def main() -> int:
    ap = argparse.ArgumentParser(description="manifest × train.json 关联")
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--tags", type=Path, required=True, help="MidiCaps train.json")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    # 1) manifest -> 按 location（相对 data/midicaps/ 的正斜杠路径）建索引
    index: dict[str, dict] = {}
    with open(args.manifest, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            loc = row["path"].replace("\\", "/")
            # 例如 python/data/midicaps/lmd_full/1/xxx.mid -> lmd_full/1/xxx.mid
            if "/data/midicaps/" in loc:
                loc = loc.split("/data/midicaps/", 1)[1]
            index[loc] = row
    print(f"manifest 索引条目: {len(index)}")

    # 2) 逐行读 train.json 并 join
    out_fields = list(FIELD_MAP.values())
    joined = matched = 0
    with open(args.tags, encoding="utf-8") as fin, \
            open(args.out, "w", newline="", encoding="utf-8-sig") as fout:
        writer = csv.DictWriter(fout, fieldnames=out_fields)
        writer.writeheader()
        for line in fin:
            line = line.strip()
            if not line:
                continue
            tag = json.loads(line)
            loc = tag.get("location", "").replace("\\", "/")
            row = index.get(loc)
            out = {}
            for src_field, dst_field in FIELD_MAP.items():
                if src_field in tag:
                    out[dst_field] = tag[src_field]
                if row and src_field in row and not out.get(dst_field):
                    out[dst_field] = row[src_field]
            if row:
                out["status"] = row.get("status", "")
                matched += 1
            writer.writerow(out)
            joined += 1
    print(f"train.json 共 {joined} 条，其中与 manifest 匹配 {matched} 条")
    print(f"主表已写入 {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
