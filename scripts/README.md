# StoryBeat 音乐研究 — MIDI 数据管线

> 项目代码统一放在 `D:\python\music\python\` 下（本目录为其 `scripts\` 子目录）。
> 所有数据也下载在工作区内：`D:\python\music\python\data\`。

## 环境

专用隔离 conda 环境 `midi`（Python 3.12），与系统及其他项目完全隔离。
环境实际路径：`D:\conda_envs\midi`。

```powershell
# 推荐：直接用环境内的 python.exe（最稳）
$py = 'D:\conda_envs\midi\python.exe'
& $py python\scripts\midi_download.py --source lmd-cleaned
```

已装依赖：`mido`、`symusic`（Rust 高速解析）、`requests`、`huggingface_hub`、`tqdm`。

> 注意：特征解析优先走 `symusic`（快 50–100 倍），坏文件自动回退 `mido`；
> 调性估计使用 Krumhansl-Schmuckler（已排除鼓轨 + 八度折叠）。

## 目录结构

```
D:\python\music\python\
├─ .venv\            # 你 IDE 的虚拟环境（保留，不参与本管线）
├─ scripts\          # 本目录（脚本）
├─ data\             # 下载的原始数据（都在工作区内）
│  ├─ lmd-cleaned\   # Lakh 官方清理子集（clean_midi，CC-BY 4.0）
│  └─ midicaps\      # MidiCaps（MIDI + 描述 + 特征）
├─ clean\            # 清洗后的干净集（sha8__原名 扁平命名）
└─ manifest.csv      # 每首文件的状态与特征报告
```

## 使用步骤

### 1. 下载（当前计划：midicaps + lmd-cleaned；maestro 暂缓）

```powershell
$py = 'D:\conda_envs\midi\python.exe'
& $py python\scripts\midi_download.py --source lmd-cleaned   # Lakh 去重子集
& $py python\scripts\midi_download.py --source midicaps      # MidiCaps（HuggingFace）
# （暂缓）& $py python\scripts\midi_download.py --source maestro
```

- 支持断点续传；MAESTRO 下载后自动 sha256 校验（暂缓下载）。
- LMD 国内网络慢时，可改用 OpenDataLab 镜像手动下载：
  https://opendatalab.org.cn/OpenDataLab/Lakh_MIDI_Dataset

### 2. 清洗 + 特征

```powershell
$py = 'D:\conda_envs\midi\python.exe'
& $py python\scripts\midi_clean.py --input python\data\lmd-cleaned --output python\clean --manifest python\manifest.csv
# 多目录一起洗：
& $py python\scripts\midi_clean.py --input python\data\lmd-cleaned python\data\midicaps --output python\clean --manifest python\manifest.csv
```

输出 `manifest.csv`（UTF-8-BOM，Excel 可直接打开）包含每首文件的：
状态（ok / empty / too_short / too_long / few_notes / bpm_out_of_range / duplicate / bad_parse）、
拒绝原因、时长、BPM、音轨数、音符数、音域、K-S 调性估计、音符密度、sha256。

常用参数：`--no-copy`（只出报告）、`--workers 8`、`--min-seconds` / `--max-seconds` / `--min-notes` / `--bpm-min` / `--bpm-max`。

### 3. 特征分布快照

```powershell
& $py python\scripts\quick_stats.py python\manifest_lmd.csv --top 14
```

输出调性 TopN、BPM 分布、时长统计，用于快速检查特征质量。

### 4. 描述词 → 特征词典（PRD FR-001/002 底座）

```powershell
& $py python\scripts\build_descriptor_dict.py --joined python\midicaps_joined.csv `
    --out-csv python\descriptor_dict.csv --out-md python\descriptor_dict.md
```

按描述词（紧张/悬疑/史诗/温暖/暗黑…共 22 个，可在脚本 `DESCRIPTORS` 中增补）
统计对应的 BPM 区间、节奏密度、调性/大小调占比、常用配器与协同情绪/风格。

### 5. 自然语言 → 音乐语言处方（PRD FR-001/002 内核）

