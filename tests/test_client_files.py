"""Check controller-side file permissions and generated Linux client configuration."""

import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_client_files_and_directory_modes(tmp_path: Path):
    def tasks(path):
        return yaml.safe_load((ROOT / path).read_text())

    wireguard = tmp_path / "wireguard"
    ipsec = tmp_path / "ipsec"
    ssh = tmp_path / "ssh-tunnel"
    directories = [
        wireguard / "apple/ios",
        wireguard / "apple/macos",
        wireguard / ".pki/private",
        ipsec / "apple",
        ipsec / "manual",
        ipsec / ".pki/private",
        ssh,
    ]
    for d in directories:
        d.mkdir(parents=True)
        (d / "old-client").touch(mode=0o600)
    wg = tasks("roles/wireguard/tasks/main.yml")[0]
    wg_keys = next(t for t in tasks("roles/wireguard/tasks/keys.yml") if t.get("file", {}).get("state") == "directory")
    pki = tasks("roles/strongswan/tasks/openssl.yml")[0]["block"]
    ssh_block = next(
        t["block"] for t in tasks("roles/ssh_tunneling/tasks/main.yml") if "update-users" in t.get("tags", [])
    )
    ssh_dirs = next(t["block"] for t in ssh_block if t.get("delegate_to") == "localhost")
    directory_tasks = [wg, wg_keys] + [t for t in pki + ssh_dirs if t.get("file", {}).get("state") == "directory"]
    client = tasks("roles/client/tasks/main.yml")
    templates = [t for t in client if t.get("template", {}).get("src", "").startswith("roles/strongswan/templates/")]
    (tmp_path / "roles").symlink_to(ROOT / "roles", target_is_directory=True)
    playbook = tmp_path / "client.yml"
    playbook.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "gather_facts": False,
                    "vars_files": [str(ROOT / "roles/strongswan/defaults/main.yml")],
                    "vars": {
                        "ansible_python_interpreter": sys.executable,
                        "wireguard_config_path": str(wireguard),
                        "wireguard_pki_path": str(wireguard / ".pki"),
                        "ipsec_config_path": str(ipsec),
                        "vpn_user": "alice",
                        "IP_subject_alt_name": "vpn.example.test",
                        "ssh_tunnels_config_path": str(ssh),
                        "configs_prefix": str(tmp_path),
                    },
                    "tasks": directory_tasks + templates,
                    "handlers": [{"name": "restart strongswan", "debug": {"msg": "recorded"}}],
                }
            ]
        )
    )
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
    for d in directories:
        assert (d / "old-client").stat().st_mode & 0o777 == 0o600, d
    assert (wireguard / "apple/ios").stat().st_mode & 0o777 == 0o700
    assert (wireguard / "apple/macos").stat().st_mode & 0o777 == 0o700
    assert result.returncode == 0, result.stdout + result.stderr
    assert "leftcert=alice.crt" in (tmp_path / "ipsec.vpn.example.test.conf").read_text()
    assert "ECDSA alice.key" in (tmp_path / "ipsec.vpn.example.test.secrets").read_text()
