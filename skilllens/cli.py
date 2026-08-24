from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .report import result_dict, terminal, write_csv, write_json
from .scanner import SUPPORTED_AGENTS, scan


def _common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--agent", choices=SUPPORTED_AGENTS)
    parser.add_argument("--profile")
    parser.add_argument("--redact-paths", action="store_true")
    parser.add_argument("--offline", action="store_true", help="document that the scan must not use the network")
    parser.add_argument("--no-cache", action="store_true", help="disable cache (v0.1 has no cache)")
    parser.add_argument("--home", type=Path, help=argparse.SUPPRESS)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="skilllens", description="Audit installed coding-agent skills locally.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")

    scan_parser = commands.add_parser("scan", help="inventory installed skills")
    scan_parser.add_argument("--all", action="store_true", help="scan all supported agents")
    _common(scan_parser)
    output = scan_parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true")
    output.add_argument("--csv", metavar="FILE")

    for name, help_text in (
        ("skills", "list installed skills"),
        ("profiles", "list detected profiles"),
        ("doctor", "show discovery diagnostics"),
    ):
        command = commands.add_parser(name, help=help_text)
        _common(command)

    unused = commands.add_parser("unused", help="show skills without reliable usage evidence")
    unused.add_argument("--days", type=int, default=30)
    _common(unused)

    duplicates = commands.add_parser("duplicates", help="show skills installed in multiple locations")
    _common(duplicates)

    skill = commands.add_parser("skill", help="show one skill")
    skill.add_argument("name")
    _common(skill)
    return parser


def _scan(args: argparse.Namespace):
    return scan(home=args.home, agent=args.agent, profile=args.profile)


def _color_enabled() -> bool:
    return sys.stdout.isatty() and os.environ.get("NO_COLOR") is None and os.environ.get("TERM") != "dumb"


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    if args.command == "unused" and args.days < 0:
        parser.error("--days must be non-negative")

    result = _scan(args)
    if args.command == "scan":
        if args.csv:
            write_csv(result, args.csv, redact_paths=args.redact_paths, home=args.home)
            print(f"Wrote {args.csv}")
        elif args.json:
            write_json(result, sys.stdout, redact_paths=args.redact_paths, home=args.home)
        else:
            print(terminal(result, args.redact_paths, args.home, color=_color_enabled()))
        return 0

    if args.command == "skills":
        data = result_dict(result, args.redact_paths, args.home)
        for item in data["installations"]:
            print(f"{item['skill_name']}\t{item['agent']}\t{item['profile']}\t{item['path']}")
        return 0

    if args.command == "profiles":
        data = result_dict(result, args.redact_paths, args.home)
        print("agent\tprofile\tinstalled\tobserved_calls\tobserved_skills\troot")
        roots = {(item["agent"], item["profile"]): item["root_path"] for item in data["profiles"]}
        for item in data["profile_comparison"]:
            print(
                f"{item['agent']}\t{item['profile']}\t{item['installed_skills']}\t"
                f"{item['observed_calls']}\t{item['observed_skills']}\t{roots.get((item['agent'], item['profile']), '<unknown>')}"
            )
        return 0

    if args.command == "doctor":
        data = result_dict(result, args.redact_paths, args.home)
        print(f"Detected {len(data['profiles'])} profile(s), {len(data['installations'])} skill(s).")
        for warning in data["warnings"]:
            print(f"warning: {warning}")
        return 0

    if args.command == "unused":
        data = result_dict(result, args.redact_paths, args.home, days=args.days)
        for item in data["installation_summaries"]:
            if item["status"].startswith("Not observed") or item["status"].startswith("Never observed"):
                print(
                    f"{item['skill_name']}\t{item['agent']}/{item['profile']}\t"
                    f"{item['status']}\tconfidence={item['confidence']}\t{item['path']}"
                )
        return 0

    if args.command == "duplicates":
        data = result_dict(result, args.redact_paths, args.home)
        for group in data["duplicates"]:
            print(f"{group['kind']}\t{', '.join(group['skill_names'])}\t{len(group['locations'])} locations")
        return 0

    if args.command == "skill":
        data = result_dict(result, args.redact_paths, args.home)
        matches = [item for item in data["installations"] if item["skill_name"].casefold() == args.name.casefold()]
        if not matches:
            print(f"Skill not found: {args.name}", file=sys.stderr)
            return 1
        print(json.dumps(matches, indent=2, sort_keys=True))
        return 0

    parser.error(f"unknown command: {args.command}")
    return 2
