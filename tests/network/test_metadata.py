"""Check metadata isolation independently of client-to-client access."""

import pytest
from ansible.template import trust_as_template


@pytest.mark.parametrize("wireguard,ipsec", [(True, True), (True, False), (False, True), (False, False)])
def test_ipv6_metadata_isolation(ansible_templar, wireguard, ipsec):
    templar = ansible_templar(wireguard_enabled=wireguard, ipsec_enabled=ipsec, BetweenClients_DROP=False)
    content = templar.template(trust_as_template("{{ lookup('template', 'roles/common/templates/rules.v6.j2') }}"))
    rules = content.split("*filter", 1)[1].splitlines()
    for chain, suffix in (("FORWARD", ""), ("OUTPUT", " -m owner --gid-owner 15000")):
        guard = f"-A {chain} -d fd00:ec2::254/128{suffix} -j DROP"
        assert guard in rules
        for rule in rules:
            if rule.startswith(f"-A {chain} ") and rule.endswith("-j ACCEPT"):
                assert rules.index(guard) < rules.index(rule)
    assert "-d fc00::/7" not in content
