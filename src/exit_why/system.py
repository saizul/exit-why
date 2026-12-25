"""Read what Docker and the kernel recorded. Only read commands are used."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from exit_why.model import Container, Event, OomLine

Run = Callable[[list[str]], tuple[int, str, str]]


class ReadError(Exception):
    """The container could not be read. The text is for the user."""


def run(cmd: list[str]) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=20, check=False)
    except FileNotFoundError:
        return 127, "", f"{cmd[0]}: command not found"
    except (OSError, subprocess.TimeoutExpired) as e:
        return 126, "", f"{cmd[0]}: {type(e).__name__}"
    return p.returncode, p.stdout, p.stderr


def container(name: str, engine: str, run: Run = run) -> Container:
    code, out, err = run([engine, "container", "inspect", "--", name])
    if code:
        text = (err.strip().splitlines() or ["no answer"])[-1]
        low = text.lower()
        if code == 127:
            raise ReadError(f"{engine} is not installed here. Give the exit code as a number instead.")
        if "no such container" in low:
            raise ReadError(
                f"there is no container '{name}'. '{engine} ps -a' lists all of them; one started with --rm is gone."
            )
        if "permission denied" in low:
            raise ReadError(f"no permission to talk to {engine}. Try it with sudo.")
        raise ReadError(text)
    try:
        return parse_container(json.loads(out)[0])
    except (ValueError, LookupError, AttributeError, TypeError) as e:
        raise ReadError(f"{engine} gave an answer that this tool does not understand") from e


def parse_container(d: dict[str, Any]) -> Container:
    state, host, config = d["State"], d.get("HostConfig") or {}, d.get("Config") or {}
    policy = host.get("RestartPolicy") or {}
    timeout = config.get("StopTimeout")
    signal = config.get("StopSignal") or "SIGTERM"
    return Container(
        name=str(d.get("Name", "")).lstrip("/"),
        id=str(d["Id"]),
        status=str(state.get("Status", "")),
        exit_code=int(state["ExitCode"]),
        oom_killed=bool(state.get("OOMKilled")),
        error=str(state.get("Error") or ""),
        started=str(state.get("StartedAt") or ""),
        finished=str(state.get("FinishedAt") or ""),
        memory=int(host.get("Memory") or 0),
        memory_swap=int(host.get("MemorySwap") or 0),
        restarts=int(d.get("RestartCount") or 0),
        restart_policy=str(policy.get("Name") or ""),
        stop_signal=signal if isinstance(signal, str) else "SIGTERM",
        stop_timeout=10 if timeout is None else int(timeout),
    )


STAMP = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:[.,]\d+)?(?:Z|([+-]\d\d):?(\d\d))?")


def moment(text: str) -> datetime | None:
    """Docker writes nanoseconds, Python reads microseconds."""
    m = STAMP.match(text)
    if not m or text.startswith("0001"):
        return None
    zone = f"{m[2]}:{m[3]}" if m[2] else "+00:00"
    return datetime.fromisoformat(m[1] + zone)


def events(c: Container, engine: str, run: Run = run, now: datetime | None = None) -> list[Event]:
    """Docker keeps the last 256 events only, so an empty list proves nothing."""
    now = now or datetime.now(timezone.utc)
    end = moment(c.finished)
    if c.status in ("running", "restarting", "paused") or end is None:
        since, until = now - timedelta(days=1), now
    else:
        start = moment(c.started) or end
        since, until = max(start, end - timedelta(days=1)), min(end + timedelta(seconds=5), now)
    cmd = [engine, "events", "--since", str(int(since.timestamp())), "--until", str(int(until.timestamp()) + 1)]
    code, out, _ = run([*cmd, "--filter", f"container={c.id}", "--format", "{{json .}}"])
    return parse_events(out) if code == 0 else []


def parse_events(text: str) -> list[Event]:
    found = []
    for line in text.splitlines():
        try:
            d = json.loads(line)
            action = str(d.get("Action") or d.get("Status") or d.get("status") or "")
            a = (d.get("Actor") or {}).get("Attributes") or d.get("Attributes") or {}
            if action not in ("kill", "oom", "die", "died", "stop", "start", "restart"):
                continue
            code = a.get("exitCode", a.get("containerExitCode", d.get("ContainerExitCode")))
            found.append(
                Event(
                    int(d.get("timeNano") or 0),
                    "die" if action == "died" else action,
                    str(a.get("signal", "")),
                    int(code) if code is not None else None,
                )
            )
        except (ValueError, AttributeError, TypeError):
            continue
    return found


# "Killed process 4242 (python3) total-vm:81920kB, anon-rss:65000kB, ..."
KILLED = re.compile(r"Killed process (\d+) \((.*?)\)(?:.*?anon-rss:(\d+)kB)?")
# "oom-kill:constraint=CONSTRAINT_MEMCG,...,task_memcg=/system.slice/docker-<id>.scope,task=python3,pid=4242,uid=0"
DETAIL = re.compile(r"oom-kill:constraint=(\w+).*?task_memcg=([^,\s]*).*?,pid=(\d+)")
SCOPES = {"CONSTRAINT_MEMCG": "limit", "CONSTRAINT_NONE": "host"}


def kernel_log(run: Run = run) -> str | None:
    """The kernel messages since the last boot, or None if this user may not read them."""
    code, out, _ = run(["journalctl", "-k", "--no-pager", "-o", "short-iso", "-n", "20000"])
    if code == 0 and "kernel:" in out:
        return out
    code, out, _ = run(["dmesg"])
    return out if code == 0 and out.strip() else None


def in_last_run(line: OomLine, c: Container) -> bool:
    """A container keeps its id when it is restarted, so an old line may belong to an earlier run."""
    when, start = moment(line.time), moment(c.started)
    return when is None or start is None or c.status == "restarting" or when >= start


def parse_oom(text: str) -> list[OomLine]:
    details: dict[int, tuple[str, str]] = {}
    found = []
    for line in text.splitlines():
        if d := DETAIL.search(line):
            details[int(d[3])] = (SCOPES.get(d[1], ""), d[2])
        elif k := KILLED.search(line):
            pid = int(k[1])
            scope, cgroup = details.pop(pid, ("", ""))
            if not scope and "Memory cgroup out of memory" in line:
                scope = "limit"
            stamp = STAMP.match(line)
            found.append(OomLine(k[2], pid, int(k[3] or 0), scope, cgroup, stamp[0] if stamp else ""))
    return found
