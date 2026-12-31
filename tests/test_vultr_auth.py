"""Exercise the credential lookup used by Vultr deployment and teardown."""

import hashlib
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest
import yaml


@pytest.mark.parametrize("source", ["default", "environment", "argument", "missing"])
def test_vultr_config(tmp_path, source):
    root = Path(__file__).resolve().parents[1]
    key = secrets.token_hex(16)
    environment = dict(os.environ, HOME=str(tmp_path), ANSIBLE_LOCAL_TEMP=str(tmp_path / "controller"))
    environment.pop("VULTR_API_CONFIG", None)
    variables = {"expected_digest": hashlib.sha256(key.encode()).hexdigest()}
    config = tmp_path / ".vultr.ini"
    if source in {"environment", "argument"}:
        config = tmp_path / "operator.ini"
        environment["VULTR_API_CONFIG"] = str(config if source == "environment" else tmp_path / "unused")
    if source == "argument":
        variables["vultr_config"] = str(config)
    if source != "missing":
        config.write_text(f"[default]\nkey = {key}\n")
    play = tmp_path / "credentials.yml"
    play.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "gather_facts": False,
                    "tasks": [
                        {"import_tasks": str(root / "roles/cloud-vultr/tasks/auth.yml")},
                        {"assert": {"that": "vultr_api_key | hash('sha256') == expected_digest"}},
                    ],
                }
            ]
        )
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ansible.cli.playbook",
            "-i",
            "localhost,",
            "-c",
            "local",
            "-vvv",
            str(play),
            "-e",
            json.dumps(variables),
        ],
        stdin=subprocess.DEVNULL,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert key not in result.stdout + result.stderr
    assert (result.returncode == 0) == (source != "missing"), result.stdout + result.stderr
