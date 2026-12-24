"""Exercise production Ansible tasks without changing the host configuration."""

import base64
import configparser
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey


def test_scaleway_module_loads_through_ansible(tmp_path: Path) -> None:
    """Package the custom module and validate arguments before any API request."""
    root = Path(__file__).resolve().parents[1]
    token = os.urandom(16).hex()
    environment = {
        **os.environ,
        "ANSIBLE_CONFIG": str(root / "ansible.cfg"),
        "ANSIBLE_LOCAL_TEMP": str(tmp_path / "controller-tmp"),
        "ANSIBLE_REMOTE_TEMP": str(tmp_path / "module-tmp"),
        "ANSIBLE_NOCOLOR": "1",
        "ANSIBLE_FORCE_COLOR": "0",
    }
    environment.pop("ANSIBLE_LIBRARY", None)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ansible.cli.adhoc",
            "localhost",
            "--inventory",
            "localhost,",
            "--connection",
            "local",
            "--module-name",
            "scaleway_instance",
            "--args",
            json.dumps({"name": "algo", "zone": "invalid", "api_token": token, "state": "absent"}),
            "--extra-vars",
            json.dumps({"ansible_python_interpreter": sys.executable}),
            "-vvv",
        ],
        cwd=tmp_path,
        env=environment,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert "value of zone must be one of" in output, output
    assert token not in output


@pytest.mark.parametrize("pin_matches", [True, False])
def test_deployment_requirements(tmp_path: Path, pin_matches: bool) -> None:
    """Run the deployment's requirements checks before any provider or server tasks."""
    root = Path(__file__).resolve().parents[1]
    setup_play = yaml.safe_load((root / "main.yml").read_text())[0]
    playbook = tmp_path / "setup.yml"
    playbook.write_text(yaml.safe_dump([setup_play]))
    manifest = (root / "pyproject.toml").read_text()
    if not pin_matches:
        manifest = re.sub(r'"ansible-core==[^"]+"', '"ansible-core==0.0.0"', manifest)
    (tmp_path / "pyproject.toml").write_text(manifest)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ansible.cli.playbook",
            str(playbook),
            "--inventory",
            "localhost,",
            "--connection",
            "local",
            "--extra-vars",
            json.dumps({"ansible_python_interpreter": sys.executable}),
        ],
        cwd=tmp_path,
        env={**os.environ, "ANSIBLE_CONFIG": str(root / "ansible.cfg")},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    output = result.stdout + result.stderr
    if pin_matches:
        assert result.returncode == 0, output
    else:
        assert result.returncode != 0, output
        assert "Ansible Core 0.0.0 is required" in output


@pytest.mark.parametrize(
    ("endpoint", "keepalive"),
    [("192.0.2.1", 0), ("192.0.2.1", 25), ("2001:db8::1", 25), ("vpn.example.com", 25)],
)
def test_ansible_smoke(tmp_path: Path, endpoint: str, keepalive: int) -> None:
    """Run local setup, create real keys, and validate a rendered client config."""
    root = Path(__file__).resolve().parents[1]
    playbook = tmp_path / "smoke.yml"
    shutil.copy(root / "tests" / "ansible-smoke.yml", playbook)
    (tmp_path / "files").symlink_to(root / "files", target_is_directory=True)
    private_dir = tmp_path / "pki" / "private"
    private_dir.mkdir(parents=True)
    (private_dir / "smoke-user.raw").write_bytes(b"\t" + b"\x01" * 30 + b"\n")
    variables = {
        "algo_root": str(root),
        "smoke_dir": str(tmp_path),
        "ansible_python_interpreter": sys.executable,
        "provider": "local",
        "server": "localhost",
        "server_name": "smoke_test",
        "endpoint": endpoint,
        "users": ["smoke-user"],
        "ondemand_cellular": False,
        "ondemand_wifi": False,
        "dns_adblocking": False,
        "ssh_tunneling": False,
        "local_install_confirmed": True,
        "ipsec_enabled": False,
        "pki_in_tmpfs": False,
        "dns_encryption": False,
        "ipv6_support": False,
        "wireguard_pki_path": str(tmp_path / "pki"),
        "wireguard_PersistentKeepalive": keepalive,
    }
    environment = {
        **os.environ,
        "ANSIBLE_CONFIG": str(root / "ansible.cfg"),
        "ANSIBLE_LIBRARY": str(root / "library"),
        "ANSIBLE_LOCAL_TEMP": str(tmp_path / "controller-tmp"),
        "ANSIBLE_REMOTE_TEMP": str(tmp_path / "module-tmp"),
        "ANSIBLE_NOCOLOR": "1",
        "ANSIBLE_FORCE_COLOR": "0",
    }
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ansible.cli.playbook",
            str(playbook),
            "--inventory",
            "localhost,",
            "--connection",
            "local",
            "--extra-vars",
            json.dumps(variables),
        ],
        cwd=root,
        env=environment,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, f"Ansible smoke test failed:\n{result.stdout}\n{result.stderr}"
    verify_wireguard_configs(tmp_path, endpoint, keepalive)


