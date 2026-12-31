"""Run the directory tasks against previously generated credentials."""

import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def directory_tasks(tasks):
    for task in tasks:
        args = task.get("file", {})
        if args.get("state") == "directory" and args.get("dest", "").startswith(
            (
                "{{ wireguard_pki_path }}",
                "{{ ipsec_pki_path }}",
                "{{ ipsec_config_path }}",
                "{{ ssh_tunnels_config_path }}",
            )
        ):
            yield task
        yield from directory_tasks(task.get("block", []))


def test_credential_modes_survive_redeployment(tmp_path):
    tasks = []
    for role in ("wireguard/tasks/keys", "strongswan/tasks/openssl", "ssh_tunneling/tasks/main"):
        tasks.extend(directory_tasks(yaml.safe_load((ROOT / f"roles/{role}.yml").read_text())))

    directories = ["wg/private", "ipsec/.pki/private", "ipsec/apple", "ipsec/manual", "ssh"]
    for name in directories:
        folder = tmp_path / name
        folder.mkdir(parents=True)
        folder.chmod(0o755)
        (folder / "client").touch(mode=0o600)

    play = {
        "hosts": "localhost",
        "gather_facts": False,
        "vars": {
            "ansible_python_interpreter": sys.executable,
            "wireguard_pki_path": str(tmp_path / "wg"),
            "ipsec_pki_path": str(tmp_path / "ipsec/.pki"),
            "ipsec_config_path": str(tmp_path / "ipsec"),
            "ssh_tunnels_config_path": str(tmp_path / "ssh"),
        },
        "tasks": tasks,
    }
    playbook = tmp_path / "directories.yml"
    playbook.write_text(yaml.safe_dump([play]))
    subprocess.run(
        [sys.executable, "-m", "ansible.cli.playbook", str(playbook), "-i", "localhost,", "-c", "local"],
        cwd=tmp_path,
        env={
            **os.environ,
            "ANSIBLE_LOCAL_TEMP": str(tmp_path / "controller"),
            "ANSIBLE_REMOTE_TEMP": str(tmp_path / "remote"),
        },
        timeout=45,
        check=True,
    )
    for name in directories:
        folder = tmp_path / name
        assert folder.stat().st_mode & 0o777 == 0o700
        assert (folder / "client").stat().st_mode & 0o777 == 0o600
