from __future__ import annotations

import base64
import hashlib
import json
import logging
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from app.constants import APP_NAME


class AppPaths:
    def __init__(self) -> None:
        self.base_dir = Path(__file__).resolve().parents[1] / ".appdata"
        self._sync_paths()

    def _sync_paths(self) -> None:
        self.config_file = self.base_dir / "config.json"
        self.history_dir = self.base_dir / "history"
        self.logs_dir = self.base_dir / "logs"
        self.log_file = self.logs_dir / "app.log"

    def ensure(self) -> None:
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.history_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)


def project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parents[1]


def app_icon_path() -> Path:
    return project_root() / "icon.ico"


def setup_logging(paths: AppPaths) -> None:
    paths.ensure()
    logging.basicConfig(
        filename=str(paths.log_file),
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        encoding="utf-8",
    )


def read_json(path: Path, default: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if not path.exists():
        return default or {}
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        logging.exception("璇诲彇 JSON 澶辫触: %s", path)
        return default or {}


def write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def word_count(text: str) -> int:
    return len(text.strip()) if text.strip() else 0


def detect_and_read_text(path: Path) -> str:
    content = path.read_bytes()
    for encoding in ("utf-8", "utf-8-sig", "gb18030", "gbk", "latin-1"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="ignore")


def machine_secret() -> bytes:
    raw = f"{APP_NAME}::{Path(__file__).resolve().parents[1]}".encode("utf-8")
    return hashlib.sha256(raw).digest()


def xor_encrypt(text: str) -> str:
    if not text:
        return ""
    secret = machine_secret()
    payload = text.encode("utf-8")
    encrypted = bytes(byte ^ secret[index % len(secret)] for index, byte in enumerate(payload))
    return base64.urlsafe_b64encode(encrypted).decode("ascii")


def xor_decrypt(token: str) -> str:
    if not token:
        return ""
    secret = machine_secret()
    payload = base64.urlsafe_b64decode(token.encode("ascii"))
    decrypted = bytes(byte ^ secret[index % len(secret)] for index, byte in enumerate(payload))
    return decrypted.decode("utf-8")


def timestamp_filename(prefix: str = "浼樺寲") -> str:
    from datetime import datetime

    return f"{prefix}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.md"


def make_record_id() -> str:
    return uuid.uuid4().hex


def list_json_files(path: Path) -> Iterable[Path]:
    if not path.exists():
        return []
    return sorted(path.glob("*.json"), reverse=True)

