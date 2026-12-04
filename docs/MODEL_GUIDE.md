# 板块二：小模型使用指南（自然语言 → 音乐语言）

> 本地微调的 Qwen2.5-1.5B-Instruct，把任意音乐描述转换为结构化"音乐语言"JSON。

## 1. 模型资产（都在 `python\` 下）

| 资产 | 位置 | 说明 |
| :--- | :--- | :--- |
| 底座模型 | `python\models\Qwen2.5-1.5B-Instruct\` | 官方 Qwen2.5-1.5B-Instruct（约 3GB） |
| **LoRA 适配器** | `python\training_output\qwen2.5-1.5b-music\` | 本次微调成果（72MB，含 adapter_model.safetensors + tokenizer） |
| 训练 checkpoints | `...\training_output\...\checkpoint-1200 / 1500\` | 中间检查点（可删，省 ~140MB） |
| 训练数据 | `python\training_data\train.jsonl`（24,000）/ `dev.jsonl`（1,000） | alpaca 格式：instruction + caption 输入 + 特征 JSON 输出 |
| 训练配置 | `python\training_config.yaml` | LLaMA-Factory SFT 配置（bf16 LoRA，lr 3e-5，2 epochs） |

## 2. 训练效果（实测指标）

| 指标 | 结果 |
| :--- | :--- |
| train_loss / eval_loss | 0.101 / **0.077**（1500 步，RTX 5070 约 84 分钟） |
| 验证集 genre / mood / instruments | **F1 = 0.92 / 0.91 / 0.98** |
| 调性一致率 / tempo 平均误差 | 98% / **5.7 BPM** |
| 中文抽象句子 | 语义方向全部正确（"心里堵得慌"→sad/slow 等） |

## 3. 快速使用（三步）

```powershell
cd D:\python\music

# ① 启动本地 API 服务（OpenAI 兼容，端口 8000，需保持窗口运行）
& 'D:\conda_envs\llm\Scripts\llamafactory-cli.exe' api D:\python\music\python\api_config.yaml

# ②（另开一个窗口）一键测试：模型原始输出 + 管线处方
& 'D:\conda_envs\midi\python.exe' python\scripts\test_llm.py --text "雨夜高架追逐，紧张悬疑，cinematic，140 BPM，不要牛铃"

# ③ 交互模式（连续测试）
& 'D:\conda_envs\midi\python.exe' python\scripts\nl_to_features.py --dict python\descriptor_dict.csv --matcher llm --llm-base-url http://127.0.0.1:8000/v1 --llm-model qwen2.5:1.5b --interactive
```

也可以浏览器打开 **http://localhost:8000/docs**（Swagger）直接调试 API。

## 4. 重新训练（复现全流程）

```powershell
# ① 准备训练数据（已完成，可跳）
& 'D:\conda_envs\midi\python.exe' python\scripts\build_training_data.py --joined python\midicaps_joined.csv --out-dir python\training_data

# ② 训练（llm 环境，约 84 分钟）
& 'D:\conda_envs\llm\Scripts\llamafactory-cli.exe' train D:\python\music\python\training_config.yaml

# ③ 评估（200 条验证集 + 抽象句子盲测）
& 'D:\conda_envs\llm\python.exe' python\scripts\eval_finetuned.py --base python\models\Qwen2.5-1.5B-Instruct --adapter python\training_output\qwen2.5-1.5b-music --dev python\training_data\dev.jsonl --n 200
```

## 5. 环境（conda 隔离环境 `llm`）

关键包：`torch 2.8.0+cu128`（Blackwell 必需，SJTU 镜像安装）、`llamafactory 0.9.5`、
`transformers 5.6.0`、`peft 0.18.1`、`bitsandbytes 0.50.2`。
完整清单：`python\requirements_llm.txt`（torch 需按文件内注释从 SJTU 镜像装）。

## 6. 已知边界与下一步

- **边界**：训练语料为英文 caption，中文抽象句子的语义识别正确，但 JSON 格式偶有偏离
  （mood 输出成字符串等）。管线已用"显式参数正则层（BR-01）+ 词典区间夹取（BR-04）"兜底，
  实际使用不受影响。
- **下一步**：造 500–1000 条中文指令样本做第二轮微调（可复用 `scripts\build_training_data.py` 框架）。
