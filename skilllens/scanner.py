from __future__ import annotations

import hashlib
import json
import os
import platform
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterable

from .adapters import adapter_for
from .models import AgentProfile, InstallationSummary, ScanResult, SkillInstallation, SkillSummary, UsageEvidence

SUPPORTED_AGENTS = ("codex", "claude", "antigravity", "opencode")
MAX_SKILL_BYTES = 10 * 1024 * 1024
_CONFIDENCE_ORDER = {"UNKNOWN": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3}


def _profile_name(agent: str, root: Path) -> str:
    if agent == "opencode":
        if root.name in {"opencode", ".opencode"}:
            return "default"
        return root.name.removeprefix("opencode-").removeprefix(".opencode-") or "default"
    if agent == "antigravity" and root.parent.name == ".gemini":
        if root.name == "config":
            return "default"
        if root.name == "antigravity":
            return "ide"
        if root.name.startswith("antigravity-"):
            return root.name.removeprefix("antigravity-") or "default"
    if root.name in {f".{agent}", agent} or (root.name == agent and root.parent.name == ".config"):
        return "default"
    return root.name.removeprefix(f".{agent}-") or "default"


def _candidate_roots(home: Path, agent: str, *, use_environment: bool = True) -> list[Path]:
    if agent == "opencode":
        config_base = (
            Path(os.environ.get("OPENCODE_CONFIG_HOME", os.environ.get("XDG_CONFIG_HOME", home / ".config"))).expanduser()
            if use_environment
            else home / ".config"
        )
        config_home = config_base if config_base.name == "opencode" else config_base / "opencode"
        defaults = [config_home, home / ".opencode"]
        candidates = defaults + sorted(config_home.glob("opencode-*")) + sorted(home.glob(".opencode-*"))
    elif agent == "antigravity":
        gemini = home / ".gemini"
        defaults = [
            gemini / "config",
            gemini / "antigravity-cli",
            gemini / "antigravity",
            home / ".config" / "antigravity",
            home / ".antigravity",
        ]
        candidates = defaults + sorted(gemini.glob("antigravity-*")) + sorted(home.glob(".antigravity-*"))
    else:
        defaults = [home / f".{agent}"]
        candidates = defaults + sorted(home.glob(f".{agent}-*"))
    roots: list[Path] = []
    seen: set[Path] = set()
    for path in candidates:
        if not path.is_dir():
            continue
        if path not in defaults and not any((path / marker).exists() for marker in ("skills", "custom-skills", "history.jsonl", "sessions", "conversations", "brain")):
            continue
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if resolved in seen:
            continue
        seen.add(resolved)
        roots.append(path)
    return roots


def _skill_roots(root: Path) -> Iterable[Path]:
    candidates = [root / "skills", root / "custom-skills"]
    plugins = root / "plugins"
    if plugins.is_dir():
        try:
            candidates.extend(plugin / "skills" for plugin in sorted(plugins.iterdir()))
        except OSError:
            pass

    seen: set[Path] = set()
    for candidate in candidates:
        if not candidate.is_dir():
            continue
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved not in seen:
            seen.add(resolved)
            yield candidate


def _frontmatter(data: bytes) -> dict[str, str]:
    text = data[:65536].decode("utf-8", errors="replace")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}

    fields: dict[str, str] = {}
    for line in lines[1:64]:
        stripped = line.strip()
        if stripped == "---":
            break
        key, separator, value = line.partition(":")
        if not separator:
            continue
        key = key.strip()
        if key not in {"name", "version", "description"}:
            continue
        fields[key] = value.strip().strip("'\"")
    return fields


