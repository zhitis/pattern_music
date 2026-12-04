# 板块三：普遍调查（音乐分析与 Pattern 提取）记录

> 围绕"自然语言 ↔ 音乐"的确定性研究产出（全部 PRD BR-04 合规：符号/音频特征确定性派生，无模型自述）。

## 1. 描述词 → 特征词典

- **代码**：`scripts\build_descriptor_dict.py`；词表/流派别名：`scripts\descriptor_kb.py`
- **成果**：`descriptor_dict.csv / .md` —— 22 个描述词（紧张/悬疑/温暖/暗黑/国风…）的
  BPM 区间、节奏密度、调性/大小调占比、常用配器、协同情绪/风格
- **关键发现**：悲伤=91 BPM/69%小调/密度 5.9（最稀疏）；温暖=90 BPM/64%大调/木吉他；
  紧张=140 BPM/78%小调/失真吉他；冷门词（国风/战斗/Boss）在通用数据集覆盖不足 → 标记 TO_VALIDATE

## 2. 自然语言 → 音乐语言 转换器（三通道）

- **代码**：`scripts\nl_to_features.py` + `semantic_matcher.py`（向量）+ `llm_client.py`（LLM）
- **三种匹配方式**：
  - `dict`：词典关键词精确匹配（零依赖、可解释）
  - `embedding`：bge-small-zh 向量语义匹配（抽象说法也能映射，模型缓存于 `python\models\`）
  - `llm`：本地微调模型（板块二）
- **合规设计**：显式参数（BPM/调性/排除项）正则层始终覆盖模型输出（BR-01）；
  处方数值经词典区间夹取（BR-04）
- **用法**：`nl_to_features.py --matcher <dict|embedding|llm> --interactive`

## 3. 音符级 Pattern 库（和弦/节奏/轮廓/动机）

- **代码**：`scripts\build_pattern_lib.py`（确定性算法，多进程）
- **成果**：`pattern_lib\pattern_lib.md`（可读报告）+ `pattern_lib.json`（机器数据）
  —— 从 9,415 首 MIDI 按「风格 × 速度带」36 桶聚合：
  1. **和弦进行**：拍级音高集合→和弦名（三/七和弦），二元进行 Top-8
  2. **鼓组节奏型**：16 步网格（K底鼓/S军鼓/H踩镲），Top-5
  3. **旋律轮廓**：上下行/同音/跳进率、平均音域
  4. **动机句式**：主奏轨音程 4-gram（含时值比）重复次数 + 纯音程模进（移位重复）句式
- **关键发现**：
  - 和弦风格指纹：jazz 自动长出 ii-V-I（`Dm7→G7→C`）；rock 纯四五度（`A→E`）；
    folk 经典进行（`C→Em→Am→Dm`）
  - 鼓型指纹：电子四踩+反拍（`K.H.S.K.K.H.S.H`）；rock（`K.K.S.K.K.K.S.K`）；folk 嘣嚓（`K.S.K.S...`）
  - 旋律指纹：jazz 跳进率 55-60%/音域 42 半音 vs rock 同音 24-30%（riff 式）
  - 万能动机细胞：`+4,+3,-7,+4`（琶音式跳进回跳），模进重复每 300 首出现 60-80 次
- **复现**：`build_pattern_lib.py --joined python\midicaps_joined.csv --midi-root python\data\midicaps --out-dir python\pattern_lib --per-bucket 300 --workers 8`

## 4. 支撑工具

| 脚本 | 作用 |
| :--- | :--- |
| `scripts\quick_stats.py` | manifest 特征分布快照（调性/BPM/时长） |
| `scripts\dev\` | 开发期调试/冒烟脚本（与主流程无关） |

## 5. 待办：蓝图组装器（下一里程碑）

输入（风格 + 速度带 + 情绪）→ 从 Pattern 库抽取：和弦进行 + 鼓型 + 旋律轮廓参数 +
动机句式与模进计划 → 输出可直接喂给符号生成器的**完整歌曲蓝图**（五层音乐语言）。
