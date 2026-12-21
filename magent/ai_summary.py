"""可选 AI 摘要（v3.0 阶段5 P2）：用户自配端点，离线核心不受影响。

设计约束（见 RESEARCH_v3_ui_features.md 功能 9）：
- 不强制、不与核心搜索耦合；
- 无配置时绝不发起任何网络请求；
- 兼容 OpenAI 兼容协议（/v1/chat/completions），因此可接本地 Ollama
  （http://localhost:11434/v1）、LM Studio、各类 API；
- 失败静默降级，不抛给 UI。
"""
from __future__ import annotations

import json
import urllib.request

_PROMPT = ("你是信息挖掘助手。用 3-5 句中文概括以下内容的要点，"
           "标注可能的信息来源与用途，不要编造没有出现的事实。\n\n")


def is_configured(cfg: dict) -> bool:
    return bool((cfg.get("ai_endpoint") or "").strip())


def summarize(text: str, cfg: dict, timeout: float = 60.0) -> str:
    """调用用户配置的 AI 端点做摘要。未配置/失败返回空串（静默降级）。"""
    endpoint = (cfg.get("ai_endpoint") or "").strip()
    if not endpoint or not text.strip():
        return ""
    model = (cfg.get("ai_model") or "gpt-3.5-turbo").strip()
    key = (cfg.get("ai_key") or "").strip()
    url = endpoint.rstrip("/")
    if not url.endswith("/chat/completions"):
        url = url + "/v1/chat/completions" if not url.endswith("/v1") else url + "/chat/completions"
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": _PROMPT + text[:8000]}],
        "temperature": 0.3,
    }).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    try:
        req = urllib.request.Request(url, data=body, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        return (data["choices"][0]["message"]["content"] or "").strip()
    except Exception:
        return ""
