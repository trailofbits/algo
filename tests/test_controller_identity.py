"""Exercise SSH identity selection without creating a cloud instance."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("mode", [0o600, 0o644])
def test_controller_identity(tmp_path: Path, mode: int):
    private = tmp_path / "key with spaces.pem"
    private.write_text("fixture identity")
    private.chmod(mode)
    old_copy = tmp_path / "old-copy.pem"
    before = yaml.safe_load((ROOT / "playbooks/cloud-pre.yml").read_text())[1]["block"]
    after = yaml.safe_load((ROOT / "playbooks/cloud-post.yml").read_text())
    identity = next(t for t in after if "ansible_ssh_private_key_file" in t.get("add_host", {}))
    play = {
        "hosts": "localhost",
        "gather_facts": False,
        "vars": {
            "ansible_python_interpreter": sys.executable,
            "SSH_keys": {"private": str(private), "private_tmp": str(old_copy)},
            "cloud_instance_ip": "192.0.2.10",
            "algo_provider": "ec2",
        },
        "tasks": [
            *before[2:],
            identity,
            {"assert": {"that": ["hostvars[cloud_instance_ip].ansible_ssh_private_key_file == SSH_keys.private"]}},
        ],
    }
    playbook = tmp_path / "identity.yml"
    playbook.write_text(yaml.safe_dump([play]))
    result = subprocess.run(
        [sys.executable, "-m", "ansible.cli.playbook", "-i", "localhost,", "-c", "local", str(playbook)],
        cwd=tmp_path,
        env={
            **os.environ,
            "ANSIBLE_LOCAL_TEMP": str(tmp_path / "controller"),
            "ANSIBLE_REMOTE_TEMP": str(tmp_path / "modules"),
        },
        text=True,
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert not old_copy.exists()
    assert private.read_text() == "fixture identity"
    if mode == 0o600:
        assert result.returncode == 0, result.stdout + result.stderr
    else:
        assert result.returncode != 0
        assert "chmod 600" in result.stdout + result.stderr
