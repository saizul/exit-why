from __future__ import annotations

import json
from typing import Any

import pytest

ID = "23a072d6bf14dc80eac4b1175f9e06e2a43079ad83f09164d3bc1392ad841973"
# Recorded on Ubuntu 24.04 with Docker 29 and cgroup v2
KERNEL = f"""\
2026-12-25T18:57:39+06:00 host kernel: tail invoked oom-killer: gfp_mask=0xcc0(GFP_KERNEL), order=0, oom_score_adj=0
2026-12-25T18:57:39+06:00 host kernel: oom-kill:constraint=CONSTRAINT_MEMCG,nodemask=(null),cpuset=docker-{ID}.scope,mems_allowed=0,oom_memcg=/system.slice/docker-{ID}.scope,task_memcg=/system.slice/docker-{ID}.scope,task=tail,pid=3154300,uid=0
2026-12-25T18:57:39+06:00 host kernel: Memory cgroup out of memory: Killed process 3154300 (tail) total-vm:25800kB, anon-rss:24064kB, file-rss:768kB, shmem-rss:0kB, UID:0 pgtables:100kB oom_score_adj:0
"""


class Machine:
    """Answers docker, journalctl and dmesg from memory and remembers the commands."""

    def __init__(self) -> None:
        self.state: dict[str, Any] = {
            "Status": "exited",
            "ExitCode": 0,
            "OOMKilled": False,
            "Error": "",
            "StartedAt": "2026-12-25T12:57:38.123456789Z",
            "FinishedAt": "2026-12-25T12:57:39.987654321Z",
        }
        self.host: dict[str, Any] = {"Memory": 0, "MemorySwap": 0, "RestartPolicy": {"Name": "no"}}
        self.restarts = 0
        self.events: list[tuple[str, dict[str, str]]] = []
        self.kernel: str | None = "2026-12-25T10:00:00+06:00 host kernel: Linux version 6.8.0\n"
        self.error: tuple[int, str, str] | None = None
        self.commands: list[list[str]] = []

    def __call__(self, cmd: list[str]) -> tuple[int, str, str]:
        self.commands.append(cmd)
        if cmd[0] == "journalctl":
            return (0, "-- No entries --\n", "") if self.kernel is None else (0, self.kernel, "")
        if cmd[0] == "dmesg":
            return 1, "", "dmesg: read kernel buffer failed: Operation not permitted"
        if self.error:
            return self.error
        if cmd[1] == "events":
            lines = [
                json.dumps({"Action": a, "Actor": {"ID": ID, "Attributes": attrs}, "timeNano": 1000 + i})
                for i, (a, attrs) in enumerate(self.events)
            ]
            return 0, "\n".join(lines), ""
        doc = {
            "Id": ID,
            "Name": "/web",
            "State": self.state,
            "HostConfig": self.host,
            "Config": {"StopSignal": None},
            "RestartCount": self.restarts,
        }
        return 0, json.dumps([doc]), ""


@pytest.fixture
def machine() -> Machine:
    return Machine()
