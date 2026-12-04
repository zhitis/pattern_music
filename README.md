# StoryBeat 音乐研究 — 工作区总索引

> 2026-12-04 完成。目标：为 PRD（StoryBeat v0.4.1）的 `FR-001/002/004/007` 等
> "确定性能力"建立数据与模型底座：数据集 → 特征词典 → 语义匹配 → 小模型 → Pattern 库。

## 三大板块

| 板块 | 指南 | 核心产出 |
| :--- | :--- | :--- |
| **① 数据集** | [docs/DATA_GUIDE.md](docs/DATA_GUIDE.md) | MidiCaps 168k + LMD 17k、主表 `midicaps_joined.csv`（18 列全关联）、清洗 manifest、指令训练集 |
| **② 小模型** | [docs/MODEL_GUIDE.md](docs/MODEL_GUIDE.md) | Qwen2.5-1.5B LoRA 微调模型（eval_loss 0.077，标签 F1 0.92/0.91/0.98）、API 服务、测试与复现流程 |
| **③ 普遍调查** | [docs/SURVEY_GUIDE.md](docs/SURVEY_GUIDE.md) | 描述词词典、三通道 NL→音乐语言转换器、音符级 Pattern 库（和弦/鼓型/轮廓/动机） |

## 快速上手（5 条命令）

```powershell
cd D:\python\music
$py = 'D:\conda_envs\midi\python.exe'

# 1) NL→音乐语言（本地微调模型通道；需先启动 API 服务，见 MODEL_GUIDE 第 3 节）
& $py python\scripts\test_llm.py --text "雨夜高架追逐，紧张悬疑，cinematic，140 BPM，不要牛铃"

# 2) NL→音乐语言（向量通道，无需服务）
& $py python\scripts\nl_to_features.py --dict python\descriptor_dict.csv --matcher embedding --interactive

# 3) 看描述词词典
start python\descriptor_dict.md

# 4) 看 Pattern 库报告
start python\pattern_lib\pattern_lib.md

# 5) 看特征分布快照
& $py python\scripts\quick_stats.py python\manifest_lmd.csv
```

## 目录地图

```
D:\python\music\
├─ python\
│  ├─ README.md             ← 本文件
│  ├─ docs\                 ← 三板块指南（DATA / MODEL / SURVEY）
│  ├─ scripts\              ← 全部代码（主脚本 + dev\ 调试脚本）
│  ├─ data\                 ← 原始数据集（midicaps 168k + lmd-cleaned 17k）
│  ├─ models\               ← Qwen 底座 + fastembed 向量模型缓存
│  ├─ training_data\        ← 小模型指令数据（24k/1k）
│  ├─ training_output\      ← LoRA 适配器 + checkpoints
│  ├─ pattern_lib\          ← Pattern 库报告与 JSON
│  ├─ clean\                ← LMD 清洗后干净集（17,127 首）
│  ├─ midicaps_joined.csv   ← 研究主表（168,385 行）
│  ├─ manifest_lmd.csv / manifest_midicaps.csv
│  ├─ descriptor_dict.csv/.md
│  ├─ training_config.yaml / api_config.yaml / export_config.yaml / start_llm_api.ps1
│  ├─ requirements_midi.txt / requirements_llm.txt
│  ├─ main.py / build_abstract_data.py   ← 你自己写的文件（未改动）
│  └─ .git / .idea / .venv               ← 你的 IDE 与版本控制产物
└─ .dsh-acl-report\          ← 早前修权限的备份（确认无碍后可删）
```

## 环境（两个 conda 隔离环境）

| 环境 | 用途 | 复现清单 |
| :--- | :--- | :--- |
| `midi`（Python 3.12，`D:\conda_envs\midi`） | 数据处理/清洗/匹配器 | `requirements_midi.txt` |
| `llm`（Python 3.11，`D:\conda_envs\llm`） | 微调训练/API 服务 | `requirements_llm.txt`（torch 走 SJTU 镜像 cu128） |

## 已知缺口与待办（诚实清单）

1. **中文指令数据第二轮微调**：小模型中文 JSON 格式对齐（语义已正确）——待造 500–1000 条中文样本。
2. **蓝图组装器**：把 Pattern 库组装成"完整歌曲蓝图"（SURVEY_GUIDE 第 5 节）——下一里程碑。
3. **冷门词覆盖**：国风/战斗/Boss 等在通用数据集稀少（TO_VALIDATE），需定向补充数据。
4. **磁盘清理（可选）**：`data\` 下两个压缩包（省 ~1.8GB）、`training_output` 的中间 checkpoint（省 ~140MB）。
