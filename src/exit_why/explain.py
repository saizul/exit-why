"""Put the records together and say how sure each statement is."""

from __future__ import annotations

from exit_why import codes, system
from exit_why.model import LIKELY, POSSIBLE, PROVEN, Container, Event, Finding, Report

KILL = ("9", "SIGKILL", "KILL")
CREATED_ONLY = "The program in the container never started. "


def size(n: int) -> str:
    for unit, step in (("GiB", 1 << 30), ("MiB", 1 << 20), ("KiB", 1 << 10)):
        if n >= step:
            return f"{n / step:.4g} {unit}"
    return f"{n} bytes"


def for_code(code: int) -> Report:
    r = Report(str(code), code, codes.meaning(code))
    assert r.meaning is not None
    r.findings = codes.by_number(r.meaning)
    r.notes.append(
        "A number alone proves nothing: a program may end with any code. For a container, give its name instead."
    )
    return r


def for_container(
    name: str, engine: str = "docker", log: str | None = None, kernel: bool = True, run: system.Run = system.run
) -> Report:
    c = system.container(name, engine, run)
    r = Report(name, c.exit_code, container=c)
    r.events = system.events(c, engine, run)
    if log is None and kernel:
        log = system.kernel_log(run)
        r.kernel = "unreadable" if log is None else "read"
    else:
        r.kernel = "read" if log is not None else "skipped"
    r.oom_lines = [o for o in system.parse_oom(log or "") if c.id in o.cgroup and system.in_last_run(o, c)]

    alive = c.status in ("running", "paused")
    if alive or c.status in ("created", "restarting"):
        died = [e.exit_code for e in r.events if e.action == "die" and e.exit_code is not None]
        if alive and (c.oom_killed or r.oom_lines):
            _oom(r, c, engine, None)
        if alive and not died:
            r.code = None
            r.findings.append(
                Finding(PROVEN, "running", "The container is running, and Docker has no record of an earlier end.")
            )
            _restarts(r, c, engine)
            return r
        if died:
            r.code = died[-1]
            if alive:
                r.notes.append("The container is running again. The code belongs to its last end.")
    assert r.code is not None
    r.meaning = codes.meaning(r.code)
    if c.status == "created" and not c.error and r.code == 0:
        r.code = r.meaning = None
        r.findings.append(Finding(PROVEN, "not-started", "The container was created but never started."))
        return r
    _explain(r, c, engine)
    _restarts(r, c, engine)
    return r


def _last_run(events: list[Event]) -> list[Event]:
    """The events before the last end, back to the start before it."""
    ends = [i for i, e in enumerate(events) if e.action == "die"]
    if not ends:
        return events
    starts = [i for i in range(ends[-1]) if events[i].action == "start"]
    # the oom event can arrive just after die
    tail = next((i for i in range(ends[-1], len(events)) if events[i].action == "start"), len(events))
    return events[starts[-1] if starts else 0 : tail]


def _explain(r: Report, c: Container, engine: str) -> None:
    assert r.meaning is not None
    add = r.findings.append
    if c.error:
        add(Finding(PROVEN, "engine-error", CREATED_ONLY + f"Message: {c.error}"))
        if r.code in (126, 127):
            r.findings += codes.by_number(r.meaning)
        return
    seen = _last_run(r.events)
    signals = [e.signal for e in seen if e.action == "kill" and e.signal]
    killed = r.meaning.signal == 9
    # State.OOMKilled belongs to the current run, so it says nothing about an earlier one
    oom = (c.oom_killed and c.status not in ("running", "paused")) or any(e.action == "oom" for e in seen)
    oom = oom or (bool(r.oom_lines) and c.status != "running")
    if oom:
        _oom(r, c, engine, killed)
    if killed and signals and any(s in KILL for s in signals):
        if any(s not in KILL for s in signals):
            text = (
                f"{engine} was asked to stop the container. It sent the stop signal, the program was still there "
                f"after the waiting time, and {engine} used SIGKILL."
            )
            steps = [
                'CMD ["node", "server.js"]   # exec form, so the signal reaches your program and not a shell',
                f"{engine} run --init ...   # a small init process passes signals on",
                f"{engine} stop -t 30 {c.name}   # more time, if the program needs it to finish its work",
            ]
            add(Finding(PROVEN, "stop-timeout", text, steps))
        else:
            add(Finding(PROVEN, "kill", f"SIGKILL was sent through {engine}, for example with {engine} kill."))
        return
    if oom and (killed or not signals):
        return
    if killed:
        r.findings += _unknown_kill(r, c, engine)
    elif r.meaning.signal and any(codes_match(s, r.meaning.signal) for s in signals):
        add(
            Finding(
                PROVEN,
                "stopped",
                f"The signal {r.meaning.signal_name} was sent through {engine}, for example by {engine} stop or an "
                "update of the container. This is a normal end.",
            )
        )
    else:
        found = codes.by_number(r.meaning)
        if r.code not in (0, None):
            found[0].check = [*found[0].check, f"{engine} logs --tail 50 {c.name}"]
        r.findings += found


