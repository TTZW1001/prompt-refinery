from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import List

from app.models import AppSettings, HistoryRecord
from app.utils import AppPaths, list_json_files, read_json, write_json, xor_decrypt, xor_encrypt


class SettingsStore:
    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths
        self.paths.ensure()

    def load(self) -> AppSettings:
        raw = read_json(self.paths.config_file, {})
        return AppSettings(
            theme=raw.get("theme", "light"),
            font_size=int(raw.get("font_size", 13)),
            encrypted_api_key=raw.get("encrypted_api_key", ""),
        )

    def save(self, settings: AppSettings) -> None:
        current = self.load()
        if not settings.encrypted_api_key:
            settings.encrypted_api_key = current.encrypted_api_key
        write_json(self.paths.config_file, asdict(settings))

    def get_api_key(self) -> str:
        settings = self.load()
        return xor_decrypt(settings.encrypted_api_key) if settings.encrypted_api_key else ""

    def set_api_key(self, api_key: str) -> None:
        settings = self.load()
        settings.encrypted_api_key = xor_encrypt(api_key.strip())
        write_json(self.paths.config_file, asdict(settings))


class HistoryStore:
    def __init__(self, paths: AppPaths) -> None:
        self.paths = paths
        self.paths.ensure()

    def save_record(self, record: HistoryRecord) -> Path:
        name = f"{record.created_at.replace(':', '-').replace('T', '_')}-{record.record_id}.json"
        path = self.paths.history_dir / name
        write_json(path, asdict(record))
        return path

    def load_records(self) -> List[HistoryRecord]:
        records: List[HistoryRecord] = []
        for file_path in list_json_files(self.paths.history_dir):
            raw = read_json(file_path, {})
            if not raw:
                continue
            records.append(
                HistoryRecord(
                    record_id=raw["record_id"],
                    framework=raw["framework"],
                    framework_name=raw["framework_name"],
                    source_text=raw.get("source_text", ""),
                    structured_input=raw.get("structured_input", {}),
                    result_markdown=raw.get("result_markdown", ""),
                    used_api=bool(raw.get("used_api", False)),
                    created_at=raw.get("created_at", ""),
                )
            )
        records.sort(key=lambda item: item.created_at, reverse=True)
        return records

    def delete_records(self, record_ids: List[str]) -> int:
        removed = 0
        targets = set(record_ids)
        for file_path in self.paths.history_dir.glob("*.json"):
            data = read_json(file_path, {})
            if data.get("record_id") in targets:
                file_path.unlink(missing_ok=True)
                removed += 1
        return removed
