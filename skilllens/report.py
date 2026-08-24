from __future__ import annotations

import csv
import json
import os
import re
from pathlib import Path
from textwrap import wrap
from typing import TextIO

from .models import ScanResult
from .scanner import duplicate_groups, installation_summaries, shared_groups, summaries

_ABSOLUTE_PATH_RE = re.compile(r"(?<![\w])(?:[A-Za-z]:[\\/][^\s'\"]+|/(?:[^\s'\"]+))")
_RESET = "\033[0m"


def _style(text: str, code: str, enabled: bool) -> str:
    return f"\033[{code}m{text}{_RESET}" if enabled else text


def _display_path(path: str, redact: bool, home: Path) -> str:
    if not redact:
        return path
    try:
        return "~/" + Path(path).resolve().relative_to(home.resolve()).as_posix()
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
        return "~/" + relative.as_posix() + suffix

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
        "shared": [
            {
                **group,
                "locations": [
                    f"{agent_profile}:{_display_path(path, redact_paths, home_path)}"
                    for location in group["locations"]
                    for agent_profile, path in [location.split(":", 1)]
                ],
            }
            for group in shared_groups(result)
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
            fieldnames=("skill_name", "agent", "profile", "version", "content_hash", "path", "observed_calls", "shared_observed_calls", "shared_from", "confidence", "status"),
        )
        writer.writeheader()
        days = kwargs.get("days")
        raw_summaries = installation_summaries(result, days=days if isinstance(days, int) else None)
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
                "shared_observed_calls": summary.shared_observed_calls,
                "shared_from": ",".join(summary.shared_from),
                "confidence": summary.confidence,
                "status": summary.status,
            })


def _table(headers: tuple[str, ...], rows: list[tuple[object, ...]], color: bool = False) -> str:
    values = [headers, *rows]
    widths = [max(len(str(row[index])) for row in values) for index in range(len(headers))]

    def border(left: str, junction: str, right: str, fill: str = "─") -> str:
        return left + junction.join(fill * (width + 2) for width in widths) + right

    def row(values: tuple[object, ...], header: bool = False) -> str:
        cells = [str(value).ljust(widths[index]) for index, value in enumerate(values)]
        if header:
            cells = [_style(cell, "1;37", color) for cell in cells]
        return "│ " + " │ ".join(cells) + " │"

    return "\n".join([
        border("┌", "┬", "┐"),
        row(headers, header=True),
        border("├", "┼", "┤"),
        *(row(tuple(item)) for item in rows),
        border("└", "┴", "┘"),
    ])


def terminal(
    result: ScanResult,
    redact_paths: bool = False,
    home: str | os.PathLike[str] | None = None,
    color: bool = False,
) -> str:
    data = result_dict(result, redact_paths, home)
    summaries = data["summaries"]
    observed = sorted(
        (item for item in summaries if item["observed_calls"]),
        key=lambda item: (-item["observed_calls"], item["skill_name"].casefold()),
    )
    unobserved = sorted(
        (item["skill_name"] for item in summaries if not item["observed_calls"]),
        key=str.casefold,
    )
    lines = [
        _style("╭──────────────────────────────────────────────────────────╮", "36", color),
        _style("│ 🔎 SkillLens · local scan                                │", "1;36", color),
        _style("╰──────────────────────────────────────────────────────────╯", "36", color),
        "",
        _style("📊 SUMMARY", "1;36", color),
        _table(
            ("Metric", "Value"),
            [
                ("Profiles", len(data["profiles"])),
                ("Installed records", len(data["installations"])),
                ("Unique skills", len(summaries)),
                ("Observed calls", len(data["usage"])),
                ("Observed skills", len(observed)),
                ("Shared locations", len(data["shared"])),
                ("Duplicates", len(data["duplicates"])),
                ("Warnings", len(data["warnings"])),
            ], color,
        ),
    ]

    profiles = data["profile_comparison"]
    lines.extend(["", _style("👥 PROFILES", "1;34", color)])
    if profiles:
        lines.append(_table(
            ("Agent", "Profile", "Skills", "Calls", "Observed"),
            [
                (item["agent"], item["profile"], item["installed_skills"], item["observed_calls"], item["observed_skills"])
                for item in profiles
            ], color,
        ))
    else:
        lines.append(_style("  No supported profiles detected.", "2", color))

    lines.extend(["", _style("🏆 TOP OBSERVED SKILLS", "1;32", color)])
    if observed:
        lines.append(_table(
            ("#", "Skill", "Calls", "Confidence"),
            [
                (index, item["skill_name"], item["observed_calls"], item["confidence"])
                for index, item in enumerate(observed[:10], 1)
            ], color,
        ))
        if len(observed) > 10:
            lines.append(f"  + {len(observed) - 10} more observed skill(s)")
    else:
        lines.append(_style("  No defensible usage evidence observed.", "2", color))

    lines.extend(["", _style("💤 UNOBSERVED", "1;33", color)])
    if unobserved:
        lines.append(f"  {len(unobserved)} skill(s) have no defensible usage evidence.")
        for chunk in wrap(", ".join(unobserved[:12]), width=88):
            lines.append(f"  {chunk}")
        if len(unobserved) > 12:
            lines.append(f"  + {len(unobserved) - 12} more")
    else:
        lines.append(_style("  ✓ Every installed skill has observed evidence.", "32", color))

    if data["shared"]:
        lines.extend(["", _style("🔗 SHARED LOCATIONS", "1;36", color)])
        lines.append(_table(
            ("Skills", "Locations"),
            [
                (", ".join(group["skill_names"]), len(group["locations"]))
                for group in data["shared"][:8]
            ], color,
        ))
        if len(data["shared"]) > 8:
            lines.append(f"  + {len(data['shared']) - 8} more shared location(s)")

    if data["duplicates"]:
        lines.extend(["", _style("⚠️  DUPLICATES", "1;33", color)])
        lines.append(_table(
            ("Kind", "Skills", "Locations"),
            [
                (group["kind"], ", ".join(group["skill_names"]), len(group["locations"]))
                for group in data["duplicates"][:8]
            ], color,
        ))
        if len(data["duplicates"]) > 8:
            lines.append(f"  + {len(data['duplicates']) - 8} more duplicate group(s)")

    lines.extend(["", _style("🩺 DIAGNOSTICS", "1;35", color)])
    if data["warnings"]:
        lines.extend(_style(f"  ! {warning}", "31", color) for warning in data["warnings"])
    else:
        lines.append(_style("  ✓ No warnings", "32", color))
    return "\n".join(lines)
