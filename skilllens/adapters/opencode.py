from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Iterable

from ..models import AgentProfile, UsageEvidence
from .base import AdapterResult, _iso_timestamp


class OpenCodeAdapter:
    agent = "opencode"

    def _home(self, profile: AgentProfile) -> Path:
        root = Path(profile.root_path).expanduser()
        return root.parent.parent if root.parent.name == ".config" else root.parent

    def _database_paths(self, profile: AgentProfile) -> Iterable[Path]:
        home = self._home(profile)
        data_home = os.environ.get("OPENCODE_DATA_HOME") or os.environ.get("XDG_DATA_HOME")
        candidates: list[Path] = []
        if data_home:
            base = Path(data_home).expanduser()
            candidates.append(base if base.name == "opencode" else base / "opencode")
        candidates.extend([
            home / ".local" / "share" / "opencode",
            home / "Library" / "Application Support" / "opencode",
            Path(profile.root_path) / "data",
        ])
        seen: set[Path] = set()
        for base in candidates:
            path = base if base.suffix == ".db" else base / "opencode.db"
            try:
                resolved = path.resolve()
            except OSError:
                continue
            if resolved in seen or not path.is_file():
                continue
            seen.add(resolved)
            yield path

    @staticmethod
    def _skill_name(record: dict[str, object]) -> str | None:
        state = record.get("state")
        if not isinstance(state, dict):
            return None
        for container in (state.get("input"), state.get("metadata")):
            if isinstance(container, dict) and isinstance(container.get("name"), str):
                return container["name"]
        return None

    @staticmethod
    def _skill_dir(record: dict[str, object]) -> Path | None:
        state = record.get("state")
        metadata = state.get("metadata") if isinstance(state, dict) else None
        directory = metadata.get("dir") if isinstance(metadata, dict) else None
        if not isinstance(directory, str):
            return None
        path = Path(directory).expanduser()
        return path if path.is_dir() and (path / "SKILL.md").is_file() else None

    def _records(self, profile: AgentProfile) -> tuple[list[tuple[str, int, dict[str, object]]], list[str]]:
        rows: list[tuple[str, int, dict[str, object]]] = []
        warnings: list[str] = []
        for database in self._database_paths(profile):
            try:
                connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
                query = connection.execute("SELECT session_id, time_created, data FROM part WHERE data IS NOT NULL")
            except sqlite3.Error as error:
                warnings.append(f"inaccessible OpenCode database {database}: {error}")
                continue
            try:
                for session_id, created, raw in query:
                    try:
                        record = json.loads(raw)
                    except (TypeError, json.JSONDecodeError):
                        continue
                    if isinstance(record, dict) and record.get("tool") == "skill":
                        rows.append((session_id, created, record))
            except sqlite3.Error as error:
                warnings.append(f"unable to read OpenCode database {database}: {error}")
            finally:
                connection.close()
        return rows, warnings

    def discover_skill_dirs(self, profile: AgentProfile) -> tuple[list[Path], list[str]]:
        rows, warnings = self._records(profile)
        paths: dict[Path, None] = {}
        for _, _, record in rows:
            skill_dir = self._skill_dir(record)
            if skill_dir is not None:
                paths.setdefault(skill_dir.resolve(), None)
        return list(paths), warnings

    def collect(self, profile: AgentProfile, known: dict[str, str]) -> AdapterResult:
        rows, warnings = self._records(profile)
        evidence: list[UsageEvidence] = []
        seen_calls: set[tuple[str, str]] = set()
        source = next(iter(self._database_paths(profile)), None)
        for session_id, created, record in rows:
            state = record.get("state")
            if isinstance(state, dict) and state.get("status") not in (None, "completed"):
                continue
            name = self._skill_name(record)
            timestamp = _iso_timestamp(created)
            call_id = record.get("callID")
            key = (session_id, call_id if isinstance(call_id, str) else name or "")
            if not name or name.casefold() not in known or not timestamp or key in seen_calls:
                continue
            seen_calls.add(key)
            evidence.append(
                UsageEvidence(
                    timestamp=timestamp,
                    skill_name=known[name.casefold()],
                    session_id=session_id,
                    source=str(source) if source else "opencode.db",
                    confidence="HIGH",
                    agent=profile.agent,
                    profile=profile.profile,
                )
            )
        return AdapterResult(evidence=evidence, warnings=warnings)
