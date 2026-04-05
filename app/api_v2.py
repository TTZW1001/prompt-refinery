from __future__ import annotations

from typing import Dict

from openai import OpenAI

from app.constants import DEEPSEEK_BASE_URL, DEEPSEEK_MODEL
from app.frameworks_v3 import build_structured_prompt


class APIManager:
    def __init__(self, api_key: str = "") -> None:
        self.api_key = api_key.strip()

    def optimize_prompt(self, source_text: str, framework_key: str, field_values: Dict[str, str]) -> Dict[str, object]:
        if not self.api_key:
            raise ValueError("请先配置并保存 API 密钥后再进行优化。")

        prompt = build_structured_prompt(framework_key, field_values, source_text)
        system_message = (
            "你是一名专业提示词优化专家。"
            "请严格根据用户给定框架和原始需求，生成一份优化后的提示词。"
            "只输出优化后的提示词正文，不要附加说明、建议、分析、标题、前言或后记。"
        )

        client = OpenAI(api_key=self.api_key, base_url=DEEPSEEK_BASE_URL)
        response = client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": system_message},
                {"role": "user", "content": prompt},
            ],
            temperature=0.7,
            max_tokens=2000,
            stream=False,
        )
        return {
            "content": (response.choices[0].message.content or "").strip(),
            "used_api": True,
        }
