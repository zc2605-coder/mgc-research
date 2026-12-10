from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..errors import PipelineError
from ..models import dumps, stable_id


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")



def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".write-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write((dumps(value) + "\n").encode("utf-8"))
        os.replace(temp, path)
    finally:
        if Path(temp).exists():
            Path(temp).unlink()



class Workspace:
    """Local research state. An audit chain detects accidental edits; it is not authentication."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def read(self, name: str, default: Any = None) -> Any:
        path = self.root / (name + ".json")
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else (default if default is not None else [])

    def write(self, name: str, value: Any) -> None:
        atomic_json(self.root / (name + ".json"), value)

    def path(self, relative: str) -> Path:
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root):
            raise PipelineError("Research path escapes its workspace")
        return path

    def audit(self, action: str, payload: Any, actor: str = "automation") -> None:
        entries = self.read("audit")
        self.verify_audit(entries)
        entry = {"sequence": len(entries) + 1, "timestamp": now(), "actor": actor,
                 "action": action, "payload": payload, "previous": entries[-1]["hash"] if entries else ""}
        entry["hash"] = hashlib.sha256(dumps(entry).encode()).hexdigest()
        entries.append(entry)
        self.write("audit", entries)

    @staticmethod
    def verify_audit(entries: list[dict]) -> None:
        previous = ""
        for i, row in enumerate(entries, 1):
            content = {k: v for k, v in row.items() if k != "hash"}
            if row.get("sequence") != i or row.get("previous") != previous or row.get("hash") != hashlib.sha256(dumps(content).encode()).hexdigest():
                raise PipelineError("Research audit chain is inconsistent")
            previous = row["hash"]

    def task(self, kind: str, question: str, **fields: Any) -> None:
        rows = self.read("tasks")
        key = stable_id("task", kind, question, fields.get("source_id"), fields.get("claim_id"))
        if not any(r["task_id"] == key for r in rows):
            rows.append({"task_id": key, "kind": kind, "question": question, "owner": "", "reviewer": "",
                         "status": "open", "hours": None, "due_date": None, "next_action": "Human follow-up required", **fields})
            self.write("tasks", rows)
