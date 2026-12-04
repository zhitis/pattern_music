"""本地 LLM 客户端：调用 OpenAI 兼容接口（Ollama / LLaMA-Factory API）做结构化抽取。"""
import json
import re

import requests


def llm_extract(text: str, instruction: str, base_url: str, model: str,
                api_key: str | None = None, timeout: int = 120) -> dict | None:
    """返回模型输出的 JSON dict；失败返回 None。"""
    url = base_url.rstrip("/")
    if url.endswith("/v1"):
        endpoint = f"{url}/chat/completions"
    else:
        endpoint = f"{url}/v1/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": instruction},
                     {"role": "user", "content": text}],
        "temperature": 0,
        "max_tokens": 512,
        "stream": False,
    }
    r = requests.post(endpoint, json=payload, headers=headers, timeout=timeout)
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", content, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
