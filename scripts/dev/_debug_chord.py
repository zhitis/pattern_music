#!/usr/bin/env python3
"""调试和弦提取：打印事件/拍窗/active 内部状态。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from symusic import Score
from build_pattern_lib import name_chord_beat

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

p = Path(__file__).resolve().parent.parent / "data" / "lmd-cleaned" / "clean_midi" \
    / "ABBA" / "Fernando.mid"
s = Score(str(p))
tpq = s.ticks_per_quarter
beat = tpq
print("tpq:", tpq, "tracks:", len(s.tracks), "end:", s.end())

events = []
for tr in s.tracks:
    if tr.is_drum:
        continue
    for n in tr.notes:
        events.append((n.time, n.pitch, 1))
        events.append((n.time + n.duration, n.pitch, -1))
events.sort()
print("events:", len(events), "首尾:", events[0][0], events[-1][0])
print("note 样例(前5):", [(n.time, n.pitch, n.duration) for n in s.tracks[0].notes[:5]])

end = events[-1][0] + beat
active: dict[int, int] = {}
ei = 0
shown = 0
for t0 in range(0, end, beat):
    while ei < len(events) and events[ei][0] < t0:
        _, pitch, d = events[ei]
        if d == 1:
            active[pitch] = active.get(pitch, 0) + 1
        else:
            active[pitch] = max(active.get(pitch, 0) - 1, 0)
        ei += 1
    if shown < 8 and t0 > 0:
        sounding = sorted({pp for pp, c in active.items() if c > 0})
        print(f"beat {t0 // beat}: active={len(sounding)} 低音={sounding[:6]} "
              f"和弦={name_chord_beat(active)}")
        shown += 1
