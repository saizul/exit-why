from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

PROVEN = "proven"  # a record says so
LIKELY = "likely"  # the usual reason, but no record of it was found
POSSIBLE = "possible"  # one of several reasons


@dataclass
class Finding:
    level: str
    kind: str
    text: str
    check: list[str] = field(default_factory=list)


@dataclass
class Meaning:
    """What a bare number says, without any other knowledge."""

    code: int
    title: str
    signal: int = 0
    signal_name: str = ""


@dataclass
class Container:
    name: str
    id: str
    status: str
    exit_code: int
    oom_killed: bool = False
    error: str = ""
    started: str = ""
    finished: str = ""
    memory: int = 0  # limit in bytes, 0 = none
    memory_swap: int = 0  # memory + swap, -1 = unlimited swap, 0 = not set
    restarts: int = 0
    restart_policy: str = ""
    stop_signal: str = "SIGTERM"
    stop_timeout: int = 10


@dataclass
class Event:
    time: int  # nanoseconds
    action: str  # kill, oom, die, stop, ...
    signal: str = ""
    exit_code: int | None = None


@dataclass
class OomLine:
    """One 'Killed process' message of the kernel."""

    process: str
    pid: int
    rss_kb: int = 0
    scope: str = ""  # limit (a cgroup reached its limit), host (the whole machine) or empty
    cgroup: str = ""
    time: str = ""  # only if the log has full dates


@dataclass
class Report:
    target: str
    code: int | None = None
    meaning: Meaning | None = None
    container: Container | None = None
    events: list[Event] = field(default_factory=list)
    kernel: str = ""  # read, unreadable, skipped
    oom_lines: list[OomLine] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
