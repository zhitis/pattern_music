"""语义匹配器：把任意自然语言映射到词典词/流派（向量相似度，离线，免 API）。

原理（PRD BR-04 合规边界）：
  向量模型只负责"用户话 → 词典词/特征轴"的语义映射；
  处方数值（BPM/密度/调性/配器）仍来自词典的确定性统计，模型不自述听感。

首次运行会从 HuggingFace 下载模型（约 120MB）到 models/ 目录。
"""
from pathlib import Path

import numpy as np

MODEL_CANDIDATES = [
    "BAAI/bge-small-zh-v1.5",          # 中文语义匹配强（首选）
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
]

DEFAULT_MIN_SCORE = 0.12  # 绝对下限（防噪声）；实际以相对阈值为主


class SemanticMatcher:
    def __init__(self, dict_rows: dict, genre_aliases: dict,
                 model_name: str | None = None, cache_dir: Path | None = None):
        self.entries: list[dict] = []
        texts: list[str] = []
        for cn, row in dict_rows.items():
            # 文档只放"有区分度的内容"，不用共享脚手架标签，避免公共前缀噪声
            parts = [cn]
            if row.get("常用配器Top5"):
                parts.append(row["常用配器Top5"])
            if row.get("协同情绪Top3"):
                parts.append(row["协同情绪Top3"])
            if row.get("协同风格Top3"):
                parts.append(row["协同风格Top3"])
            self.entries.append({"kind": "word", "key": cn})
            texts.append("；".join(parts))
        for name, alias in genre_aliases.items():
            words = "，".join(alias.get("words", []))
            self.entries.append({"kind": "genre", "key": name})
            texts.append(f"{name}；{words}" if words else name)

        from fastembed import TextEmbedding  # 延迟导入：dict 模式不需要它
        last_err = None
        for cand in ([model_name] if model_name else []) + MODEL_CANDIDATES:
            try:
                self.model = TextEmbedding(model_name=cand, cache_dir=str(cache_dir))
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
        else:
            raise RuntimeError(f"向量模型加载失败: {last_err}")
        raw = np.asarray(list(self.model.embed(texts)), dtype="float32")
        # 居中化：减去全体文档均值，消除公共方向带来的虚假相似
        self.embeddings = raw - raw.mean(axis=0, keepdims=True)

    def match(self, text: str, top_k: int = 8,
              min_score: float = DEFAULT_MIN_SCORE) -> list[dict]:
        raw = np.asarray(list(self.model.embed([text]))[0], dtype="float32")
        q = raw - self.embeddings.mean(axis=0)  # 同样居中化
        q = q / (np.linalg.norm(q) + 1e-9)
        embs = self.embeddings / (np.linalg.norm(self.embeddings, axis=1, keepdims=True) + 1e-9)
        scores = (embs @ q).ravel()
        order = np.argsort(-scores)
        top_score = float(scores[order[0]])
        # 相对阈值：至少达到最高分的 50%，且不低于绝对下限
        cutoff = max(min_score, top_score * 0.5)
        hits = []
        for i in order[:top_k]:
            s = float(scores[i])
            if s < cutoff:
                break
            e = self.entries[int(i)]
            hits.append({"kind": e["kind"], "key": e["key"], "score": round(s, 3)})
        return hits
