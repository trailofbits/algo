"""Run the PowerShell launcher with a stand-in for WSL or the Algo playbook."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("pwsh") is None or os.name == "nt", reason="Requires PowerShell and Unix test stubs")
@pytest.mark.parametrize("inside_wsl", [False, True])
def test_powershell_passes_directory_arguments_and_status(tmp_path: Path, inside_wsl: bool):
    repo = tmp_path / "parent directory" / "algo"
    repo.mkdir(parents=True)
    shutil.copy(ROOT / "algo.ps1", repo)
    record = tmp_path / "call"
    program = repo / "algo" if inside_wsl else tmp_path / "wsl.exe"
    if inside_wsl:
        program.write_text('#!/bin/sh\nprintf "%s\\n" "$PWD" "$@" > "$RECORD"\nexit 23\n')
    else:
        program.write_text('#!/bin/sh\nprintf "%s\\n" "$@" > "$RECORD"\nexit 23\n')
    program.chmod(0o755)
    args = ["update-users", "-e", "server=home office", "-e", "label=R&D"]
    env = {**os.environ, "RECORD": str(record), "PATH": f"{tmp_path}:{os.environ['PATH']}", "WSLENV": "VARNAME"}
    env.pop("WSL_DISTRO_NAME", None)
    if inside_wsl:
        env["WSL_DISTRO_NAME"] = "Ubuntu"
    proc = subprocess.run(
        ["pwsh", "-NoProfile", "-File", str(repo / "algo.ps1"), *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert proc.returncode == 23, proc.stdout + proc.stderr
    expected = [str(repo), *args] if inside_wsl else ["--cd", str(repo), "--exec", "bash", "./algo", *args]
    assert record.read_text().splitlines() == expected