def codes_match(sent: str, number: int) -> bool:
    return sent in (str(number), codes.SIGNALS.get(number, ("",))[0])


def _oom(r: Report, c: Container, engine: str, killed: bool | None) -> None:
    """killed: was the main process the victim? None: it is still running."""
    host = bool(r.oom_lines) and all(o.scope == "host" for o in r.oom_lines)
    text = "The kernel killed a process in this container because memory ran out."
    if r.oom_lines:
        o = r.oom_lines[-1]
        text += f" It was {o.process}" + (f", which used {size(o.rss_kb * 1024)}." if o.rss_kb else ".")
        if not c.oom_killed:
            text += f" The kernel log says so. {engine} missed it: OOMKilled is false."
    if host:
        text += " The whole machine was out of memory, not only this container."
        steps = ["free -h", f"{engine} stats --no-stream   # who uses the memory?"]
    elif c.memory:
        text += f" The limit of the container is {size(c.memory)}"
        text += f", and {size(c.memory_swap - c.memory)} of swap." if c.memory_swap > c.memory else "."
        steps = [
            f"{engine} stats --no-stream",
            f"{engine} update --memory 1g --memory-swap 1g {c.name}   # your own value, after you know why",
        ]
    else:
        text += " The container has no memory limit of its own, so a parent limit or the machine was full."
        steps = ["free -h", f"{engine} stats --no-stream   # who uses the memory?"]
    r.findings.append(Finding(PROVEN, "oom", text, steps))
    if killed is False:
        r.findings.append(
            Finding(
                LIKELY,
                "oom-child",
                f"The main process was not the victim: it ended later with {r.code}. Probably a child process was "
                "killed, and the main process gave up or went on without it.",
            )
        )


def _unknown_kill(r: Report, c: Container, engine: str) -> list[Finding]:
    look = ["sudo dmesg -T | grep -i 'killed process'", "sudo journalctl -k | grep -i 'killed process'"]
    kill = Finding(
        LIKELY,
        "kill",
        "Something sent SIGKILL: a stop that took too long, kill -9 on the host, or a process inside. "
        f"{engine} keeps only its last 256 events, and there is none about this signal.",
    )
    if r.kernel == "read":
        text = f"Neither {engine} nor the kernel log since the last boot has a record that memory ran out."
        own = Finding(POSSIBLE, "program", "The program or its shell ended with 137 on its own, without any signal.")
        return [Finding(PROVEN, "no-oom-record", text), kill, own]
    text = (
        f"The kernel ran out of memory and killed the process. OOMKilled is false, but {engine} can miss this when a "
        "container ends very fast. Only the kernel log can settle it, and it was not read."
    )
    oom = Finding(POSSIBLE, "oom", text, look)
    if c.memory:
        oom.level, kill.level = LIKELY, POSSIBLE
        return [oom, kill]
    return [kill, oom]


def _restarts(r: Report, c: Container, engine: str) -> None:
    if c.restarts:
        r.notes.append(
            f"{engine} has restarted this container {c.restarts} times (policy: {c.restart_policy or 'none'})."
        )
    if r.kernel == "unreadable" and not any(f.level == PROVEN for f in r.findings):
        r.notes.append("The kernel log could not be read. Run the tool with sudo to include it.")
