# 板块一：数据集指南（StoryBeat 音乐研究）

> 所有数据都在 `D:\python\music\python\` 工作区内，通过脚本可完全复现。

## 1. 原始数据集清单

| 数据集 | 规模 | 授权 | 原始位置 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| **MidiCaps** | 168,385 首 MIDI + 文本描述 + 标签特征 | 开放研究（HuggingFace `amaai-lab/MidiCaps`） | `python\data\midicaps\` | 核心研究语料：每首配英文 caption、genre/mood 标签及概率、调性、拍号、tempo、和弦、配器 |
| **LMD clean_midi** | 17,257 首（含艺人/曲名） | CC-BY 4.0 | `python\data\lmd-cleaned\` | Lakh MIDI 官方干净子集，文件名含艺人/曲名，用于特征校准与听感标签研究 |

原始压缩包（`data\midicaps\midicaps.tar.gz` 1.6GB、`data\lmd-cleaned\clean_midi.tar.gz` 234MB）
保留可复现，删除可省 1.8GB 磁盘。

## 2. 衍生数据（脚本产出，均可重新生成）

| 文件 | 内容 | 生成命令 |
| :--- | :--- | :--- |
| `python\midicaps_joined.csv` | **研究主表**：168,385 行 × 18 列，caption+标签+特征全关联 | `scripts\join_midicaps.py` |
| `python\manifest_lmd.csv` | LMD 17,257 首的清洗状态 + 符号特征（BPM/调性/密度） | `scripts\midi_clean.py` |
| `python\manifest_midicaps.csv` | MidiCaps 168,385 首的清洗状态 + 符号特征 | `scripts\midi_clean.py` |
| `python\clean\` | LMD 清洗后干净集 17,127 首（`sha256前8位__原名` 命名） | `scripts\midi_clean.py` |
| `python\descriptor_dict.csv/.md` | 22 个描述词的特征处方（BPM区间/密度/调性/配器） | `scripts\build_descriptor_dict.py` |
| `python\training_data\` | 小模型指令数据：train 24,000 + dev 1,000（alpaca 格式） | `scripts\build_training_data.py` |

## 3. 主表字段说明（`midicaps_joined.csv`）

```
location          MIDI 相对路径（关联 data\midicaps\ 下的文件）
status            清洗状态（ok / bad_parse / ...）
caption           自然语言听感描述（英文）
genre / mood      风格/情绪标签列表（39 / 44 种词表）
tag_key           数据集自带调性      our_key_guess  我们计算的调性(K-S)
tag_tempo         自带 BPM             our_bpm        我们计算的 BPM
time_signature    拍号                 chord_summary  主要和弦
instrument_summary 配器列表            duration_word/tempo_word  时长/速度词
our_notes         音符数               our_note_density 音符/秒
sha256            文件指纹（去重用）
```

> 真实样例行见 `docs\DATA_GUIDE.md` 生成时的报告；主表第一行即含全部字段样例。

## 4. 复现命令（midi 环境）

```powershell
$py = 'D:\conda_envs\midi\python.exe'
# 1) 下载（断点续传）
& $py python\scripts\midi_download.py --source midicaps
& $py python\scripts\midi_download.py --source lmd-cleaned
# 2) 清洗 + 特征
& $py python\scripts\midi_clean.py --input python\data\lmd-cleaned --output python\clean --manifest python\manifest_lmd.csv
& $py python\scripts\midi_clean.py --input python\data\midicaps --manifest python\manifest_midicaps.csv --no-copy
# 3) 关联主表
& $py python\scripts\join_midicaps.py --manifest python\manifest_midicaps.csv --tags python\data\midicaps\train.json --out python\midicaps_joined.csv
```

依赖：`python\requirements_midi.txt`

## 5. 数据出处与引用

本仓库训练数据与 Pattern 库的血缘关系：

```
Lakh MIDI Dataset（MIDI 文件本体，CC-BY 4.0）
  → MidiCaps（为其配 LLM 生成的文本描述与特征标签）
    → midicaps_joined.csv / training_data / pattern_lib
```

引用本文档涉及的数据时，请引用以下两篇：

```bibtex
@inproceedings{melechovsky2024midicaps,
  title     = {MidiCaps: A Large-Scale MIDI Dataset with Text Captions},
  author    = {Melechovsk{\'y}, Jan and Roy, Abhinaba and Herremans, Dorien},
  booktitle = {Proceedings of the 25th International Society for Music Information Retrieval Conference (ISMIR)},
  pages     = {858--865},
  year      = {2024},
  url       = {https://arxiv.org/abs/2406.02255}
}

@phdthesis{raffel2016learning,
  title  = {Learning-Based Methods for Comparing Sequences, with Applications to Audio-to-MIDI Alignment and Matching},
  author = {Raffel, Colin},
  school = {Columbia University},
  year   = {2016}
}
```
