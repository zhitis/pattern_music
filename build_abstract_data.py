import argparse
import csv
import hashlib
import json
import os
import random
import re
import sys
import time
from pathlib import Path
import requests

try:
    from tqdm import tqdm
    HAS_TQDM = True
except ImportError:
    HAS_TQDM = False


# ==========================================
# API 配置：通过环境变量设置（勿硬编码密钥）
#   PowerShell: $env:OPENAI_API_KEY = "sk-xxx"; $env:OPENAI_BASE_URL = "https://api.deepseek.com"; $env:SYNTH_MODEL = "deepseek-flash"
# ==========================================
DEFAULT_API_KEY = os.getenv("OPENAI_API_KEY", "")
DEFAULT_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.deepseek.com")  # 可改成你的中转站或本地 OpenAI 兼容服务地址
DEFAULT_MODEL = os.getenv("SYNTH_MODEL", "deepseek-flash")                   # 可改成你实际要调用的模型名称


SYSTEM_PROMPT = """你是一位精通音乐美学计算、符号音乐分析与叙事隐喻转译的音乐助手。
你的任务是基于给定的【客观音乐事实】，构造高质量的训练样本。
要求：
1. 严格忠于给定的客观音乐事实（调性、速度、和弦色彩、乐器、音符密度、流派与情绪标签），不要凭空编造与事实明显冲突的画面或字段。
2. 抽象描述要自然、具体、有画面感/生活感/听感反馈感，避免空洞套话。
3. 严格按照指定的 JSON 格式输出，不要输出多余 Markdown 解释。"""


def parse_list_field(raw: str) -> list[str]:
    if not raw:
        return []
    s = raw.strip()
    if s.startswith("["):
        try:
            val = json.loads(s)
            if isinstance(val, list):
                return [str(x).strip() for x in val if str(x).strip()]
        except Exception:
            pass
    parts = re.split(r"[;,|]", s.strip("[]"))
    return [p.strip().strip("'\"") for p in parts if p.strip().strip("'\"")]


def safe_int(val: str | None) -> int | None:
    if val is None or str(val).strip() == "":
        return None
    try:
        return int(round(float(str(val).strip())))
    except Exception:
        return None


def safe_float(val: str | None) -> float | None:
    if val is None or str(val).strip() == "":
        return None
    try:
        return round(float(str(val).strip()), 3)
    except Exception:
        return None


def row_to_music_fact(row: dict) -> dict:
    genres = parse_list_field(row.get("genre", ""))
    moods = parse_list_field(row.get("mood", ""))
    instruments = parse_list_field(row.get("instrument_summary", ""))
    chords = parse_list_field(row.get("chord_summary", ""))

    key = (row.get("our_key_guess") or row.get("tag_key") or "").strip()
    tempo = safe_int(row.get("our_bpm") or row.get("tag_tempo"))
    time_sig = (row.get("time_signature") or "").strip()
    duration_word = (row.get("duration_word") or "").strip()
    tempo_word = (row.get("tempo_word") or "").strip()
    note_density = safe_float(row.get("our_note_density"))
    notes_count = safe_int(row.get("our_notes"))
    caption = (row.get("caption") or "").strip()

    raw_id = (row.get("sha256") or "").strip()
    if not raw_id:
        raw_id = hashlib.md5(f"{caption}_{key}_{tempo}".encode("utf-8")).hexdigest()

    music_json: dict = {}
    if genres:
        music_json["genre"] = genres[:5]
    if moods:
        music_json["mood"] = moods[:6]
    if key:
        music_json["key"] = key
    if tempo is not None and tempo > 0:
        music_json["tempo"] = tempo
    if time_sig:
        music_json["time_signature"] = time_sig
    if duration_word:
        music_json["duration_word"] = duration_word
    if tempo_word:
        music_json["tempo_word"] = tempo_word
    if instruments:
        music_json["instruments"] = instruments[:8]

    return {
        "id": raw_id,
        "caption": caption,
        "chord_summary": chords[:8],
        "our_note_density": note_density,
        "our_notes": notes_count,
        "music_json": music_json,
    }


def load_seed_rows(csv_path: Path, sample_size: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    candidates: list[dict] = []

    with csv_path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if (row.get("status") or "").strip().lower() != "ok":
                continue
            caption = (row.get("caption") or "").strip()
            inst = (row.get("instrument_summary") or "").strip()
            mood = (row.get("mood") or "").strip()
            if not caption or not inst or not mood:
                continue
            candidates.append(row_to_music_fact(row))

    if not candidates:
        raise ValueError("未筛出有效种子行，请检查 midicaps_joined.csv 的 status 与列内容。")

    if sample_size >= len(candidates):
        rng.shuffle(candidates)
        return candidates
    return rng.sample(candidates, sample_size)


def call_llm(api_key: str, base_url: str, model: str, user_prompt: str, retries: int = 3) -> dict | None:
    url = base_url.rstrip("/") + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "temperature": 0.7,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }

    for attempt in range(retries):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=60)
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.IGNORECASE)
            return json.loads(cleaned)
        except Exception:
            if attempt == retries - 1:
                return None
            time.sleep(1.5 * (attempt + 1))
    return None


