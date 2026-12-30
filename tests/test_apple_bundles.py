"""Verify the per-device Apple payload and verbose output without a live VPN."""

import base64
import os
import plistlib
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROLE = Path(__file__).resolve().parents[1] / "roles/strongswan"


@pytest.mark.parametrize("device", ["second", "work phone"])
def test_apple_bundles(tmp_path: Path, device: str):
    (tmp_path / "templates").symlink_to(ROLE / "templates", target_is_directory=True)
    (tmp_path / "private").mkdir()
    (tmp_path / "apple").mkdir()
    (tmp_path / "cacert.pem").write_text("fixture CA")
    bundles = {name: os.urandom(96) for name in ("first", device)}
    for name, data in bundles.items():
        (tmp_path / "private" / f"{name}.p12").write_bytes(data)

    tasks = yaml.safe_load((ROLE / "tasks/client_configs.yml").read_text())
    play = {
        "hosts": "localhost",
        "gather_facts": False,
        "vars": {
            **yaml.safe_load((ROLE / "defaults/main.yml").read_text()),
            "ansible_python_interpreter": sys.executable,
            "IP_subject_alt_name": "vpn.example",
            "ipsec_pki_path": str(tmp_path),
            "ipsec_config_path": str(tmp_path),
            "p12_export_password": "fixture",
            "users": list(bundles),
            "algo_server_name": "example",
            "algo_no_log": False,
        },
        "tasks": tasks[:3],
    }
    playbook = tmp_path / "profiles.yml"
    playbook.write_text(yaml.safe_dump([play]))
    result = subprocess.run(
        [sys.executable, "-m", "ansible.cli.playbook", "-i", "localhost,", "-c", "local", "-vvv", str(playbook)],
        cwd=tmp_path,
        env={
            **os.environ,
            "ANSIBLE_LOCAL_TEMP": str(tmp_path / "controller"),
            "ANSIBLE_REMOTE_TEMP": str(tmp_path / "modules"),
        },
        capture_output=True,
        timeout=35,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for name, data in bundles.items():
        profile = tmp_path / "apple" / f"{name}.mobileconfig"
        payloads = plistlib.loads(profile.read_bytes())["PayloadContent"]
        identity = next(p for p in payloads if p["PayloadType"] == "com.apple.security.pkcs12")
        assert identity["PayloadCertificateFileName"] == f"{name}.p12"
        assert identity["PayloadContent"] == data
        assert base64.b64encode(data)[:48] not in result.stdout + result.stderr
