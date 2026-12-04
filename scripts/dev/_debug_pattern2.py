#!/usr/bin/env python3
"""调试：批量扫描 N 个文件，统计和弦/鼓型/动机的产出率并抽样展示。"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_pattern_lib import analyze_one

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

root = Path(__file__).resolve().parent.parent / "data" / "midicaps" / "lmd_full"
files = [p for p in root.rglob("*.mid")]
rng = random.Random(42)
sample = rng.sample(files, 300)

n_chords = n_drums = n_motif = 0
chord_examples, drum_examples = [], []
for p in sample:
    r = analyze_one(str(p))
    if r.get("chord_bigrams"):
        n_chords += 1
        if len(chord_examples) < 3:
            chord_examples.append(list(r["chord_bigrams"].items())[:4])
    if r.get("drum_patterns"):
        n_drums += 1
        if len(drum_examples) < 3:
            drum_examples.append(list(r["drum_patterns"].items())[:3])
    if r.get("motifs"):
        n_motif += 1
print(f"扫描 {len(sample)} 首: 有和弦 {n_chords}, 有鼓型 {n_drums}, 有动机 {n_motif}")
print("\n和弦样例:")
for ex in chord_examples:
    print("  ", ex)
print("\n鼓型样例:")
for ex in drum_examples:
    print("  ", ex)
