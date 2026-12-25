"""Command line interface: exit-why CODE | CONTAINER [options]."""

from __future__ import annotations

import argparse
import json
import re
import sys
import textwrap
from pathlib import Path

from exit_why import __version__
from exit_why.explain import for_code, for_container, size
from exit_why.model import Report
from exit_why.system import ReadError


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="exit-why",
        description="Explain the exit code of a process, or why a container ended. Read-only: it changes nothing.",
        epilog="examples: exit-why 137 | exit-why my-container | exit-why --json my-container",
    )
    p.add_argument("target", metavar="CODE|CONTAINER", help="an exit code such as 137, or the name of a container")
    p.add_argument("--container", action="store_true", help="the target is a container, even if it looks like a number")
    p.add_argument("--engine", choices=("docker", "podman"), default="docker", help="default: docker")
    p.add_argument("--kernel-log", type=Path, metavar="FILE", help="read kernel messages from this file")
    p.add_argument("--no-kernel", action="store_true", help="do not read the kernel log")
    p.add_argument("--json", action="store_true", help="JSON output")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def render(r: Report) -> str:
    out = [f"exit-why {__version__}: {r.target}", ""]
    if c := r.container:
        out.append(f"  container     {c.name} ({c.id[:12]}), {c.status}")
    if r.meaning:
        out.append(f"  exit code     {r.code}: {r.meaning.title}")
    if c:
        out.append(f"  OOMKilled     {'true' if c.oom_killed else 'false'}")
        out.append(f"  memory limit  {size(c.memory) if c.memory else 'none'}")
        sent = [e.signal for e in r.events if e.action == "kill" and e.signal]
        if sent:
            out.append(f"  signals sent  {', '.join(sent[-6:])}  (from the event list)")
        if c.finished and not c.finished.startswith("0001"):
            out.append(f"  ended         {c.finished[:19].replace('T', ' ')} UTC")
    out.append("")
    for f in r.findings:
        head = f"{f.level.upper():<9} "
        out += textwrap.wrap(f.text, 100, initial_indent=head, subsequent_indent=" " * 10)
        out += [f"            {cmd}" for cmd in f.check]
    for n in r.notes:
        out += ["", *textwrap.wrap("Note: " + n, 100)]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    target: str = args.target
    if re.fullmatch(r"-?\d+", target) and not args.container:
        code = int(target)
        if not -64 <= code <= 255:
            parser.error("an exit code is between 0 and 255 (or -1 to -64 for a signal in Python)")
        report = for_code(code)
    else:
        try:
            log = args.kernel_log.read_text(errors="replace") if args.kernel_log else None
        except OSError as e:
            parser.error(f"cannot read {args.kernel_log}: {e.strerror}")
        try:
            report = for_container(target, args.engine, log, not args.no_kernel)
        except ReadError as e:
            print(f"exit-why: {e}", file=sys.stderr)
            return 1
    print(json.dumps(report.to_dict(), indent=2) if args.json else render(report))
    return 0