```powershell
# 单句转换（输出处方 + PRD 风格 pass_check）
& $py python\scripts\nl_to_features.py --dict python\descriptor_dict.csv --text "雨夜高架追逐，紧张悬疑，cinematic"
# 跑 5 条 PRD 验收样例
& $py python\scripts\nl_to_features.py --dict python\descriptor_dict.csv --demo
```

流程：显式参数抽取（BPM/调性/拍号/排除项，用户锁定字段优先）→ 词典词匹配
（中文词+英文关键词）→ 流派别名（jersey club/phonk/lofi/cinematic/boom bap…）
→ 融合出 BPM、节奏密度、调性/大小调倾向、配器、时长词，并给出
`passed / theme / genre_ok / ambiguous` 判定（未过 → 触发 0-1 轮澄清）。
词表与流派别名在 [descriptor_kb.py](descriptor_kb.py) 中维护。

已知缺口（对照 PRD BR-02）：多风格句（"先 lofi …后切 phonk"）目前只取末位主风格，
待补 `influences` 保留；"帮我写一首"等指令动词待剔除出主题。

### 6. 本地小模型微调（NL → 音乐语言）✅ 已完成

训练结果（Qwen2.5-1.5B-Instruct + LoRA，24k 样本 × 2 epochs，RTX 5070 约 84 分钟）：
train_loss=0.101，eval_loss=0.077；验证集 genre F1=0.92 / mood F1=0.91 /
instruments F1=0.98 / key 一致率 98% / tempo 平均误差 5.7 BPM。

```powershell
# 1) 训练数据准备（已完成: training_data/train.jsonl 24k + dev.jsonl 1k）
& $py python\scripts\build_training_data.py --joined python\midicaps_joined.csv --out-dir python\training_data

# 2) 微调（llm 环境，LLaMA-Factory，bf16 LoRA）
conda activate llm
llamafactory-cli train D:\python\music\python\training_config.yaml

# 3) 评估（验证集指标 + 抽象句子盲测）
& D:\conda_envs\llm\python.exe python\scripts\eval_finetuned.py `
    --base python\models\Qwen2.5-1.5B-Instruct `
    --adapter python\training_output\qwen2.5-1.5b-music `
    --dev python\training_data\dev.jsonl --n 200

# 4) 启动本地 API 服务（OpenAI 兼容，端口 8000；或 pwsh -File start_llm_api.ps1）
& D:\conda_envs\llm\Scripts\llamafactory-cli.exe api D:\python\music\python\api_config.yaml

# 5) 使用 LLM 通道（显式参数 BR-01 覆盖 + 词典 BR-04 夹取，均已实现）
& $py python\scripts\nl_to_features.py --dict python\descriptor_dict.csv `
    --matcher llm --llm-base-url http://127.0.0.1:8000/v1 --llm-model qwen2.5:1.5b `
    --interactive
```

已知边界（下一轮改进）：训练语料为英文 caption，中文抽象句子的 JSON 格式对齐需
补充一批中文指令数据后再微调一轮；模型语义方向（情绪/风格识别）已正确。

### 7. 自检（可选）

```powershell
& $py python\scripts\_smoke_test.py    # 生成测试 MIDI 到 python\_smoke_test
& $py python\scripts\midi_clean.py --input python\_smoke_test --output python\_smoke_test\clean --manifest python\_smoke_test\manifest.csv
```

## 数据源与授权

| 数据集 | 规模 | 授权 | 链接 |
| :--- | :--- | :--- | :--- |
| MidiCaps | 168,385 MIDI + 文本描述 + 特征 | 开放研究 | https://huggingface.co/datasets/amaai-lab/MidiCaps |
| Lakh MIDI (LMD) clean_midi | 官方清理子集（文件名含艺人/曲名）；全集 176,581 首 | **CC-BY 4.0** | https://colinraffel.com/projects/lmd/ |
| MAESTRO v3（暂缓） | 约200h 钢琴演奏 MIDI+音频 | CC BY-NC-SA（非商用） | https://magenta.withgoogle.com/datasets/maestro |

⚠️ 版权提醒：MAESTRO 仅限研究；LMD 为 CC-BY 4.0（使用时需署名出处）；MidiCaps 适合研究探索；
若将来用于商用训练，需再核查各数据集条款或换用自产数据。
