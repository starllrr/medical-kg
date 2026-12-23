# -*- coding: utf-8 -*-
"""
大模型 API 调用模块（OpenAI 兼容接口，httpx 直连，不依赖官方 SDK）。
支持：豆包(火山方舟)、DeepSeek、通义千问(百炼)、智谱等兼容 /chat/completions 的服务。
api_key 优先级：config.json > 环境变量 LLM_API_KEY。
"""
import os
import json
import httpx


class LLMClient:
    def __init__(self, cfg):
        self.base_url = cfg["base_url"].rstrip("/")
        self.api_key = cfg.get("api_key") or os.environ.get("LLM_API_KEY", "")
        self.model = cfg["model"]
        self.temperature = cfg.get("temperature", 0.0)
        self.timeout = cfg.get("timeout", 30)
        self.enabled = bool(self.api_key)

    def chat(self, system_prompt, user_prompt, response_json=True):
        """返回模型文本；未配置 Key 时抛出 RuntimeError，由上层走规则兜底。"""
        if not self.enabled:
            raise RuntimeError("未配置 LLM_API_KEY / api_key，无法调用大模型")
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": self.temperature,
        }
        if response_json:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.api_key}",
                   "Content-Type": "application/json"}
        r = httpx.post(f"{self.base_url}/chat/completions",
                       json=payload, headers=headers, timeout=self.timeout)
        r.raise_for_status()
        data = r.json()
        return data["choices"][0]["message"]["content"]
