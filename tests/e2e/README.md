# End-to-End VPN Connectivity Tests

These tests connect isolated WireGuard and strongSwan clients to an Algo server
on a disposable Linux host.

## Architecture

```
+---------------------------+     veth pair      +---------------------------+
|   Main Namespace          |                    |   Client Namespace        |
|   (VPN Server)            |                    |   (algo-client)           |
|                           |                    |                           |
|   wg0: 10.49.0.1         |   veth-algo-srv    |   veth-algo-cli           |
|   strongswan listening    |<----------------->|   10.99.0.2/24            |
|   dns: 172.16.0.1        |   10.99.0.1/24     |                           |
|                           |                    |   wg0 (after connection)  |
+---------------------------+                    +---------------------------+
```

The WireGuard client reaches the server through the veth pair. The Ubuntu 24.04
IPsec client reaches the server through the Docker bridge. It authenticates with
the selected user's generated profile, certificate and private key.

## Running Locally (Linux)

These tests require Linux (network namespaces are a Linux kernel feature).

```bash
# Deploy Algo first
ansible-playbook main.yml -e "provider=local"

# Run all connectivity tests
sudo tests/e2e/test-vpn-connectivity.sh both

# Run only WireGuard tests
sudo tests/e2e/test-vpn-connectivity.sh wireguard

# Run only IPsec tests
sudo tests/e2e/test-vpn-connectivity.sh ipsec
```

## Running on macOS (via Multipass)

Use [Multipass](https://multipass.run/) to run an Ubuntu VM:

```bash
# Launch a disposable VM and copy the committed checkout
multipass launch 22.04 --name algo-test --cpus 2 --memory 4G --disk 20G
multipass exec algo-test -- mkdir -p /home/ubuntu/algo
git archive HEAD | multipass exec algo-test -- tar -x -C /home/ubuntu/algo
multipass shell algo-test

# Inside VM: install dependencies and deploy
sudo apt-get update
sudo apt-get install -y docker.io wireguard-tools strongswan libxml2-utils dnsutils tcpdump
cd ~/algo
./algo -e provider=local

# Run tests
sudo tests/e2e/test-vpn-connectivity.sh both

# Cleanup (from macOS)
multipass delete --purge algo-test
```

## Requirements

- Root access (for network namespace operations)
- Linux (network namespaces are a kernel feature)
- Deployed Algo VPN on localhost (configs in `configs/localhost/`)
- Required tools:
  - `iproute2` (ip netns)
  - `wireguard-tools` (wg, wg-quick)
  - `strongswan` and Docker Engine for IPsec
  - `tcpdump` for WireGuard diagnostics
  - `libxml2-utils` (xmllint)
  - `openssl`
  - `dnsutils` (host)

## Configuration Assumptions

The tests assume Algo's default network configuration:

| Setting | Default Value | Environment Variable |
|---------|---------------|---------------------|
| Test user | `alice` | `TEST_USER=username` |
| WireGuard server IP | `10.49.0.1` | (hardcoded) |
| DNS service IP | `172.16.0.1` | (hardcoded) |

If you've customized `wireguard_network_ipv4` or `local_service_ip` in your
deployment, the tests will fail. The CI workflow creates users `alice` and `bob`
specifically for testing. Set the endpoint to `127.0.0.1`, enable DNS and retain
the IPsec PKI. The server and its client run on the same Linux host.

## What Gets Tested

### Validation Tests (No Namespace Required)
- mobileconfig XML syntax validation (`xmllint`)
- CA certificate chain verification (`openssl verify`)

### WireGuard Tests
1. Client config file exists and is parseable
2. WireGuard interface comes up in namespace
3. Cryptographic handshake completes (checks `latest handshake`)
4. Ping to server VPN IP (10.49.0.1) succeeds
5. DNS resolution through VPN (172.16.0.1) works

### IPsec Tests

1. Build the Ubuntu client and mount its generated files read-only.
2. Negotiate an IKEv2 connection and verify that the kernel installed the tunnel.
3. Resolve DNS from the address assigned to the client through the tunnel.

## Troubleshooting

### Common Issues

**Namespace already exists**

Check `ip netns list` and let any active test finish before retrying.

**WireGuard handshake timeout**
- Check firewall allows UDP 51820
- Verify wg0 interface exists on host: `sudo wg show`
- Check server public key matches config

**IPsec connection failed**
- Verify strongswan service: `sudo systemctl status strongswan-starter`
- Check certificates: `openssl verify -CAfile cacert.pem user.crt`
- Review logs: `sudo journalctl -u strongswan-starter -n 50`

**DNS resolution failed**
- Check dnscrypt-proxy: `sudo systemctl status dnscrypt-proxy`
- Verify DNS IP is routed: `ip route get 172.16.0.1`
- Test from host: `host google.com 172.16.0.1`

### Debug Mode

If tests fail, debug information is automatically collected including:
- Network interfaces and routes
- WireGuard and IPsec status
- iptables NAT rules
- DNS service status
- Recent system logs

## CI Integration

These tests run automatically in GitHub Actions after Algo deployment:

```yaml
- name: Run E2E VPN connectivity tests
  run: sudo tests/e2e/test-vpn-connectivity.sh "${{ matrix.vpn_type }}"
```

The tests are matrix-aware and run for `wireguard`, `ipsec`, or `both`
configurations.
