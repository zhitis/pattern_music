#!/usr/bin/env python3
"""自然语言 → 词典特征 → 音乐语言 转换器（PRD FR-001/002 内核原型）

两种匹配方式（--matcher）:
  dict       纯字典/关键词匹配（离线、零依赖、僵化但可解释）
  embedding  向量语义匹配（默认推荐：无论用户怎么措辞都能映射到词典，
             处方数值仍来自词典确定性统计 —— 模型只负责"听懂人话"）
  auto       优先 embedding，失败自动回退 dict

流程: 显式参数抽取(用户锁定, BR-01) → 语义匹配 → 加权融合
     → {BPM, 节奏密度, 调性/大小调倾向, 配器, 时长词, 情绪标签}
     → PRD pass_check（未过则给出缺项，喂给 FR-002 澄清卡）

用法:
  python nl_to_features.py --dict python/descriptor_dict.csv --demo
  python nl_to_features.py --dict python/descriptor_dict.csv --interactive
  python nl_to_features.py --dict python/descriptor_dict.csv --text "心里堵得慌，像雨天一个人走路"
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

from descriptor_kb import (DESCRIPTORS, EXPLICIT_PATTERNS, GENRE_ALIASES,
                           INSTRUMENT_ALIASES)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SCRIPT_DIR = Path(__file__).resolve().parent


def load_dict(path: Path) -> dict[str, dict]:
    rows = {}
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rows[r["词"]] = r
    return rows


# ---------------- 显式参数（确定性正则，BR-01） ----------------

def extract_explicit(text: str) -> dict:
    out: dict = {}
    m = EXPLICIT_PATTERNS["bpm"].search(text)
    if m:
        out["bpm"] = int(m.group(1))
    m = EXPLICIT_PATTERNS["key"].search(text)
    if m:
        note, accidental, mode = m.group(1).upper(), m.group(2), m.group(3).lower()
        mode = "major" if mode in ("major", "大调") else "minor"
        out["key"] = f"{note}{accidental} {mode}"
    m = EXPLICIT_PATTERNS["time_signature"].search(text)
    if m:
        out["time_signature"] = f"{m.group(1)}/{m.group(2)}"
    excludes = EXPLICIT_PATTERNS["exclude"].findall(text)
    if excludes:
        out["exclude"] = [e.strip() for e in excludes if e.strip()]
    return out


# ---------------- 字典匹配（僵化但可解释的兜底） ----------------

def match_descriptor_words(text_low: str) -> list[str]:
    return [cn for cn, words in DESCRIPTORS.items()
            if cn.lower() in text_low or any(w in text_low for w in words)]


def match_genre_alias(text_low: str) -> dict | None:
    for name in sorted(GENRE_ALIASES, key=len, reverse=True):
        if name.lower() in text_low:
            return {"name": name, **GENRE_ALIASES[name]}
    return None


# ---------------- 加权融合 ----------------

def weighted_median(values: list[float], weights: list[float]) -> float | None:
    if not values:
        return None
    order = sorted(range(len(values)), key=lambda i: values[i])
    total = sum(weights) or 1.0
    cum = 0.0
    for i in order:
        cum += weights[i]
        if cum >= total / 2:
            return values[i]
    return values[order[-1]]


def weighted_quantile(values: list[float], weights: list[float], q: float) -> float | None:
    if not values:
        return None
    order = sorted(range(len(values)), key=lambda i: values[i])
    total = sum(weights) or 1.0
    cum = 0.0
    for i in order:
        cum += weights[i]
        if cum >= total * q:
            return values[i]
    return values[order[-1]]


def parse_range(s: str) -> tuple[float, float] | None:
    if not s or "-" not in s:
        return None
    lo, hi = s.split("-", 1)
    try:
        return float(lo), float(hi)
    except ValueError:
        return None


def merge_prescription(word_rows: list[dict], weights: list[float] | None,
                       explicit: dict, genre: dict | None) -> dict:
    """融合词典统计 -> 音乐语言处方。优先级：显式 > 流派覆盖 > 词典统计。"""
    if weights is None:
        weights = [1.0] * len(word_rows)
    rx: dict = {}

    bpms = [float(r["BPM中位数"]) for r in word_rows if r.get("BPM中位数")]
    bpw = [weights[i] for i, r in enumerate(word_rows) if r.get("BPM中位数")]
    dens = [float(r["节奏密度(音符/秒)"]) for r in word_rows if r.get("节奏密度(音符/秒)")]
    dnw = [weights[i] for i, r in enumerate(word_rows) if r.get("节奏密度(音符/秒)")]

    if explicit.get("bpm"):
        rx["bpm"] = explicit["bpm"]
        rx["bpm_range"] = None
    elif genre and genre.get("bpm"):
        rx["bpm_range"] = tuple(genre["bpm"])
        rx["bpm"] = int(sum(genre["bpm"]) / 2)
    else:
        rx["bpm"] = (round(weighted_median(bpms, bpw)) if bpms else None)
        q25 = weighted_quantile(bpms, bpw, 0.25)
        q75 = weighted_quantile(bpms, bpw, 0.75)
        rx["bpm_range"] = (q25, q75) if q25 and q75 else None

    rx["rhythm_density"] = (round(weighted_median(dens, dnw), 2) if dens else None)

    keys: Counter = Counter()
    major_ratios, major_w = [], []
    instruments: Counter = Counter()
    durations: Counter = Counter()
    for i, r in enumerate(word_rows):
        w = weights[i]
        for kv in (r.get("调性Top3") or "").split(", "):
            if "(" in kv:
                key_name, n = kv.rsplit("(", 1)
                try:
                    keys[key_name.strip()] += int(n.rstrip(")")) * w
                except ValueError:
                    continue
        try:
            major_ratios.append(float((r.get("大小调占比") or "0%").rstrip("%")) / 100)
            major_w.append(w)
        except ValueError:
            pass
        for inst in (r.get("常用配器Top5") or "").split(", "):
            if inst:
                instruments[inst] += w
        for dw in (r.get("常用时长词") or "").split(", "):
            if dw:
                durations[dw] += w
    rx["top_keys"] = [k for k, _ in keys.most_common(3)]
    if major_ratios:
        avg_major = sum(r * w for r, w in zip(major_ratios, major_w)) / (sum(major_w) or 1)
        rx["major_ratio"] = round(avg_major, 2)
        rx["mode_bias"] = "大调" if avg_major >= 0.5 else "小调"
    else:
        rx["major_ratio"] = None
        rx["mode_bias"] = None

    excludes = explicit.get("exclude") or []
    chosen = [k for k, _ in instruments.most_common(8)]
    if excludes:
        blocked = set()
        for token in excludes:
            for eng in INSTRUMENT_ALIASES.get(token, [token.lower()]):
                blocked.update(i for i in chosen if eng in i.lower())
        chosen = [i for i in chosen if i not in blocked]
        rx["exclude"] = excludes
    rx["instruments"] = chosen
    rx["duration_word"] = durations.most_common(1)[0][0] if durations else None
    return rx


# ---------------- PRD pass_check ----------------

def theme_and_pass(text: str, matched_words: list[str], genre: dict | None,
                   explicit: dict, uncertain: bool) -> dict:
    residual = text
    for pat in EXPLICIT_PATTERNS.values():
        residual = pat.sub(" ", residual)
    for w in matched_words:
        residual = residual.replace(w, " ")
    if genre:
        residual = residual.replace(genre["name"], " ")
    residual = re.sub(r"[，,。;；、\s]+", " ", residual).strip(" -—·")

    missing = []
    if not residual:
        missing.append("theme")
    if genre is None:
        missing.append("genre")
    if uncertain and not missing:
        missing.append("语义置信度低（建议一句话补充画面/情绪）")
    passed = not missing
    return {"passed": passed, "theme": residual or None, "genre_ok": genre is not None,
            "ambiguous_terms": [], "missing": missing, "uncertain": uncertain}


# ---------------- 主流程 ----------------

def analyze(text: str, dict_rows: dict[str, dict], matcher: str) -> dict:
    explicit = extract_explicit(text)
    matched: list[dict] = []   # {"key": 词, "score": 分数}
    genre = match_genre_alias(text.lower())

    if matcher == "dict":
        for cn in match_descriptor_words(text.lower()):
            matched.append({"key": cn, "score": 1.0})
    else:  # embedding（含混合：词典关键词命中并入，高置信）
        from semantic_matcher import SemanticMatcher
        if not hasattr(analyze, "_matcher_cache"):
            analyze._matcher_cache = SemanticMatcher(
                dict_rows, GENRE_ALIASES, cache_dir=SCRIPT_DIR.parent / "models")
        hits = analyze._matcher_cache.match(text)
        for h in hits:
            if h["kind"] == "word":
                matched.append({"key": h["key"], "score": h["score"]})
            elif h["kind"] == "genre" and genre is None and h["score"] >= 0.25:
                genre = {"name": h["key"], **GENRE_ALIASES.get(h["key"], {"words": []})}
        for cn in match_descriptor_words(text.lower()):
            if cn not in {m["key"] for m in matched}:
                matched.append({"key": cn, "score": 0.6})
    matched.sort(key=lambda m: -m["score"])

    word_keys = [m["key"] for m in matched]
    word_rows, weights = [], []
    for m in matched:
        if m["key"] in dict_rows:
            word_rows.append(dict_rows[m["key"]])
            weights.append(m["score"])
    if genre and genre.get("words"):
        for w in genre["words"]:
            if w in dict_rows and w not in word_keys:
                word_rows.append(dict_rows[w])
                weights.append(0.5)
                matched.append({"key": w, "score": 0.5, "via_genre": True})

    uncertain = bool(matched) and matched[0]["score"] < 0.2
    rx = merge_prescription(word_rows, weights, explicit, genre)
    check = theme_and_pass(text, word_keys, genre, explicit, uncertain)
    return {
        "input": text,
        "explicit": explicit,
        "matched_words": [{k: v for k, v in m.items()} for m in matched],
        "genre": {"name": genre["name"], "genre_id": genre.get("genre_id"),
                  "weak": genre.get("weak", False)} if genre else None,
        "prescription": rx,
        "pass_check": check,
    }


def render(result: dict) -> str:
    p = result["prescription"]
    c = result["pass_check"]
    lines = [f"输入: {result['input']}", "=" * 46]
    lines.append(f"锁定参数: {result['explicit'] or '无'}")
    mw = ", ".join(f"{m['key']}({m['score']})" for m in result["matched_words"])
    lines.append(f"命中词典词: {mw or '无'}")
    if result["genre"]:
        lines.append(f"流派: {result['genre']['name']} -> {result['genre']['genre_id']}"
                     + ("（弱覆盖，需补充数据）" if result["genre"].get("weak") else ""))
    lines.append("--- 音乐语言处方 ---")
    bpm_s = str(p["bpm"] or "?")
    if p.get("bpm_range"):
        bpm_s += f"（区间 {p['bpm_range'][0]:.0f}-{p['bpm_range'][1]:.0f}）"
    lines.append(f"BPM: {bpm_s}")
    lines.append(f"节奏密度: {p['rhythm_density'] or '?'} 音符/秒")
    key_s = " / ".join(p["top_keys"]) or "?"
    if p.get("mode_bias"):
        key_s += f"，{p['mode_bias']} 占比约 {p['major_ratio']:.0%}"
    lines.append(f"调性倾向: {key_s}")
    lines.append(f"配器: {', '.join(p['instruments']) or '?'}")
    if p.get("exclude"):
        lines.append(f"排除: {', '.join(p['exclude'])}")
    if p.get("duration_word"):
        lines.append(f"时长: {p['duration_word']}")
    lines.append("--- PRD pass_check ---")
    lines.append(f"passed={c['passed']}  theme={c['theme']!r}  genre_ok={c['genre_ok']}")
    if not c["passed"]:
        lines.append("=> 进入 0-1 轮澄清：需补 " + " / ".join(c["missing"]))
    return "\n".join(lines)


LLM_INSTRUCTION = (
    "你是音乐特征提取助手。把用户的音乐描述转换为结构化的音乐语言JSON。"
    "只输出一个JSON对象，可用字段：genre(风格标签数组)、mood(情绪标签数组)、"
    "key(调性，如 'F# minor')、tempo(整数BPM)、time_signature(拍号)、"
    "duration_word(时长词)、tempo_word(速度词)、instruments(配器数组)。"
    "无法确定的字段直接省略，不要编造。"
)


def analyze_llm(text: str, dict_rows: dict[str, dict], base_url: str,
                model: str) -> dict:
    """LLM 通道：模型听懂话 + 词典数值底座（BR-01 显式覆盖 / BR-04 区间夹取）。"""
    from llm_client import llm_extract
    explicit = extract_explicit(text)
    llm_json = llm_extract(text, LLM_INSTRUCTION, base_url, model)

    # 模型 mood/genre 标签 -> 词典词
    matched: list[dict] = []
    seen: set[str] = set()
    if llm_json:
        tags = list(llm_json.get("mood") or []) + list(llm_json.get("genre") or [])
        for t in tags:
            tl = str(t).lower()
            hit = None
            for cn, kws in DESCRIPTORS.items():
                if tl == cn.lower() or tl in kws:
                    hit = cn
                    break
            if not hit and str(t) in dict_rows:
                hit = str(t)
            if hit and hit not in seen:
                seen.add(hit)
                matched.append({"key": hit, "score": 0.8, "src": "llm"})

    # 模型 genre 标签 -> 流派别名
    genre = None
    if llm_json:
        for g in list(llm_json.get("genre") or []):
            gl = str(g).lower()
            for name, alias in GENRE_ALIASES.items():
                if name.lower() in gl or gl in name.lower():
                    genre = {"name": name, **alias}
                    break
            if genre:
                break

    word_rows, weights = [], []
    for m in matched:
        if m["key"] in dict_rows:
            word_rows.append(dict_rows[m["key"]])
            weights.append(m["score"])
    rx = merge_prescription(word_rows, weights, explicit, genre)

    # 模型建议数值：显式锁定优先（BR-01），其余夹取到词典区间（BR-04）
    if llm_json:
        if "bpm" not in explicit and isinstance(llm_json.get("tempo"), (int, float)):
            t = int(llm_json["tempo"])
            if rx.get("bpm_range") and not (rx["bpm_range"][0] <= t <= rx["bpm_range"][1]):
                lo, hi = rx["bpm_range"]
                t = int((lo + hi) / 2)  # 越界 -> 收敛到区间中点
            rx["bpm"], rx["bpm_range"] = t, None
        if "key" not in explicit and llm_json.get("key"):
            rx["top_keys"] = [str(llm_json["key"])]
        if llm_json.get("instruments"):
            extra = [str(i) for i in llm_json["instruments"]
                     if str(i) not in rx["instruments"]]
            rx["instruments"] = (rx["instruments"] + extra)[:8]

    uncertain = not matched and not llm_json
    check = theme_and_pass(text, [m["key"] for m in matched], genre, explicit, uncertain)
    return {"input": text, "explicit": explicit, "matched_words": matched,
            "genre": {"name": genre["name"], "genre_id": genre.get("genre_id"),
                      "weak": genre.get("weak", False)} if genre else None,
            "prescription": rx, "pass_check": check, "llm_raw": llm_json}


DEMO_CASES = [
    "霓虹旧雨，暗黑国风 Jersey Club，140 BPM，不要牛铃",
    "赛博朋克",
    "先 lofi 压抑回忆，后半段切 memphis phonk 释放，老友重逢",
    "雨夜高架追逐，紧张悬疑，cinematic",
    "帮我写首歌",
    # 抽象说法（字典关键词完全对不上，验证向量匹配）
    "心里堵得慌，像一个人在下雨天走路",
    "很炸很燃，适合游戏开团的时候放",
    "仙气飘飘，空灵一点的感觉",
    "深夜一个人开车上高架的感觉",
    "久别重逢，心里暖暖的",
]


def main() -> int:
    ap = argparse.ArgumentParser(description="自然语言 -> 音乐语言处方")
    ap.add_argument("--dict", type=Path, default=Path("descriptor_dict.csv"),
                    help="词典 CSV（build_descriptor_dict.py 产出）")
    ap.add_argument("--matcher", choices=["auto", "dict", "embedding", "llm"],
                    default="auto",
                    help="匹配方式：auto=先向量后回退字典（默认）；llm=本地微调模型")
    ap.add_argument("--llm-base-url", default="http://127.0.0.1:11434/v1",
                    help="本地 LLM 服务地址（Ollama 或 LLaMA-Factory api）")
    ap.add_argument("--llm-model", default="qwen2.5:1.5b",
                    help="服务端模型名（Ollama tag 或 LLaMA-Factory 模型路径）")
    ap.add_argument("--text", help="要转换的自然语言")
    ap.add_argument("--demo", action="store_true", help="跑样例")
    ap.add_argument("--text-file", type=Path, help="从 UTF-8 文本文件逐行读取句子")
    ap.add_argument("--interactive", action="store_true",
                    help="交互模式：逐句输入回车转换，空行或 exit 退出")
    args = ap.parse_args()

    dict_rows = load_dict(args.dict)

    matcher = args.matcher
    if matcher == "auto":
        try:
            from semantic_matcher import SemanticMatcher  # noqa: F401
            matcher = "embedding"
        except ImportError:
            matcher = "dict"
    elif matcher == "embedding":
        from semantic_matcher import SemanticMatcher  # noqa: F401
    print(f"匹配方式: {matcher}")

    def run(text: str) -> None:
        try:
            if matcher == "llm":
                result = analyze_llm(text, dict_rows, args.llm_base_url, args.llm_model)
            else:
                result = analyze(text, dict_rows, matcher)
        except Exception as e:  # noqa: BLE001
            if matcher == "embedding":
                print(f"[向量匹配失败，回退字典匹配: {e}]")
                result = analyze(text, dict_rows, "dict")
            elif matcher == "llm":
                print(f"[LLM 调用失败: {e}]")
                return
            else:
                raise
        print(render(result))
        print()

    if args.interactive:
        print("交互模式（输入一句话回车看处方；空行或 exit 退出）:")
        while True:
            try:
                t = input("句子> ").strip()
            except EOFError:
                break
            if not t or t.lower() in ("exit", "quit"):
                break
            run(t)
        return 0

    if args.text_file:
        texts = [ln.strip() for ln in args.text_file.read_text(encoding="utf-8").splitlines()
                 if ln.strip()]
    else:
        texts = DEMO_CASES if args.demo else ([args.text] if args.text else [])
    if not texts:
        ap.error("需要 --text / --demo / --text-file / --interactive")
    for t in texts:
        run(t)
    return 0


if __name__ == "__main__":
    sys.exit(main())
