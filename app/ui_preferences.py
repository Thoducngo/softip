"""Persist the appearance choice independently of the app's temporary HTTP port."""
from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path


class UIPreferences:
    def __init__(self, path: Path | None = None):
        self.path = path or (
            Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
            / "SoftIP" / "ui-preferences.json"
        )
        self._lock = threading.Lock()
        self._theme = "light"
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("theme") in ("light", "dark"):
                self._theme = data["theme"]
        except (OSError, ValueError):
            pass

    def get_theme(self) -> str:
        with self._lock:
            return self._theme

    def set_theme(self, theme: str) -> dict:
        if theme not in ("light", "dark"):
            raise ValueError("Giao diện phải là sáng hoặc tối.")
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=self.path.parent,
                    prefix="ui-preferences-", suffix=".tmp", delete=False,
                ) as stream:
                    temporary = Path(stream.name)
                    json.dump({"theme": theme}, stream)
                os.replace(temporary, self.path)
                self._theme = theme
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        return {"theme": theme}
