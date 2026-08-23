from __future__ import annotations

import csv
import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import TextIO

from .models import ScanResult
from .scanner import duplicate_groups, installation_summaries, summaries

_ABSOLUTE_PATH_RE = re.compile(r"(?<![\w])/(?:[^\s'\"]+)")


def _display_path(path: str, redact: bool, home: Path) -> str:
    if not redact:
        return path
    try:
        return "~/" + str(Path(path).resolve().relative_to(home.resolve()))
    except (OSError, ValueError):
        return "<redacted>"


def _display_warning(warning: str, redact: bool, home: Path) -> str:
    if not redact:
        return warning

    home_resolved = home.resolve()

    def replace_path(match: re.Match[str]) -> str:
        token = match.group(0)
        suffix = ""
        while token and token[-1] in ".,;)]:":
            suffix = token[-1] + suffix
            token = token[:-1]
        try:
            resolved = Path(token).resolve()
            relative = resolved.relative_to(home_resolved)
        except (OSError, ValueError):
            return "<redacted>" + suffix
        return "~/" + str(relative) + suffix

    return _ABSOLUTE_PATH_RE.sub(replace_path, warning)


def _display_metadata(metadata: dict[str, object], redact: bool, home: Path) -> dict[str, object]:
    if not redact:
        return metadata
    return {
        key: _display_warning(value, True, home) if isinstance(value, str) else value
        for key, value in metadata.items()
    }


def result_dict(
    result: ScanResult,
    redact_paths: bool = False,
    home: str | os.PathLike[str] | None = None,
    days: int | None = None,
) -> dict:
    home_path = Path(home or os.environ.get("HOME", Path.home())).expanduser()
    return {
        "version": "0.1.0",
        "profiles": [
            {
                "agent": item.agent,
                "profile": item.profile,
                "root_path": _display_path(item.root_path, redact_paths, home_path),
                "detected_version": item.detected_version,
                "platform": item.platform,
            }
            for item in result.profiles
        ],
        "installations": [
            {
                "skill_name": item.skill_name,
                "path": _display_path(item.path, redact_paths, home_path),
                "agent": item.agent,
                "profile": item.profile,
                "version": item.version,
                "content_hash": item.content_hash,
                "metadata": _display_metadata(item.metadata, redact_paths, home_path),
            }
            for item in result.installations
        ],
        "usage": [
            {**item.__dict__, "source": _display_path(item.source, redact_paths, home_path)}
            for item in result.usage
        ],
        "summaries": [
            {
                **item.__dict__,
                "duplicate_locations": [
                    f"{agent_profile}:{_display_path(path, redact_paths, home_path)}"
                    for location in item.duplicate_locations
                    for agent_profile, path in [location.split(":", 1)]
                ],
            }
            for item in summaries(result)
        ],
        "installation_summaries": [
            {**item.__dict__, "path": _display_path(item.path, redact_paths, home_path)}
            for item in installation_summaries(result, days=days)
        ],
        "profile_comparison": _profile_comparison(result),
        "duplicates": [
            {
                **group,
                "locations": [
                    f"{agent_profile}:{_display_path(path, redact_paths, home_path)}"
                    for location in group["locations"]
                    for agent_profile, path in [location.split(":", 1)]
                ],
            }
            for group in duplicate_groups(result)
        ],
        "warnings": [_display_warning(warning, redact_paths, home_path) for warning in result.warnings],
    }


def _profile_comparison(result: ScanResult) -> list[dict[str, object]]:
    installed: dict[tuple[str, str], int] = {}
    calls: dict[tuple[str, str], int] = {}
    observed: dict[tuple[str, str], set[str]] = {}
    keys = {(item.agent, item.profile) for item in result.profiles}
    for item in result.installations:
        key = (item.agent, item.profile)
        keys.add(key)
        installed[key] = installed.get(key, 0) + 1
    for item in result.usage:
        key = (item.agent, item.profile)
        keys.add(key)
        calls[key] = calls.get(key, 0) + 1
        observed.setdefault(key, set()).add(item.skill_name.casefold())
    return [
        {
            "agent": agent,
            "profile": profile,
            "installed_skills": installed.get((agent, profile), 0),
            "observed_calls": calls.get((agent, profile), 0),
            "observed_skills": len(observed.get((agent, profile), set())),
        }
        for agent, profile in sorted(keys)
    ]


def write_json(result: ScanResult, stream: TextIO, **kwargs: object) -> None:
    json.dump(result_dict(result, **kwargs), stream, indent=2, sort_keys=True)
    stream.write("\n")


def write_csv(result: ScanResult, destination: str | os.PathLike[str], **kwargs: object) -> None:
    data = result_dict(result, **kwargs)
    with Path(destination).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=("skill_name", "agent", "profile", "version", "content_hash", "path", "observed_calls", "confidence", "status"),
        )
        writer.writeheader()
        raw_summaries = installation_summaries(result)
        by_key = {
            (item.skill_name.casefold(), item.agent, item.profile, item.path): item
            for item in raw_summaries
        }
        for raw_item, item in zip(result.installations, data["installations"]):
            summary = by_key[(raw_item.skill_name.casefold(), raw_item.agent, raw_item.profile, raw_item.path)]
            writer.writerow({
                "skill_name": item["skill_name"],
                "agent": item["agent"],
                "profile": item["profile"],
                "version": item["version"] or "",
                "content_hash": item["content_hash"] or "",
                "path": item["path"],
                "observed_calls": summary.observed_calls,
                "confidence": summary.confidence,
                "status": summary.status,
            })


def terminal(result: ScanResult, redact_paths: bool = False, home: str | os.PathLike[str] | None = None) -> str:
    data = result_dict(result, redact_paths, home)
    profile_counts = Counter(f"{item['agent']}/{item['profile']}" for item in data["installations"])
    lines = [
        "SkillLens scan",
        f"Profiles: {len(data['profiles'])} | Skills: {len(data['installations'])} | Usage evidence: {len(data['usage'])} | Warnings: {len(data['warnings'])}",
        "",
        "Inventory",
    ]
    if profile_counts:
        lines.extend(f"  {key}: {value} skill(s)" for key, value in sorted(profile_counts.items()))
    else:
        lines.append("  No supported agent profiles detected.")
    if data["summaries"]:
        ranked = sorted(data["summaries"], key=lambda item: (-item["observed_calls"], item["skill_name"].casefold()))
        lines.extend([
            "",
            "Skills (ranked by observed calls)",
            *[
                f"  {item['skill_name']} - {item['observed_calls']} call(s) - {item['status']} [{item['confidence']}]"
                for item in ranked
            ],
        ])
    if data["warnings"]:
        lines.extend(["", "Diagnostics", *[f"  {warning}" for warning in data["warnings"]]])
    return "\n".join(lines)
