#!/usr/bin/env python3
"""训练数据准备：midicaps_joined.csv -> LLaMA-Factory alpaca 格式 JSONL。

把每首曲子的自然语言描述（caption）当输入，结构化音乐特征当输出，
生成"自然语言 -> 音乐语言"的指令微调数据。

用法:
  python build_training_data.py --joined python/midicaps_joined.csv \
      --out-dir python/training_data --n-train 24000 --n-dev 1000 --seed 42
"""
import argparse
import ast
import csv
import json
import random
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

INSTRUCTION = (
    "你是音乐特征提取助手。把用户的音乐描述转换为结构化的音乐语言JSON。"
    "只输出一个JSON对象，可用字段：genre(风格标签数组)、mood(情绪标签数组)、"
    "key(调性，如 'F# minor')、tempo(整数BPM)、time_signature(拍号)、"
    "duration_word(时长词)、tempo_word(速度词)、instruments(配器数组)。"
    "无法确定的字段直接省略，不要编造。"
)

# (输出字段, 源列)
FIELDS = [
    ("genre", "genre"),
    ("mood", "mood"),
    ("key", "tag_key"),
    ("tempo", "tag_tempo"),
    ("time_signature", "time_signature"),
    ("duration_word", "duration_word"),
    ("tempo_word", "tempo_word"),
    ("instruments", "instrument_summary"),
]
LIST_FIELDS = {"genre", "mood", "instrument_summary"}


def parse_list(value: str) -> list[str]:
    if not value:
        return []
    try:
        parsed = ast.literal_eval(value)
        return [str(x) for x in parsed] if isinstance(parsed, list) else [str(parsed)]
    except Exception:  # noqa: BLE001
        return [value]


def row_to_sample(row: dict) -> dict | None:
    output: dict = {}
    for dst, src in FIELDS:
        v = (row.get(src) or "").strip()
        if not v:
            continue
        if src in LIST_FIELDS:
            lst = parse_list(v)
            if lst:
                output[dst] = lst
        elif src == "tag_tempo":
            try:
                output[dst] = int(float(v))
            except ValueError:
                pass
        else:
            output[dst] = v
    if not (output.get("genre") or output.get("mood")):
        return None  # 无任何标签的样本跳过
    return {
        "instruction": INSTRUCTION,
        "input": (row.get("caption") or "").strip(),
        "output": json.dumps(output, ensure_ascii=False),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="训练数据准备")
    ap.add_argument("--joined", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--n-train", type=int, default=24000)
    ap.add_argument("--n-dev", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    candidates: list[dict] = []
    with open(args.joined, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            if row.get("status") != "ok":
                continue
            s = row_to_sample(row)
            if s:
                candidates.append(s)
    print(f"候选样本: {len(candidates)}")

    rng = random.Random(args.seed)
    rng.shuffle(candidates)
    total = min(args.n_train + args.n_dev, len(candidates))
    picked = candidates[:total]
    dev, train = picked[: args.n_dev], picked[args.n_dev: total]
    for name, data in (("train.jsonl", train), ("dev.jsonl", dev)):
        path = args.out_dir / name
        with open(path, "w", encoding="utf-8") as f:
            for s in data:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
        print(f"{name}: {len(data)} 条 -> {path}")

    info = {
        "music_nl2features": {
            "file_name": "train.jsonl",
            "formatting": "alpaca",
            "columns": {"prompt": "instruction", "query": "input", "response": "output"},
        }
    }
    (args.out_dir / "dataset_info.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"dataset_info.json 已生成（合并进 LLaMA-Factory 的 data/dataset_info.json）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
