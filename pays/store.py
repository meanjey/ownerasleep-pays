"""JSON file stores for the mailbox, the sandbox outbox and the spend ledger.

Everything the agent "sends" lands in the outbox store. There is no SMTP
code path in this project on purpose: delivery is a file a human reviews.
"""

from __future__ import annotations

import json
import os
import threading


class Store:
    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self._lock = threading.Lock()
        os.makedirs(data_dir, exist_ok=True)

    def _path(self, name: str) -> str:
        return os.path.join(self.data_dir, f"{name}.json")

    def read(self, name: str, default):
        path = self._path(name)
        if not os.path.exists(path):
            return default
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)

    def write(self, name: str, value) -> None:
        path = self._path(name)
        tmp = f"{path}.tmp"
        with self._lock:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(value, fh, indent=2, ensure_ascii=False)
            os.replace(tmp, path)

    def append(self, name: str, item) -> list:
        rows = self.read(name, [])
        rows.append(item)
        self.write(name, rows)
        return rows
