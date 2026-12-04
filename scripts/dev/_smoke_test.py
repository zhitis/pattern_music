#!/usr/bin/env python3
"""生成几个合成 MIDI 用于冒烟测试清洗管线（用完可删）。"""
import shutil
from pathlib import Path

import mido

BASE = Path(__file__).resolve().parent.parent / "_smoke_test"
if BASE.exists():
    shutil.rmtree(BASE)
BASE.mkdir(parents=True)


def write_good(path: Path) -> None:
    mid = mido.MidiFile(type=1)
    t0 = mido.MidiTrack()
    t0.append(mido.MetaMessage("set_tempo", tempo=500000))  # 120 BPM
    mid.tracks.append(t0)
    t1 = mido.MidiTrack()
    for n in (60, 64, 67, 71, 64, 67, 71, 72, 71, 67, 64, 60):
        t1.append(mido.Message("note_on", note=n, velocity=100, time=120))
        t1.append(mido.Message("note_off", note=n, velocity=0, time=120))
    mid.tracks.append(t1)
    mid.save(path)


write_good(BASE / "good1.mid")
write_good(BASE / "good1_dup.mid")  # 与 good1 内容一致 -> 应判 duplicate
mido.MidiFile().save(BASE / "empty.mid")  # 无音符 -> 应判 empty
print("smoke files created at", BASE)
