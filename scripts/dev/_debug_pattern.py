#!/usr/bin/env python3
"""调试：单文件跑 analyze_one，查看四大件原始输出。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_pattern_lib import analyze_one

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

p = Path(__file__).resolve().parent.parent / "data" / "midicaps" / "lmd_full" \
    / "1" / "1a0751ad20e2f82957410a7510a1b13e.mid"
r = analyze_one(str(p))
for k, v in r.items():
    if isinstance(v, dict):
        print(f"{k}: {len(v)} 条, 前3: {list(v.items())[:3]}")
    else:
        print(f"{k}: {v}")
