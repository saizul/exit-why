from __future__ import annotations

from conftest import KERNEL, Machine
from exit_why.explain import for_container, size
from exit_why.model import Report

LIMIT = {"Memory": 24 << 20, "MemorySwap": 24 << 20}


def kinds(r: Report) -> list[str]:
    return [f"{f.kind}:{f.level}" for f in r.findings]


def test_oom_recorded_by_docker(machine: Machine) -> None:
    machine.state |= {"ExitCode": 137, "OOMKilled": True}
    machine.host |= LIMIT
    r = for_container("web", run=machine)
    assert kinds(r) == ["oom:proven"]
    assert "24 MiB" in r.findings[0].text


def test_oom_that_docker_missed(machine: Machine) -> None:
    machine.state |= {"ExitCode": 137}
    machine.kernel = KERNEL
    r = for_container("web", run=machine)
    assert kinds(r) == ["oom:proven"]
    assert "missed it" in r.findings[0].text


def test_kernel_line_of_an_earlier_run(machine: Machine) -> None:
    machine.state |= {
        "ExitCode": 137,
        "StartedAt": "2026-12-25T13:00:00Z",
        "FinishedAt": "2026-12-25T13:10:00Z",
    }
    machine.kernel = KERNEL
    assert "oom:proven" not in kinds(for_container("web", run=machine))


def test_kernel_line_of_another_container(machine: Machine) -> None:
    machine.state |= {"ExitCode": 137}
    machine.kernel = KERNEL.replace("23a072d6bf14", "aaaaaaaaaaaa")
    assert kinds(for_container("web", run=machine)) == ["no-oom-record:proven", "kill:likely", "program:possible"]


def test_unreadable_kernel_log(machine: Machine) -> None:
    machine.state |= {"ExitCode": 137}
    machine.kernel = None
    r = for_container("web", run=machine)
    assert kinds(r) == ["kill:likely", "oom:possible"]
    assert any("sudo" in n for n in r.notes)
    machine.host |= LIMIT
    assert kinds(for_container("web", run=machine)) == ["oom:likely", "kill:possible"]


def test_child_was_the_victim(machine: Machine) -> None:
    machine.state |= {"ExitCode": 1, "OOMKilled": True}
    assert kinds(for_container("web", run=machine)) == ["oom:proven", "oom-child:likely"]


def test_docker_stop_that_took_too_long(machine: Machine) -> None:
    machine.state |= {"ExitCode": 137}
    machine.events = [("kill", {"signal": "15"}), ("kill", {"signal": "9"}), ("die", {"exitCode": "137"})]
    assert kinds(for_container("web", run=machine)) == ["stop-timeout:proven"]


def test_docker_kill(machine: Machine) -> None:
    machine.state |= {"ExitCode": 137}
    machine.events = [("kill", {"signal": "9"}), ("die", {"exitCode": "137"})]
    assert kinds(for_container("web", run=machine)) == ["kill:proven"]


def test_signals_of_an_earlier_run_do_not_count(machine: Machine) -> None:
    machine.state |= {"ExitCode": 137}
    machine.events = [
        ("start", {}),
        ("kill", {"signal": "9"}),
        ("die", {"exitCode": "137"}),
        ("start", {}),
        ("die", {"exitCode": "137"}),
    ]
    assert "kill:proven" not in kinds(for_container("web", run=machine))


def test_normal_stop(machine: Machine) -> None:
    machine.state |= {"ExitCode": 143}
    machine.events = [("kill", {"signal": "15"}), ("die", {"exitCode": "143"})]
    assert kinds(for_container("web", run=machine)) == ["stopped:proven"]


def test_crash_names_the_log(machine: Machine) -> None:
    machine.state |= {"ExitCode": 1}
    r = for_container("web", run=machine)
    assert kinds(r) == ["program:likely"]
    assert "docker logs --tail 50 web" in r.findings[0].check


def test_command_missing(machine: Machine) -> None:
    machine.state |= {"Status": "created", "ExitCode": 127, "Error": 'exec: "nope": executable file not found in $PATH'}
    assert kinds(for_container("web", run=machine)) == ["engine-error:proven", "not-found:likely"]


def test_never_started(machine: Machine) -> None:
    machine.state |= {"Status": "created"}
    r = for_container("web", run=machine)
    assert kinds(r) == ["not-started:proven"]
    assert r.code is None


def test_running_again_after_a_crash(machine: Machine) -> None:
    machine.state |= {"Status": "running", "FinishedAt": "2026-12-25T12:57:39Z"}
    machine.restarts = 2
    machine.events = [("die", {"exitCode": "1"}), ("start", {})]
    r = for_container("web", run=machine)
    assert r.code == 1
    assert any("restarted this container 2 times" in n for n in r.notes)


def test_running_with_a_killed_child(machine: Machine) -> None:
    machine.state |= {"Status": "running", "OOMKilled": True}
    assert kinds(for_container("web", run=machine)) == ["oom:proven", "running:proven"]


def test_only_reading_commands(machine: Machine) -> None:
    machine.state |= {"ExitCode": 137}
    for_container("web", run=machine)
    assert {(c[0], c[1]) for c in machine.commands} == {
        ("docker", "container"),
        ("docker", "events"),
        ("journalctl", "-k"),
    }


def test_no_kernel(machine: Machine) -> None:
    r = for_container("web", kernel=False, run=machine)
    assert r.kernel == "skipped"
    assert not [c for c in machine.commands if c[0] == "journalctl"]


def test_size() -> None:
    assert (size(64 << 20), size(3 << 29), size(5)) == ("64 MiB", "1.5 GiB", "5 bytes")