def verify_wireguard_configs(tmp_path: Path, endpoint: str, keepalive: int) -> None:
    """Check generated client, server, and Apple profiles against the real keys."""
    config = configparser.ConfigParser(interpolation=None)
    config.read_string((tmp_path / "client.conf").read_text())
    assert config.sections() == ["Interface", "Peer"]
    host = f"[{endpoint}]" if ":" in endpoint else endpoint
    assert config["Peer"]["Endpoint"] == f"{host}:51820"
    if keepalive:
        assert config["Peer"].getint("PersistentKeepalive") == keepalive
    else:
        assert "PersistentKeepalive" not in config["Peer"]
    assert config["Peer"]["AllowedIPs"] == "0.0.0.0/0,::/0"
    assert config["Interface"]["Address"] == "10.49.0.2"
    assert config["Interface"]["DNS"] == "1.1.1.1,1.0.0.1"

    for section, field in (
        ("Interface", "PrivateKey"),
        ("Peer", "PublicKey"),
        ("Peer", "PresharedKey"),
    ):
        assert len(base64.b64decode(config[section][field], validate=True)) == 32
    server_key = (tmp_path / "pki" / "private" / f"{endpoint}.raw").read_bytes()
    private_key = X25519PrivateKey.from_private_bytes(server_key)
    expected_public = private_key.public_key().public_bytes_raw()
    assert base64.b64decode(config["Peer"]["PublicKey"], validate=True) == expected_public

    server = configparser.ConfigParser(interpolation=None)
    server.read_string((tmp_path / "server.conf").read_text())
    assert server["Interface"].getint("ListenPort") == 51820
    assert base64.b64decode(server["Interface"]["PrivateKey"], validate=True) == server_key
    assert server["Peer"]["AllowedIPs"] == "10.49.0.2/32"
    client_key = X25519PrivateKey.from_private_bytes(
        base64.b64decode(config["Interface"]["PrivateKey"], validate=True),
    )
    expected_client_public = client_key.public_key().public_bytes_raw()
    assert base64.b64decode(server["Peer"]["PublicKey"], validate=True) == expected_client_public
    platform_identifiers = set()
    for system in ("ios", "macos"):
        profile = plistlib.loads((tmp_path / f"{system}.mobileconfig").read_bytes())
        assert profile["PayloadType"] == "Configuration"
        assert profile["PayloadIdentifier"] not in platform_identifiers
        platform_identifiers.add(profile["PayloadIdentifier"])
        vpn = profile["PayloadContent"][0]
        assert vpn["VPNSubType"] == f"com.wireguard.{system}"
        apple_config = configparser.ConfigParser(interpolation=None)
        apple_config.read_string(vpn["VendorConfig"]["WgQuickConfig"])
        assert dict(apple_config["Peer"]) == dict(config["Peer"])
        assert dict(apple_config["Interface"]) == dict(config["Interface"])
