"""Check the actual Ansible callback and verbose connection traces with dummy credentials."""

import os
import secrets
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_controller_credentials_stay_out_of_output(tmp_path: Path):
    vultr, scaleway, ca = (secrets.token_hex(20) for _ in range(3))
    ini = tmp_path / "vultr.ini"
    ini.write_text(f"[default]\nkey = {vultr}\n")
    tasks = []
    for provider, key in (("vultr", "VULTR_API_KEY"), ("scaleway", "SCW_TOKEN")):
        role = ROOT / f"roles/cloud-{provider}/tasks"
        prompts = yaml.safe_load((role / "prompts.yml").read_text())
        for task in prompts:
            if "uri" in task:
                break
            if "import_tasks" in task:
                task["import_tasks"] = str(role / task["import_tasks"])
            tasks.append(task)
        for phase in ("main", "destroy"):
            operations = yaml.safe_load((role / f"{phase}.yml").read_text())
            environment = next(task["environment"] for task in operations if "environment" in task)
            tasks.append(
                {
                    "name": f"Check {provider} {phase} environment",
                    "environment": environment,
                    "command": {
                        "argv": [
                            sys.executable,
                            "-c",
                            f"import os; assert os.environ['{key}'] == os.environ['EXPECTED_{key}']",
                        ]
                    },
                    "no_log": True,
                }
            )

    update = yaml.safe_load((ROOT / "users.yml").read_text())[0]["tasks"]
    block = next(t["block"] for t in update if "rescue" in t)
    tasks.extend(t for t in block if t.get("when") == "ipsec_enabled | bool" or "add_host" in t)
    tasks.append({"assert": {"that": ["hostvars[algo_server].CA_password == ca_password"]}, "no_log": True})
    play = {
        "hosts": "localhost",
        "gather_facts": False,
        "vars": {
            "ansible_python_interpreter": sys.executable,
            "vultr_config": str(ini),
            "scaleway_org_id": "example",
            "region": "test",
            "algo_server": "vpn.example",
            "ipsec_enabled": True,
            "ca_password": "{{ lookup('env', 'TEST_CA') }}",
        },
        "tasks": tasks,
    }
    playbook = tmp_path / "check.yml"
    playbook.write_text(yaml.safe_dump([play]))
    env = {
        **os.environ,
        "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg"),
        "ANSIBLE_LOCAL_TEMP": str(tmp_path / "controller"),
        "ANSIBLE_REMOTE_TEMP": str(tmp_path / "modules"),
        "SCW_TOKEN": scaleway,
        "EXPECTED_SCW_TOKEN": scaleway,
        "EXPECTED_VULTR_API_KEY": vultr,
        "TEST_CA": ca,
    }
    result = subprocess.run(
        [sys.executable, "-m", "ansible.cli.playbook", "-i", "localhost,", "-c", "local", "-vvv", str(playbook)],
        env=env,
        cwd=tmp_path,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=40,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert all(secret not in output for secret in (ca, vultr, scaleway))
