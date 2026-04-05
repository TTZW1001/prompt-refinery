from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List


@dataclass
class FieldDefinition:
    key: str
    label: str
    required: bool = False
    placeholder: str = ""


@dataclass
class FrameworkDefinition:
    key: str
    name: str
    summary: str
    scenarios: List[str]
    example: str
    fields: List[FieldDefinition]


@dataclass
class HistoryRecord:
    record_id: str
    framework: str
    framework_name: str
    source_text: str
    structured_input: Dict[str, str]
    result_markdown: str
    used_api: bool
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


@dataclass
class AppSettings:
    theme: str = "light"
    font_size: int = 13
    encrypted_api_key: str = ""
