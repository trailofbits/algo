"""Record the arguments passed to controller programs without mounting a disk."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("ipsec", [False, True])
def test_controller_arguments(tmp_path: Path, ipsec: bool):
    before = yaml.safe_load((ROOT / "playbooks/cloud-pre.yml").read_text())[0]["block"]
    tasks = [task for task in before if task.get("tags") == "debug"]
    mount = yaml.safe_load((ROOT / "playbooks/tmpfs/macos.yml").read_text())
    unmount = yaml.safe_load((ROOT / "playbooks/tmpfs/umount.yml").read_text())[1]["block"]
    tasks.extend(mount)
    tasks.extend(unmount)
    record = tmp_path / "record"
    for task in tasks:
        assert "shell" not in task
        if "command" in task:
            command = task["command"]
            assert isinstance(command["argv"], list)
            program = Path(command["argv"][0]).name
            stub = tmp_path / program
            stub.write_text(
                f"#!{sys.executable}\nimport json, sys\n"
                f"with open({str(record)!r}, 'a') as out: print(json.dumps(sys.argv[1:]), file=out)\n"
                "if sys.argv[1] == 'attach': print('/dev/disk123   ')\n"
            )
            stub.chmod(0o700)
            command["argv"][0] = str(stub)
    label = "team's $HOME"
    volume = f"AlgoVPN-{label}"
    variables = {
        "ansible_python_interpreter": sys.executable,
        "algo_provider": label,
        "algo_dns_adblocking": False,
        "algo_ssh_tunneling": False,
        "wireguard_enabled": True,
        "dns_encryption": True,
        "ipsec_enabled": ipsec,
        "IP_subject_alt_name": label,
        "facts": {"tmpfs_volume_path": "/Volumes", "tmpfs_volume_name": volume},
    }
    if ipsec:
        variables.update(algo_ondemand_wifi=False, algo_ondemand_cellular=False, algo_ondemand_wifi_exclude="example")
    play = {"hosts": "localhost", "gather_facts": False, "vars": variables, "tasks": tasks}
    playbook = tmp_path / "arguments.yml"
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
        timeout=40,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    debug, *calls = map(json.loads, record.read_text().splitlines())
    assert f'algo_provider "{label}"' in debug
    assert ('algo_ondemand_wifi_exclude "example"' in debug) == ipsec
    assert ["erasevolume", "HFS+", volume, "/dev/disk123"] in calls
    assert ["detach", f"/Volumes/{volume}", "-force"] in calls
