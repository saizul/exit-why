from __future__ import annotations

import pytest

from conftest import ID, KERNEL, Machine
from exit_why import system


def test_parses_a_real_oom_message() -> None:
    (o,) = system.parse_oom(KERNEL)
    assert (o.process, o.pid, o.rss_kb, o.scope) == ("tail", 3154300, 24064, "limit")
    assert ID in o.cgroup


def test_host_out_of_memory() -> None:
    text = (
        "[ 10.1] oom-kill:constraint=CONSTRAINT_NONE,nodemask=(null),task_memcg=/x/docker-abc.scope,task=java,pid=7,uid=0\n"
        "[ 10.2] Out of memory: Killed process 7 (java) total-vm:1kB, anon-rss:5kB, file-rss:0kB\n"
    )
    (o,) = system.parse_oom(text)
    assert (o.scope, o.time) == ("host", "")


def test_old_kernel_line_without_details() -> None:
    (o,) = system.parse_oom("Memory cgroup out of memory: Killed process 9 (my app)\n")
    assert (o.process, o.scope, o.cgroup) == ("my app", "limit", "")


@pytest.mark.parametrize("text", ["", "0001-01-01T00:00:00Z", "yesterday"])
def test_no_moment(text: str) -> None:
    assert system.moment(text) is None


def test_moments_in_different_zones_are_equal() -> None:
    a = system.moment("2026-12-25T12:57:39.987654321Z")
    assert a == system.moment("2026-12-25T18:57:39+06:00") == system.moment("2026-12-25T18:57:39+0600")


def test_events_ignore_noise() -> None:
    text = 'garbage\n[]\n{"Action":"exec_start: sh"}\n{"Action":"die","Actor":{"Attributes":{"exitCode":"137"}}}\n'
    (e,) = system.parse_events(text)
    assert (e.action, e.exit_code) == ("die", 137)


def test_podman_event() -> None:
    (e,) = system.parse_events('{"ContainerExitCode":3,"Status":"died","Name":"web"}')
    assert (e.action, e.exit_code) == ("die", 3)


@pytest.mark.parametrize(
    ("answer", "text"),
    [
        ((1, "", "Error response from daemon: No such container: web"), "no container"),
        ((1, "", "permission denied while trying to connect to the Docker daemon socket"), "sudo"),
        ((127, "", ""), "not installed"),
        ((1, "", ""), "no answer"),
        ((0, "[]", ""), "does not understand"),
        ((0, "not json", ""), "does not understand"),
    ],
)
def test_read_errors(machine: Machine, answer: tuple[int, str, str], text: str) -> None:
    machine.error = answer
    with pytest.raises(system.ReadError, match=text):
        system.container("web", "docker", machine)


def test_run_missing_program() -> None:
    assert system.run(["no-such-program-here"])[0] == 127
