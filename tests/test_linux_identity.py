"""Render the Linux client role without a surrounding user loop."""

import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_linux_identity(tmp_path):
    client = yaml.safe_load((ROOT / "roles/client/tasks/main.yml").read_text())
    templates = [t for t in client if t.get("template", {}).get("src", "").startswith("roles/strongswan/templates/")]
    (tmp_path / "roles").symlink_to(ROOT / "roles", target_is_directory=True)
    play = {
        "hosts": "localhost",
        "gather_facts": False,
        "vars_files": [str(ROOT / "roles/strongswan/defaults/main.yml")],
        "vars": {
            "ansible_python_interpreter": sys.executable,
            "vpn_user": "alice",
            "IP_subject_alt_name": "vpn.example.test",
            "configs_prefix": str(tmp_path),
        },
        "tasks": templates,
        "handlers": [{"name": "restart strongswan", "debug": {"msg": "recorded"}}],
    }
    playbook = tmp_path / "client.yml"
    playbook.write_text(yaml.safe_dump([play]))
    result = subprocess.run(
        [sys.executable, "-m", "ansible.cli.playbook", str(playbook), "-i", "localhost,", "-c", "local"],
        cwd=tmp_path,
        env={
            **os.environ,
            "ANSIBLE_LOCAL_TEMP": str(tmp_path / "controller"),
            "ANSIBLE_REMOTE_TEMP": str(tmp_path / "remote"),
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=45,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "leftcert=alice.crt" in (tmp_path / "ipsec.vpn.example.test.conf").read_text()
    assert "ECDSA alice.key" in (tmp_path / "ipsec.vpn.example.test.secrets").read_text()
