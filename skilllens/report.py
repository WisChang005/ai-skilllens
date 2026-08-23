from __future__ import annotations

import csv
import json
import os
from collections import Counter
from pathlib import Path
from typing import TextIO

from .models import ScanResult
from .scanner import duplicate_groups, installation_summaries, summaries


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
    try:
        return warning.replace(str(home.resolve()), "~")
    except OSError:
        return warning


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
                "metadata": item.metadata,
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
    for item in result.installations:
        key = (item.agent, item.profile)
        installed[key] = installed.get(key, 0) + 1
    for item in result.usage:
        key = (item.agent, item.profile)
        calls[key] = calls.get(key, 0) + 1
        observed.setdefault(key, set()).add(item.skill_name.casefold())
    return [
        {
            "agent": agent,
            "profile": profile,
            "installed_skills": installed[(agent, profile)],
            "observed_calls": calls.get((agent, profile), 0),
            "observed_skills": len(observed.get((agent, profile), set())),
        }
        for agent, profile in sorted(installed)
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
        by_key = {
            (item["skill_name"].casefold(), item["agent"], item["profile"], item["path"]): item
            for item in data["installation_summaries"]
        }
        for item in data["installations"]:
            summary = by_key[(item["skill_name"].casefold(), item["agent"], item["profile"], item["path"])]
            writer.writerow({
                "skill_name": item["skill_name"],
                "agent": item["agent"],
                "profile": item["profile"],
                "version": item["version"] or "",
                "content_hash": item["content_hash"] or "",
                "path": item["path"],
                "observed_calls": summary["observed_calls"],
                "confidence": summary["confidence"],
                "status": summary["status"],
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
