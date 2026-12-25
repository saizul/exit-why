from __future__ import annotations

import json
from pathlib import Path

import pytest

from exit_why.cli import main, render
from exit_why.explain import for_container


def test_number(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["137"]) == 0
    out = capsys.readouterr().out
    assert "SIGKILL (128 + 9)" in out
    assert "PROVEN" not in out


def test_negative_number(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["-9"]) == 0
    assert "SIGKILL" in capsys.readouterr().out


def test_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--json", "127"]) == 0
    assert json.loads(capsys.readouterr().out)["findings"][0]["kind"] == "not-found"


@pytest.mark.parametrize("args", [["300"], ["-70"], [], ["web", "--kernel-log", "/no/such/file"]])
def test_bad_arguments(args: list[str]) -> None:
    with pytest.raises(SystemExit) as e:
        main(args)
    assert e.value.code == 2


def test_no_engine(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert main(["web"]) == 1
    assert "not installed" in capsys.readouterr().err
    assert main(["137", "--container"]) == 1


def test_render_container(machine) -> None:  # type: ignore[no-untyped-def]
    machine.state |= {"ExitCode": 137}
    machine.events = [("kill", {"signal": "15"}), ("kill", {"signal": "9"}), ("die", {"exitCode": "137"})]
    out = render(for_container("web", run=machine))
    assert "signals sent  15, 9" in out
    assert "2026-12-25 12:57:39 UTC" in out
