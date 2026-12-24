"""Check the controller working directory before loading deployment configuration."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("mode", "accepted"), [(0o775, True), (0o757, False), (0o1755, True)])
def test_controller_checks_other_write_bit(tmp_path, mode, accepted):
    directory = tmp_path / "checkout"
    directory.mkdir()
    play = yaml.safe_load((ROOT / "main.yml").read_text())[0]
    play["tasks"] = play["tasks"][:2]
    play["gather_facts"] = False
    play["vars"] = {"ansible_python_interpreter": sys.executable}
    (directory / "main.yml").write_text(yaml.safe_dump([play]))
    directory.chmod(mode)
    result = subprocess.run(
        [sys.executable, "-m", "ansible.cli.playbook", "main.yml", "-i", "localhost,", "-c", "local"],
        cwd=directory,
        env={
            **os.environ,
            "ANSIBLE_LOCAL_TEMP": str(tmp_path / "controller"),
            "ANSIBLE_REMOTE_TEMP": str(tmp_path / "modules"),
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert (result.returncode == 0) == accepted, result.stdout + result.stderr
