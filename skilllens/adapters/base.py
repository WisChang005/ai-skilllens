from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from ..models import AgentProfile, UsageEvidence

_COMMAND_RE = re.compile(r"^\s*/([A-Za-z0-9][A-Za-z0-9_-]*)(?:\s|$)")
_EVENT_TYPES = {"skill", "skill_invocation", "skill_invoked", "skill_used"}


@dataclass(frozen=True)
class AdapterResult:
    evidence: list[UsageEvidence]
    warnings: list[str]


def _iso_timestamp(value: object) -> str | None:
    if isinstance(value, (int, float)):
        seconds = value / 1000 if abs(value) >= 10_000_000_000 else value
        try:
            return datetime.fromtimestamp(seconds, timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()
    return None


def _json_records(path: Path) -> tuple[Iterable[dict[str, object]], int]:
    if path.suffix == ".json":
        try:
            value = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return (), 1
        if isinstance(value, dict):
            return (value,), 0
        if isinstance(value, list):
            return (item for item in value if isinstance(item, dict)), 0
        return (), 0

    records: list[dict[str, object]] = []
    malformed = 0
    try:
        stream = path.open(encoding="utf-8", errors="replace")
    except OSError:
        return (), 1
    with stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                malformed += 1
                continue
            if isinstance(value, dict):
                records.append(value)
    return records, malformed


class JsonHistoryAdapter:
    agent = ""
    history_names: tuple[str, ...] = ("history.jsonl",)
    timestamp_names: tuple[str, ...] = ("timestamp", "ts")
    text_names: tuple[str, ...] = ("text", "display")

    def history_paths(self, profile: AgentProfile) -> Iterable[Path]:
        root = Path(profile.root_path)
        for name in self.history_names:
            path = root / name
            if path.is_file():
                yield path

    def collect(self, profile: AgentProfile, known: dict[str, str]) -> AdapterResult:
        evidence: list[UsageEvidence] = []
        warnings: list[str] = []
        for history_path in self.history_paths(profile):
            try:
                records, malformed = _json_records(history_path)
            except OSError as exc:
                warnings.append(f"inaccessible history {history_path}: {exc}")
                continue
            if malformed:
                warnings.append(f"{malformed} malformed history record(s) in {history_path}")
            unsupported = 0
            for record in records:
                schema = record.get("schema_version", record.get("schemaVersion"))
                if schema not in (None, 1, "1", "v1"):
                    unsupported += 1
                    continue
                skill = self._record_skill(record, known)
                timestamp = next((_iso_timestamp(record.get(name)) for name in self.timestamp_names if record.get(name) is not None), None)
                if not skill or not timestamp:
                    continue
                session_id = next((record.get(name) for name in ("session_id", "sessionId") if isinstance(record.get(name), str)), None)
                evidence.append(
                    UsageEvidence(
                        timestamp=timestamp,
                        skill_name=skill[0],
                        session_id=session_id,
                        source=str(history_path),
                        confidence=skill[1],
                        agent=profile.agent,
                        profile=profile.profile,
                    )
                )
            if unsupported:
                warnings.append(f"{unsupported} unsupported history record(s) in {history_path}")
        return AdapterResult(evidence=evidence, warnings=warnings)

    def _record_skill(self, record: dict[str, object], known: dict[str, str]) -> tuple[str, str] | None:
        for key in ("skill_name", "skillName"):
            value = record.get(key)
            if isinstance(value, str) and value.casefold() in known:
                return known[value.casefold()], "HIGH"

        event_type = record.get("type") or record.get("event") or record.get("kind")
        if isinstance(event_type, str) and event_type.casefold() in _EVENT_TYPES:
            value = record.get("skill")
            if isinstance(value, str) and value.casefold() in known:
                return known[value.casefold()], "HIGH"

        for key in self.text_names:
            value = record.get(key)
            if not isinstance(value, str):
                continue
            match = _COMMAND_RE.match(value)
            if match and match.group(1).casefold() in known:
                return known[match.group(1).casefold()], "MEDIUM"
        return None
