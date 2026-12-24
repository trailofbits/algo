"""Exercise controller directory setup before any active profiles are rewritten."""

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("tags", ["all", "update-users"])
def test_profile_modes(tmp_path: Path, tags: str):
    endpoint = tmp_path / "configs/vpn.example"
    wireguard = endpoint / "wireguard"
    apple = wireguard / "apple"
    for platform in ("ios", "macos"):
        folder = apple / platform
        folder.mkdir(parents=True)
        for name, mode in (("active", 0o600), ("retired", 0o755)):
            profile = folder / f"{name}.mobileconfig"
            profile.write_text(name)
            profile.chmod(mode)
    for folder in (endpoint, wireguard, apple):
        folder.chmod(0o755)

    server = yaml.safe_load((ROOT / "server.yml").read_text())[0]["tasks"][0]["block"]
    setup = next(task for task in server if "block" in task and "delegate_to" in task)
    tasks = yaml.safe_load((ROOT / "roles/wireguard/tasks/main.yml").read_text())
    end = next(i for i, task in enumerate(tasks) if "include_tasks" in task)
    play = {
        "hosts": "localhost",
        "gather_facts": False,
        "vars": {
            "ansible_python_interpreter": sys.executable,
            "wireguard_config_path": str(wireguard),
            "IP_subject_alt_name": endpoint.name,
        },
        "tasks": [setup, *tasks[:end]],
    }
    playbook = tmp_path / "profiles.yml"
    playbook.write_text(yaml.safe_dump([play]))
    result = subprocess.run(
        [sys.executable, "-m", "ansible.cli.playbook", "-i", "localhost,", "-c", "local", "-t", tags, str(playbook)],
        cwd=tmp_path,
        env={
            **os.environ,
            "ANSIBLE_LOCAL_TEMP": str(tmp_path / "controller"),
            "ANSIBLE_REMOTE_TEMP": str(tmp_path / "modules"),
        },
        text=True,
        capture_output=True,
        timeout=40,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (endpoint / "ssh_config").exists()
    if tags == "all":
        assert stat.S_IMODE(endpoint.stat().st_mode) == 0o700
    for folder in (wireguard, apple, apple / "ios", apple / "macos"):
        assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    for profile in apple.glob("*/*.mobileconfig"):
        assert stat.S_IMODE(profile.stat().st_mode) == 0o600
        assert profile.read_text() == profile.stem