def build_user_prompt(fact: dict) -> str:
    fact_obj = {
        "caption": fact["caption"],
        "chord_summary": fact["chord_summary"],
        "our_note_density": fact["our_note_density"],
        "our_notes": fact["our_notes"],
        "music_attributes": fact["music_json"],
    }
    return f"""请根据以下【客观音乐事实】，生成用于小语言模型训练的双向映射素材：
{json.dumps(fact_obj, ensure_ascii=False, indent=2)}

请严格输出如下结构的 JSON 对象：
{{
  "abstract_prompts": [
    "1条偏画面/意象或自然感官的抽象描述（如：春天的时候风吹过草地，阳光照下来）",
    "1条偏场景/行为/情绪或听感调节反馈的描述（如：午后独自散步、思绪慢慢飘远 / 或：现在听起来有点单薄，想让空间感更开阔一点）"
  ],
  "dimension_breakdown": "用2~3句话拆解画面/体感维度（如光感/明暗、运动/呼吸感、情绪张力、空间开阔度）如何对应到音乐表现维度（调式/和弦、速度/密度、高低频与音区、乐器分工）",
  "reverse_description": "一段自然语言描述，说明这段音乐所表达的氛围、场景、行为、情绪与音乐类型，并点明关键音乐依据"
}}"""


def basic_consistency_check(fact: dict, generated: dict) -> tuple[bool, str]:
    prompts = generated.get("abstract_prompts")
    breakdown = (generated.get("dimension_breakdown") or "").strip()
    reverse_desc = (generated.get("reverse_description") or "").strip()

    if not isinstance(prompts, list) or len(prompts) == 0:
        return False, "缺少 abstract_prompts"
    if not breakdown or not reverse_desc:
        return False, "缺少 dimension_breakdown 或 reverse_description"

    combined_text = " ".join(str(p) for p in prompts) + " " + reverse_desc
    tempo = fact["music_json"].get("tempo")
    moods = [m.lower() for m in fact["music_json"].get("mood", [])]

    if tempo and tempo >= 150 and re.search(r"催眠|入睡|静止|毫无波澜", combined_text):
        return False, f"tempo={tempo} 与舒缓/静止描述冲突"

    if ("dark" in moods or "ominous" in moods) and not ({"relaxing", "happy"} & set(moods)):
        if re.search(r"阳光明媚|欢快跳跃|春光明媚", combined_text):
            return False, "dark/ominous 情绪与阳光欢快描述冲突"

    return True, "ok"


def load_checkpoint(ckpt_path: Path) -> set[str]:
    if not ckpt_path.exists():
        return set()
    try:
        data = json.loads(ckpt_path.read_text(encoding="utf-8"))
        return set(data.get("processed_ids", []))
    except Exception:
        return set()


def save_checkpoint(ckpt_path: Path, processed_ids: set[str]):
    tmp_path = ckpt_path.with_suffix(".tmp")
    tmp_path.write_text(
        json.dumps({"processed_count": len(processed_ids), "processed_ids": list(processed_ids)}, ensure_ascii=False),
        encoding="utf-8",
    )
    tmp_path.replace(ckpt_path)


def print_fallback_progress(current: int, total: int, kept: int, rejected: int):
    bar_len = 30
    filled = int(round(bar_len * current / max(1, total)))
    bar = "█" * filled + "░" * (bar_len - filled)
    pct = (current / max(1, total)) * 100
    sys.stdout.write(f"\r进度: [{bar}] {current}/{total} ({pct:.1f}%) | 通过:{kept} 过滤:{rejected}")
    sys.stdout.flush()


