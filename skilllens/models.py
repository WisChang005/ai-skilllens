from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class AgentProfile:
    agent: str
    profile: str
    root_path: str
    detected_version: str | None = None
    platform: str = ""


@dataclass(frozen=True)
class SkillInstallation:
    skill_name: str
    path: str
    agent: str
    profile: str
    version: str | None = None
    content_hash: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class UsageEvidence:
    timestamp: str
    skill_name: str
    session_id: str | None
    source: str
    confidence: str
    agent: str
    profile: str


@dataclass(frozen=True)
class SkillSummary:
    skill_name: str
    observed_calls: int
    first_seen: str | None
    last_seen: str | None
    confidence: str
    status: str
    duplicate_locations: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class InstallationSummary:
    skill_name: str
    path: str
    agent: str
    profile: str
    observed_calls: int
    first_seen: str | None
    last_seen: str | None
    confidence: str
    status: str
    shared_observed_calls: int = 0
    shared_from: list[str] = field(default_factory=list)


@dataclass
class ScanResult:
    profiles: list[AgentProfile] = field(default_factory=list)
    installations: list[SkillInstallation] = field(default_factory=list)
    usage: list[UsageEvidence] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
