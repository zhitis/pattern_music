#!/usr/bin/env python3
"""评估微调模型：验证集字段级指标 + 抽象句子盲测。

用法（llm 环境）:
  python eval_finetuned.py --base python/models/Qwen2.5-1.5B-Instruct \
      --adapter python/training_output/qwen2.5-1.5b-music \
      --dev python/training_data/dev.jsonl --n 200

指标（与词典 schema 对齐）:
  genre/mood/instruments: 标签集合重叠率（P/R/F1）
  key: 完全一致率（统一大小写、忽略 ' minor' 词序）
  tempo: 平均绝对误差（BPM）
"""
import argparse
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ABSTRACT_CASES = [
    "心里堵得慌，像一个人在下雨天走路",
    "很炸很燃，适合游戏开团的时候放",
    "仙气飘飘，空灵一点的感觉",
    "深夜一个人开车上高架的感觉",
    "久别重逢，心里暖暖的",
    "雨夜高架追逐，紧张悬疑，cinematic",
    "霓虹旧雨，暗黑国风 Jersey Club，140 BPM，不要牛铃",
]


def extract_json(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def list_overlap(pred, gold) -> tuple:
    p = {str(x).lower() for x in (pred or [])}
    g = {str(x).lower() for x in (gold or [])}
    if not g:
        return None
    inter = len(p & g)
    return inter / len(p) if p else 0.0, inter / len(g) if g else 0.0, \
        (2 * inter / (len(p) + len(g))) if (p or g) else 0.0


def main() -> int:
    ap = argparse.ArgumentParser(description="微调模型评估")
    ap.add_argument("--base", type=Path, required=True)
    ap.add_argument("--adapter", type=Path, required=True)
    ap.add_argument("--dev", type=Path, required=True)
    ap.add_argument("--n", type=int, default=200)
    args = ap.parse_args()

    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from peft import PeftModel

    print("加载模型与 LoRA 适配器...")
    tok = AutoTokenizer.from_pretrained(str(args.base), trust_remote_code=True)
    model = AutoModelForCausalLM.from_pretrained(
        str(args.base), torch_dtype=torch.bfloat16, device_map="auto")
    model = PeftModel.from_pretrained(model, str(args.adapter))
    model.eval()

    def generate(instruction: str, input_text: str) -> str:
        messages = [{"role": "system", "content": instruction},
                    {"role": "user", "content": input_text}]
        text = tok.apply_chat_template(messages, tokenize=False,
                                       add_generation_prompt=True)
        ids = tok(text, return_tensors="pt").to(model.device)
        out = model.generate(**ids, max_new_tokens=256, do_sample=False)
        return tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)

    # ---- 验证集指标 ----
    samples = [json.loads(l) for l in
               args.dev.read_text(encoding="utf-8").splitlines()[: args.n]]
    metrics = {"genre": [], "mood": [], "instruments": [], "key": [], "tempo": []}
    for s in samples:
        gold = json.loads(s["output"])
        pred = extract_json(generate(s["instruction"], s["input"])) or {}
        for field in ("genre", "mood", "instruments"):
            r = list_overlap(pred.get(field), gold.get(field))
            if r is not None:
                metrics[field].append(r)
        if gold.get("key") and pred.get("key"):
            metrics["key"].append(
                str(pred["key"]).lower().replace(" ", "") ==
                str(gold["key"]).lower().replace(" ", ""))
        if gold.get("tempo") and isinstance(pred.get("tempo"), (int, float)):
            metrics["tempo"].append(abs(pred["tempo"] - gold["tempo"]))
    print(f"\n=== 验证集 {len(samples)} 条 ===")
    for field in ("genre", "mood", "instruments"):
        if metrics[field]:
            p = sum(x[0] for x in metrics[field]) / len(metrics[field])
            r = sum(x[1] for x in metrics[field]) / len(metrics[field])
            f1 = sum(x[2] for x in metrics[field]) / len(metrics[field])
            print(f"{field:12s} P={p:.2f} R={r:.2f} F1={f1:.2f} (n={len(metrics[field])})")
    if metrics["key"]:
        print(f"key 一致率: {sum(metrics['key'])/len(metrics['key']):.2f}")
    if metrics["tempo"]:
        print(f"tempo 平均绝对误差: {sum(metrics['tempo'])/len(metrics['tempo']):.1f} BPM")

    # ---- 抽象句子盲测 ----
    print("\n=== 抽象句子盲测 ===")
    instruction = ("你是音乐特征提取助手。把用户的音乐描述转换为结构化的音乐语言JSON。"
                   "只输出一个JSON对象，可用字段：genre、mood、key、tempo、"
                   "time_signature、duration_word、tempo_word、instruments。"
                   "无法确定的字段直接省略，不要编造。")
    for t in ABSTRACT_CASES:
        out = generate(instruction, t)
        print(f"\n> {t}\n  {out.strip()[:400]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
