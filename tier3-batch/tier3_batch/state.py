"""데이터셋별 진행 워터마크 (last_done 날짜). 재실행 시 이어서 수집."""
from __future__ import annotations

import json
import os


class State:
    def __init__(self, path: str):
        self.path = path
        self.data: dict[str, str] = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self.data = json.load(f)

    def last_done(self, dataset: str) -> str | None:
        return self.data.get(dataset)

    def mark(self, dataset: str, date_iso: str) -> None:
        cur = self.data.get(dataset)
        if cur is None or date_iso > cur:
            self.data[dataset] = date_iso
            self._save()

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2, sort_keys=True)
        os.replace(tmp, self.path)