def _version(root: Path) -> str | None:
    version_file = root / "version.json"
    try:
        value = json.loads(version_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return str(value["version"]) if isinstance(value, dict) and value.get("version") else None


def _discover_skills(
    profile: AgentProfile, result: ScanResult, extra_skill_dirs: Iterable[Path] = ()
) -> None:
    skill_dirs: list[Path] = []
    for skills_root in _skill_roots(Path(profile.root_path)):
        try:
            skill_dirs.extend(entry for entry in sorted(skills_root.iterdir()) if entry.is_dir())
        except OSError as exc:
            result.warnings.append(f"inaccessible skills directory {skills_root}: {exc}")
            continue
    skill_dirs.extend(extra_skill_dirs)
    seen: set[Path] = set()
    for skill_dir in skill_dirs:
        try:
            resolved = skill_dir.resolve()
        except OSError:
            continue
        if resolved in seen:
            continue
        seen.add(resolved)

        if not (skill_dir / "SKILL.md").is_file():
            continue
        skill_file = skill_dir / "SKILL.md"
        try:
            if skill_file.stat().st_size > MAX_SKILL_BYTES:
                result.warnings.append(f"skill exceeds {MAX_SKILL_BYTES} bytes: {skill_file}")
                continue
            data = skill_file.read_bytes()
        except OSError as exc:
            result.warnings.append(f"inaccessible skill {skill_file}: {exc}")
            continue

        metadata = _frontmatter(data)
        result.installations.append(
            SkillInstallation(
                skill_name=metadata.get("name") or skill_dir.name,
                path=str(skill_dir),
                agent=profile.agent,
                profile=profile.profile,
                version=metadata.get("version"),
                content_hash=hashlib.sha256(data).hexdigest()[:16],
                metadata=metadata,
            )
        )


def _discover_usage(profile: AgentProfile, result: ScanResult) -> None:
    known = {
        alias: item.skill_name
        for item in result.installations
        if item.agent == profile.agent and item.profile == profile.profile
        for alias in {
            item.skill_name.casefold(),
            Path(item.path).name.casefold(),
            item.skill_name.casefold().replace(" ", "-").replace("_", "-"),
        }
    }
    if not known:
        return

    adapter_result = adapter_for(profile.agent).collect(profile, known)
    result.usage.extend(adapter_result.evidence)
    result.warnings.extend(adapter_result.warnings)


def scan(
    home: str | os.PathLike[str] | None = None,
    agent: str | None = None,
    profile: str | None = None,
) -> ScanResult:
    """Inventory installed skills without reading session bodies or modifying files."""
    explicit_home = home is not None
    home_path = Path(home or os.environ.get("HOME", Path.home())).expanduser()
    agents = (agent,) if agent else SUPPORTED_AGENTS
    result = ScanResult()

    for agent_name in agents:
        if agent_name not in SUPPORTED_AGENTS:
            raise ValueError(f"unsupported agent: {agent_name}")
        for root in _candidate_roots(home_path, agent_name, use_environment=not explicit_home):
            profile_name = _profile_name(agent_name, root)
            if profile and profile_name != profile:
                continue
            agent_profile = AgentProfile(
                agent=agent_name,
                profile=profile_name,
                root_path=str(root),
                detected_version=_version(root),
                platform=platform.system().lower(),
            )
            result.profiles.append(agent_profile)
            adapter = adapter_for(agent_name)
            extra_skill_dirs: list[Path] = []
            if hasattr(adapter, "discover_skill_dirs"):
                extra_skill_dirs, discovery_warnings = adapter.discover_skill_dirs(agent_profile)
                result.warnings.extend(discovery_warnings)
            _discover_skills(agent_profile, result, extra_skill_dirs)
            _discover_usage(agent_profile, result)

    result.installations.sort(key=lambda item: (item.skill_name.casefold(), item.agent, item.profile))
    return result


def summaries(result: ScanResult) -> list[SkillSummary]:
    installations: dict[str, list[SkillInstallation]] = {}
    evidence: dict[str, list[UsageEvidence]] = {}
    for item in result.installations:
        installations.setdefault(item.skill_name.casefold(), []).append(item)
    for item in result.usage:
        evidence.setdefault(item.skill_name.casefold(), []).append(item)

    output: list[SkillSummary] = []
    for key, items in installations.items():
        events = sorted(evidence.get(key, []), key=lambda item: item.timestamp)
        locations = [f"{item.agent}/{item.profile}:{item.path}" for item in items]
        confidence = max((event.confidence for event in events), key=lambda value: _CONFIDENCE_ORDER.get(value, 0), default="UNKNOWN")
        output.append(
            SkillSummary(
                skill_name=items[0].skill_name,
                observed_calls=len(events),
                first_seen=events[0].timestamp if events else None,
                last_seen=events[-1].timestamp if events else None,
                confidence=confidence,
                status=("Observed" if events else "Never observed (insufficient evidence)"),
                duplicate_locations=locations if len(locations) > 1 else [],
            )
        )
    return sorted(output, key=lambda item: item.skill_name.casefold())


def duplicate_groups(result: ScanResult) -> list[dict[str, object]]:
    by_name: dict[str, list[SkillInstallation]] = defaultdict(list)
    by_hash: dict[str, list[SkillInstallation]] = defaultdict(list)
    for item in result.installations:
        by_name[item.skill_name.casefold()].append(item)
        if item.content_hash:
            by_hash[item.content_hash].append(item)

    groups: list[dict[str, object]] = []
    for items in by_name.values():
        representatives = _physical_representatives(items)
        if len(representatives) > 1:
            groups.append({
                "kind": "same-name",
                "skill_names": sorted({item.skill_name for item in representatives}),
                "content_hashes": sorted({item.content_hash for item in representatives if item.content_hash}),
                "locations": [f"{item.agent}/{item.profile}:{item.path}" for item in representatives],
            })
    for content_hash, items in by_hash.items():
        representatives = _physical_representatives(items)
        if len(representatives) > 1 and len({item.skill_name.casefold() for item in representatives}) > 1:
            groups.append({
                "kind": "same-content",
                "skill_names": sorted({item.skill_name for item in representatives}),
                "content_hashes": [content_hash],
                "locations": [f"{item.agent}/{item.profile}:{item.path}" for item in representatives],
            })
    names = sorted(by_name)
    for index, left in enumerate(names):
        for right in names[index + 1:]:
            left_key = left.replace("-", "").replace("_", "")
            right_key = right.replace("-", "").replace("_", "")
            if SequenceMatcher(None, left_key, right_key).ratio() < 0.9:
                continue
            items = _physical_representatives(by_name[left] + by_name[right])
            if len(items) < 2 or len({item.skill_name.casefold() for item in items}) < 2:
                continue
            groups.append({
                "kind": "similar-name",
                "skill_names": sorted({item.skill_name for item in items}),
                "content_hashes": sorted({item.content_hash for item in items if item.content_hash}),
                "locations": [f"{item.agent}/{item.profile}:{item.path}" for item in items],
            })
    return sorted(groups, key=lambda item: (str(item["kind"]), str(item["skill_names"])))


def _physical_key(item: SkillInstallation) -> str:
    try:
        return str(Path(item.path).resolve())
    except OSError:
        return item.path


def _physical_representatives(items: list[SkillInstallation]) -> list[SkillInstallation]:
    representatives: dict[str, SkillInstallation] = {}
    for item in items:
        representatives.setdefault(_physical_key(item), item)
    return list(representatives.values())


def shared_groups(result: ScanResult) -> list[dict[str, object]]:
    by_physical: dict[str, list[SkillInstallation]] = defaultdict(list)
    for item in result.installations:
        by_physical[_physical_key(item)].append(item)
    groups = [
        {
            "kind": "shared-location",
            "skill_names": sorted({item.skill_name for item in items}),
            "locations": [f"{item.agent}/{item.profile}:{item.path}" for item in items],
        }
        for items in by_physical.values()
        if len(items) > 1
    ]
    return sorted(groups, key=lambda item: (str(item["kind"]), str(item["skill_names"])))


def installation_summaries(
    result: ScanResult,
    days: int | None = None,
    now: datetime | None = None,
) -> list[InstallationSummary]:
    if days is not None and days < 0:
        raise ValueError("days must be non-negative")
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days) if days is not None else None
    by_location: dict[tuple[str, str, str], list[SkillInstallation]] = defaultdict(list)
    for installation in result.installations:
        by_location[(installation.skill_name.casefold(), installation.agent, installation.profile)].append(installation)
    physical_events: dict[str, list[UsageEvidence]] = defaultdict(list)
    for event in result.usage:
        for installation in by_location[(event.skill_name.casefold(), event.agent, event.profile)]:
            physical_events[_physical_key(installation)].append(event)

    output: list[InstallationSummary] = []
    confidence_order = {"UNKNOWN": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3}
    for installation in result.installations:
        all_events = physical_events[_physical_key(installation)]
        events = sorted(
            [event for event in all_events if event.agent == installation.agent and event.profile == installation.profile],
            key=lambda item: item.timestamp,
        )
        shared_events = sorted(
            [event for event in all_events if event.agent != installation.agent or event.profile != installation.profile],
            key=lambda item: item.timestamp,
        )
        all_events = sorted(all_events, key=lambda item: item.timestamp)
        last_seen = all_events[-1].timestamp if all_events else None
        shared_from = sorted({f"{event.agent}/{event.profile}" for event in shared_events})
        status = "Never observed (insufficient evidence)"
        if all_events:
            status = "Observed" if events else "Observed via shared location"
            if cutoff is not None:
                try:
                    parsed = datetime.fromisoformat(last_seen)
                except (TypeError, ValueError):
                    parsed = None
                if parsed is not None:
                    if parsed.tzinfo is None:
                        parsed = parsed.replace(tzinfo=timezone.utc)
                    if parsed < cutoff:
                        status = f"Not observed in last {days} days" + (" (shared)" if not events else "")
                    else:
                        status = "Observed recently" + (" via shared location" if not events else "")
        output.append(
            InstallationSummary(
                skill_name=installation.skill_name,
                path=installation.path,
                agent=installation.agent,
                profile=installation.profile,
                observed_calls=len(events),
                first_seen=all_events[0].timestamp if all_events else None,
                last_seen=last_seen,
                confidence=max((event.confidence for event in all_events), key=lambda value: confidence_order.get(value, 0), default="UNKNOWN"),
                status=status,
                shared_observed_calls=len(shared_events),
                shared_from=shared_from,
            )
        )
    return sorted(output, key=lambda item: (item.skill_name.casefold(), item.agent, item.profile))


def unused_summaries(
    result: ScanResult,
    days: int,
    now: datetime | None = None,
) -> list[SkillSummary]:
    if days < 0:
        raise ValueError("days must be non-negative")
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    output: list[SkillSummary] = []
    for item in summaries(result):
        if not item.last_seen:
            output.append(item)
            continue
        try:
            last_seen = datetime.fromisoformat(item.last_seen)
        except ValueError:
            output.append(item)
            continue
        if last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        if last_seen < cutoff:
            output.append(replace(item, status=f"Not observed in last {days} days"))
    return output
