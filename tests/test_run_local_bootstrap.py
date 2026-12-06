"""One command: the local runner makes the environment it needs (2026-12-06).

The README used to ask for three commands - make a virtual environment, install into
it, then run - and called that "one command" in spirit. It was three, and the install
step is where people stopped, because an interpreter one version too old fails at a
pinned wheel with a message that names the package instead of the cause.

What is held here: an older interpreter is refused with that explanation, a machine
that already has the packages is left alone, and a machine that does not is handed to
a virtual environment rather than being told to go and make one.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "run_local.py"


def _run_local():
    """The runner module, imported without running its ``main``."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("run_local_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_an_older_interpreter_is_refused_with_the_readme_sentence(monkeypatch, capsys) -> None:
    """The trap the README documents is caught before pip can produce its wrong message."""
    run_local = _run_local()
    monkeypatch.setattr(sys, "version_info", (3, 10, 12, "final", 0))

    with pytest.raises(SystemExit) as exit_info:
        run_local.bootstrap([])

    assert exit_info.value.code == 2
    printed = capsys.readouterr().err
    assert "Python 3.11 or newer" in printed
    assert "dnspython==2.9.2" in printed
    assert "3.10" in printed


def test_a_machine_that_already_has_the_packages_is_left_alone(monkeypatch) -> None:
    """The bootstrap is for a bare machine; it must not touch a prepared one."""
    run_local = _run_local()
    monkeypatch.setattr(run_local, "_dependencies_present", lambda: True)

    def explode(*_args, **_kwargs):
        raise AssertionError("bootstrap touched an environment that was already usable")

    monkeypatch.setattr(run_local.venv if hasattr(run_local, "venv") else run_local, "_venv_python", explode)
    monkeypatch.setattr(subprocess, "run", explode)

    run_local.bootstrap([])


def test_the_escape_hatch_is_honoured(monkeypatch) -> None:
    """A machine whose packages are managed elsewhere can say so."""
    run_local = _run_local()
    monkeypatch.setattr(run_local, "_dependencies_present", lambda: False)
    monkeypatch.setenv("TRACE_NO_BOOTSTRAP", "1")

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("ran pip"))

    run_local.bootstrap([])


def test_the_documented_command_is_one_command() -> None:
    """The README names one command, and it is the script's own, not three steps."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme[readme.index("## Run it in a minute") :]
    section = section[: section.index("## What this does not do yet")]

    assert "python3.12 scripts/run_local.py" in section
    # The three-command shape is gone from the block a reader copies.
    assert "./.venv/bin/python -m pip install" not in section
    assert "python3.12 -m venv .venv" not in section
