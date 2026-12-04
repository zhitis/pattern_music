#!/usr/bin/env python3
r"""快速测试本地微调模型：打印模型原始输出 + 管线处方。

用法（PowerShell）:
  & 'D:\conda_envs\midi\python.exe' python\scripts\test_llm.py --text "很炸很燃，适合游戏开团"
  & 'D:\conda_envs\midi\python.exe' python\scripts\test_llm.py --text "久别重逢，心里暖暖的，90 BPM，不要鼓"
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from llm_client import llm_extract
from nl_to_features import LLM_INSTRUCTION, analyze_llm, load_dict, render

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    ap = argparse.ArgumentParser(description="本地微调模型快速测试")
    ap.add_argument("--text", required=True, help="要测试的自然语言")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1",
                    help="LLM 服务地址")
    ap.add_argument("--model", default="qwen2.5:1.5b", help="服务端模型名")
    ap.add_argument("--dict", default=str(Path(__file__).resolve().parent.parent
                                          / "descriptor_dict.csv"),
                    help="词典 CSV")
    args = ap.parse_args()

    print("=== 模型原始输出 ===")
    raw = llm_extract(args.text, LLM_INSTRUCTION, args.base_url, args.model)
    print(json.dumps(raw, ensure_ascii=False, indent=2))

    print("\n=== 管线处方（显式参数锁定 + 词典夹取）===")
    result = analyze_llm(args.text, load_dict(Path(args.dict)),
                         args.base_url, args.model)
    print(render(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