def main():
    parser = argparse.ArgumentParser(description="从 midicaps_joined.csv 合成抽象语言↔音乐语言训练样本（支持断点续传）")
    parser.add_argument("--csv", type=Path, default=Path("midicaps_joined.csv"))
    parser.add_argument("--out-dir", type=Path, default=Path("training_data/abstract_pilot"))
    parser.add_argument("--count", type=int, default=5, help="目标抽样总数")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--sleep", type=float, default=0.2, help="每次请求间隔秒数")
    parser.add_argument("--reset", action="store_true", help="清空断点与历史输出，从头开始")
    args = parser.parse_args()

    api_key = (os.getenv("OPENAI_API_KEY") or DEFAULT_API_KEY).strip()
    base_url = (os.getenv("OPENAI_BASE_URL") or DEFAULT_BASE_URL).strip()
    model = (os.getenv("SYNTH_MODEL") or DEFAULT_MODEL).strip()

    if not api_key or api_key == "sk-你的API密钥填在这里":
        raise RuntimeError("请设置环境变量 OPENAI_API_KEY（例如 $env:OPENAI_API_KEY='sk-...'）")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    forward_path = args.out_dir / f"forward_{args.count}.jsonl"
    reverse_path = args.out_dir / f"reverse_{args.count}.jsonl"
    rejected_path = args.out_dir / "rejected.jsonl"
    ckpt_path = args.out_dir / f"checkpoint_{args.count}.json"

    if args.reset:
        for p in (forward_path, reverse_path, rejected_path, ckpt_path):
            if p.exists():
                p.unlink()
        print("已清理历史输出与断点记录，将重新开始...")

    all_seeds = load_seed_rows(args.csv, args.count, args.seed)
    processed_ids = load_checkpoint(ckpt_path)

    pending_seeds = [s for s in all_seeds if s["id"] not in processed_ids]
    already_done = len(all_seeds) - len(pending_seeds)

    if already_done > 0:
        print(f"检测到断点：已完成 {already_done}/{len(all_seeds)} 条，本次将从第 {already_done + 1} 条继续...")

    if not pending_seeds:
        print("所有目标样本均已处理完成！如需重新生成请加 --reset 参数。")
        return

    forward_instruction = (
        "你是音乐美学与编曲映射助手。请先对用户的抽象描述或听感反馈进行多维度拆解"
        "（光感/温度、运动/呼吸、情绪/张力、空间/频段与乐器分工），再输出对应的结构化音乐语言 JSON。"
    )
    reverse_instruction = (
        "你是音乐理解与语义转译助手。请根据给定的音乐客观特征与专业描述，分析其音乐线索，"
        "并推测它所表达的氛围、场景、行为、情绪与音乐类型。"
    )

    kept = 0
    rejected = 0

    with (
        forward_path.open("a", encoding="utf-8") as f_fwd,
        reverse_path.open("a", encoding="utf-8") as f_rev,
        rejected_path.open("a", encoding="utf-8") as f_rej,
    ):
        iterator = tqdm(pending_seeds, initial=already_done, total=len(all_seeds), desc="合成样本") if HAS_TQDM else pending_seeds

        try:
            for step_idx, fact in enumerate(iterator, start=1):
                gen = call_llm(api_key, base_url, model, build_user_prompt(fact))
                if not gen:
                    rejected += 1
                    f_rej.write(json.dumps({"reason": "llm_failed", "fact": fact}, ensure_ascii=False) + "\n")
                    f_rej.flush()
                else:
                    ok, reason = basic_consistency_check(fact, gen)
                    if not ok:
                        rejected += 1
                        f_rej.write(
                            json.dumps({"reason": reason, "fact": fact, "generated": gen}, ensure_ascii=False) + "\n"
                        )
                        f_rej.flush()
                    else:
                        breakdown = str(gen["dimension_breakdown"]).strip()
                        music_json_str = json.dumps(fact["music_json"], ensure_ascii=False)

                        for abs_text in gen["abstract_prompts"]:
                            abs_text = str(abs_text).strip()
                            if not abs_text:
                                continue
                            fwd_item = {
                                "instruction": forward_instruction,
                                "input": abs_text,
                                "output": f"【多维度拆解】\n{breakdown}\n\n【音乐语言 JSON】\n{music_json_str}",
                            }
                            f_fwd.write(json.dumps(fwd_item, ensure_ascii=False) + "\n")

                        rev_input_obj = {
                            "caption": fact["caption"],
                            "chord_summary": fact["chord_summary"],
                            "our_note_density": fact["our_note_density"],
                            "our_notes": fact["our_notes"],
                            "music_attributes": fact["music_json"],
                        }
                        rev_item = {
                            "instruction": reverse_instruction,
                            "input": json.dumps(rev_input_obj, ensure_ascii=False),
                            "output": f"【音乐与维度分析】\n{breakdown}\n\n【氛围/场景/行为/情绪/曲风推测】\n{str(gen['reverse_description']).strip()}",
                        }
                        f_rev.write(json.dumps(rev_item, ensure_ascii=False) + "\n")

                        f_fwd.flush()
                        f_rev.flush()
                        kept += 1

                processed_ids.add(fact["id"])
                save_checkpoint(ckpt_path, processed_ids)

                if HAS_TQDM:
                    iterator.set_postfix({"通过": kept, "过滤": rejected})
                else:
                    print_fallback_progress(already_done + step_idx, len(all_seeds), kept, rejected)

                if args.sleep > 0:
                    time.sleep(args.sleep)

        except KeyboardInterrupt:
            print("\n\n[提示] 检测到手动中断！当前进度已自动保存，下次直接运行相同命令即可继续。")
            return

    if not HAS_TQDM:
        print()
    print(f"本轮完成！新增通过 {kept} 条，新增过滤 {rejected} 条。累计完成：{len(processed_ids)}/{len(all_seeds)}")


if __name__ == "__main__":
    main()