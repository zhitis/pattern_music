#!/usr/bin/env python3
"""调试：打印查询对每个词典词的原始相似度，定位阈值/模型问题。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from descriptor_kb import GENRE_ALIASES
from nl_to_features import load_dict
from semantic_matcher import SemanticMatcher

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

queries = [
    "心里堵得慌，像一个人在下雨天走路",
    "帮我写首歌",
    "很炸很燃，适合游戏开团的时候放",
    "深夜一个人开车上高架的感觉",
    "久别重逢，心里暖暖的",
]

dict_rows = load_dict(Path(__file__).resolve().parent.parent / "descriptor_dict.csv")
m = SemanticMatcher(dict_rows, GENRE_ALIASES,
                    cache_dir=Path(__file__).resolve().parent.parent / "models")
for q in queries:
    hits = m.match(q, top_k=9999, min_score=-1.0)  # 不设阈值，看全部
    print(f"\n=== {q} ===")
    for h in hits[:8]:
        print(f"  {h['score']:+.3f}  [{h['kind']}] {h['key']}")
