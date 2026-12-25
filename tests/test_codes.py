from __future__ import annotations

import pytest

from exit_why.codes import by_number, meaning
from exit_why.explain import for_code
from exit_why.model import PROVEN


@pytest.mark.parametrize(
    ("code", "signal"),
    [(137, "SIGKILL"), (139, "SIGSEGV"), (143, "SIGTERM"), (130, "SIGINT"), (134, "SIGABRT"), (141, "SIGPIPE")],
)
def test_signals(code: int, signal: str) -> None:
    m = meaning(code)
    assert m.signal_name == signal
    assert m.signal == code - 128


def test_python_reports_signals_as_negative_numbers() -> None:
    assert meaning(-9).signal_name == "SIGKILL"
    assert len(by_number(meaning(-11))) == 1  # a program cannot choose a negative code


def test_unnamed_signal() -> None:
    assert meaning(128 + 40).signal_name == "signal 40"


@pytest.mark.parametrize(
    ("code", "kind"),
    [
        (0, "success"),
        (1, "program"),
        (3, "program"),
        (124, "timeout-tool"),
        (125, "container-tool"),
        (126, "not-executable"),
        (127, "not-found"),
        (203, "systemd"),
        (255, "ssh"),
        (137, "oom"),
        (139, "signal"),
    ],
)
def test_first_finding(code: int, kind: str) -> None:
    assert by_number(meaning(code))[0].kind == kind


def test_sysexits() -> None:
    assert "configuration" in meaning(78).title


@pytest.mark.parametrize("code", range(256))
def test_a_number_never_proves_anything(code: int) -> None:
    r = for_code(code)
    assert r.findings
    assert all(f.level != PROVEN for f in r.findings)
