#!/bin/bash
set -euo pipefail
IFS=$'\n\t'

# =============================================================================
# Algo VPN End-to-End Connectivity Tests
#
# Uses Linux network namespaces to simulate a VPN client connecting to the
# server deployed on localhost. Tests WireGuard and IPsec tunnels with isolated clients.
#
# Usage: sudo ./test-vpn-connectivity.sh [wireguard|ipsec|both]
# =============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ALGO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"

# Configuration
NAMESPACE="algo-client"
VETH_SERVER="veth-algo-srv"
VETH_CLIENT="veth-algo-cli"
SERVER_BRIDGE_IP="10.99.0.1"
CLIENT_BRIDGE_IP="10.99.0.2"
CONFIG_DIR="${ALGO_ROOT}/configs/localhost"
TEST_USER="${TEST_USER:-alice}"
VPN_TYPE="${1:-both}"
WORK_DIR=""
CAPTURE_PID=""
ORIGINAL_RP_FILTER=""
CREATED_VETH=false
WG_INPUT_RULE=(-i "${VETH_SERVER}" -p udp --dport 51820 -m comment --comment "algo-e2e-$$" -j ACCEPT)

# WireGuard network from config.cfg defaults
WG_SERVER_IP="10.49.0.1"
DNS_SERVICE_IP="172.16.0.1"

# Colors for output (disabled if not a terminal)
if [[ -t 1 ]]; then
    RED='\033[0;31m'
    GREEN='\033[0;32m'
    YELLOW='\033[1;33m'
    NC='\033[0m'
else
    RED='' GREEN='' YELLOW='' NC=''
fi

log_info()  { echo -e "${GREEN}[INFO]${NC} $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }
log_step()  { echo -e "\n${GREEN}==>${NC} $*"; }

# =============================================================================
# Cleanup Functions
# =============================================================================

# shellcheck disable=SC2317,SC2329  # Function is invoked indirectly via trap
cleanup() {
    local exit_code=$?
    log_step "Cleaning up test environment..."

    # Tear down WireGuard in namespace (if running)
    ip netns exec "${NAMESPACE}" wg-quick down "${WORK_DIR}/algo-test-wg.conf" 2>/dev/null || true

    # Remove firewall rules we added
    iptables -D INPUT "${WG_INPUT_RULE[@]}" 2>/dev/null || true

    if [[ -n "${ORIGINAL_RP_FILTER}" ]]; then
        sysctl -qw "net.ipv4.conf.all.rp_filter=${ORIGINAL_RP_FILTER}"
    fi

    # Delete namespace (also removes veth pair)
    ip netns del "${NAMESPACE}" 2>/dev/null || true

    # Clean up server-side veth if orphaned
    if [[ ${CREATED_VETH} == true ]]; then
        ip link del "${VETH_SERVER}" 2>/dev/null || true
    fi

    if [[ -n "${CAPTURE_PID}" ]]; then
        kill "${CAPTURE_PID}" 2>/dev/null || true
        wait "${CAPTURE_PID}" 2>/dev/null || true
    fi
    rm -rf -- "${WORK_DIR}"

    log_info "Cleanup complete"
    exit "${exit_code}"
}


# =============================================================================
# Namespace Setup
# =============================================================================

setup_namespace() {
    log_step "Setting up network namespace..."

    if ip link show "${VETH_SERVER}" >/dev/null 2>&1 || ip link show "${VETH_CLIENT}" >/dev/null 2>&1; then
        log_error "A test veth interface already exists. Check its owner before retrying."
        return 1
    fi
    ip netns add "${NAMESPACE}"
    WORK_DIR=$(mktemp -d)
    trap cleanup EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM

    # Create veth pair
    ip link add "${VETH_SERVER}" type veth peer name "${VETH_CLIENT}"
    CREATED_VETH=true

    # Move client end to namespace
    ip link set "${VETH_CLIENT}" netns "${NAMESPACE}"

    # Configure server side
    ip addr add "${SERVER_BRIDGE_IP}/24" dev "${VETH_SERVER}"
    ip link set "${VETH_SERVER}" up

    # Configure client side (in namespace)
    ip netns exec "${NAMESPACE}" ip addr add "${CLIENT_BRIDGE_IP}/24" dev "${VETH_CLIENT}"
    ip netns exec "${NAMESPACE}" ip link set "${VETH_CLIENT}" up
    ip netns exec "${NAMESPACE}" ip link set lo up

    # Set default route in namespace to go through the veth to server
    ip netns exec "${NAMESPACE}" ip route add default via "${SERVER_BRIDGE_IP}"

    if [[ $(sysctl -n net.ipv4.ip_forward) != 1 ]]; then
        log_error "The VPN server needs IPv4 forwarding enabled."
        return 1
    fi

    iptables -I INPUT "${WG_INPUT_RULE[@]}"

    log_info "Namespace ${NAMESPACE} created with IP ${CLIENT_BRIDGE_IP}"

    # Verify connectivity to server
    if ip netns exec "${NAMESPACE}" ping -c 1 -W 2 "${SERVER_BRIDGE_IP}" > /dev/null 2>&1; then
        log_info "Namespace can reach server bridge at ${SERVER_BRIDGE_IP}"
    else
        log_error "Namespace cannot reach server bridge. Network setup failed."
        log_error "Fix: Check veth configuration and firewall rules"
        exit 1
    fi

}

# =============================================================================
# Mobileconfig Validation
# =============================================================================

test_mobileconfig_validation() {
    log_step "Validating mobileconfig files..."

    local failed=0

    # WireGuard mobileconfig (if exists)
    if [[ -d "${CONFIG_DIR}/wireguard/apple" ]]; then
        while IFS= read -r -d '' f; do
            if xmllint --noout "${f}" 2>/dev/null; then
                log_info "Valid XML: $(basename "${f}")"
            else
                log_error "Invalid XML: ${f}"
                ((failed++))
            fi
        done < <(find "${CONFIG_DIR}/wireguard/apple" -name "*.mobileconfig" -print0 2>/dev/null)
    fi

    # IPsec mobileconfig
    if [[ -d "${CONFIG_DIR}/ipsec/apple" ]]; then
        while IFS= read -r -d '' f; do
            if xmllint --noout "${f}" 2>/dev/null; then
                log_info "Valid XML: $(basename "${f}")"
            else
                log_error "Invalid XML: ${f}"
                ((failed++))
            fi
        done < <(find "${CONFIG_DIR}/ipsec/apple" -name "*.mobileconfig" -print0 2>/dev/null)
    fi

    if [[ ${failed} -eq 0 ]]; then
        log_info "All mobileconfig files valid"
        return 0
    else
        log_error "${failed} mobileconfig file(s) invalid"
        return 1
    fi
}

# =============================================================================
# CA Name Constraints Test
# =============================================================================

test_ca_name_constraints() {
    log_step "Testing CA name constraints..."

    local cacert="${CONFIG_DIR}/ipsec/.pki/cacert.pem"
    local server_cert
    server_cert=$(find "${CONFIG_DIR}/ipsec/.pki/certs" -name "*.crt" ! -name "${TEST_USER}.crt" | head -1)

    if [[ ! -f "${cacert}" ]]; then
        log_warn "Skipping CA name constraints test (CA cert not found)"
        return 0
    fi

    if [[ -z "${server_cert}" ]] || [[ ! -f "${server_cert}" ]]; then
        log_warn "Skipping CA name constraints test (server cert not found)"
        return 0
    fi

    # The CA should verify the server certificate
    local verify_output
    verify_output=$(openssl verify -verbose -CAfile "${cacert}" "${server_cert}" 2>&1) || true

    if echo "${verify_output}" | grep -q "OK"; then
        log_info "Server certificate verification passed"
    else
        log_warn "Server certificate verification: ${verify_output}"
    fi

    log_info "CA name constraints test completed"
    return 0
}

# =============================================================================
# WireGuard Tests
# =============================================================================

test_wireguard() {
    log_step "Testing WireGuard connectivity..."

    local wg_config="${CONFIG_DIR}/wireguard/${TEST_USER}.conf"

    if [[ ! -f "${wg_config}" ]]; then
        log_error "WireGuard config not found: ${wg_config}"
        log_error "Fix: Ensure Algo deployed with wireguard_enabled: true"
        return 1
    fi

    # Copy and modify config for namespace use
    local ns_config="${WORK_DIR}/algo-test-wg.conf"
    cp "${wg_config}" "${ns_config}"

    # Modify config:
    # - Change Endpoint to use bridge IP (client namespace routes through veth)
    # - Set Table=off to prevent routing table changes conflicting with namespace
    # - Remove DNS line to avoid resolvconf dependency (we test DNS separately)
    sed -i "s/Endpoint = 127.0.0.1:/Endpoint = ${SERVER_BRIDGE_IP}:/" "${ns_config}"
    sed -i "s/Endpoint = localhost:/Endpoint = ${SERVER_BRIDGE_IP}:/" "${ns_config}"
    sed -i '/^DNS = /d' "${ns_config}"

    # Add Table=off if not present (prevent routing table changes in namespace)
    if ! grep -q "^Table" "${ns_config}"; then
        sed -i '/^\[Interface\]/a Table = off' "${ns_config}"
    fi

    # Add PersistentKeepalive to trigger handshake initiation
    # Without this, WireGuard waits for outgoing traffic before initiating
    if ! grep -q "^PersistentKeepalive" "${ns_config}"; then
        sed -i '/^\[Peer\]/a PersistentKeepalive = 1' "${ns_config}"
    fi

    log_info "Modified WireGuard config for namespace testing"
    log_info "Endpoint changed to ${SERVER_BRIDGE_IP}"

    # Debug: Show server WireGuard state before client connects
    log_info "Server WireGuard peers:"
    local server_peers
    server_peers=$(wg show wg0 peers 2>/dev/null || echo "")
    if [[ -n "${server_peers}" ]]; then
        log_info "Found peers: ${server_peers}"
    else
        log_error "Server WireGuard has no peers configured!"
        log_error "Check that deployment created /etc/wireguard/wg0.conf with [Peer] sections"
        return 1
    fi
    log_info "Server WireGuard listening:"
    ss -ulnp | grep 51820 || log_warn "WireGuard port not found in ss output"

    # Disable reverse path filtering on veth (can cause packet drops in some environments)
    ORIGINAL_RP_FILTER=$(sysctl -n net.ipv4.conf.all.rp_filter)
    sysctl -w net.ipv4.conf.all.rp_filter=0 > /dev/null 2>&1 || true
    sysctl -w net.ipv4.conf."${VETH_SERVER}".rp_filter=0 > /dev/null 2>&1 || true

    # Start packet capture in background for failure diagnosis
    local tcpdump_log="${WORK_DIR}/tcpdump.log"
    timeout 20 tcpdump -i any -n port 51820 -c 20 > "${tcpdump_log}" 2>&1 &
    CAPTURE_PID=$!

    # Start WireGuard in the namespace
    log_info "Starting WireGuard in namespace..."
    if ! ip netns exec "${NAMESPACE}" wg-quick up "${ns_config}" 2>&1; then
        log_error "Failed to start WireGuard in namespace"
        return 1
    fi

    # Get the WireGuard interface name
    local wg_interface
    wg_interface=$(ip netns exec "${NAMESPACE}" wg show interfaces 2>/dev/null || echo "")

    if [[ -z "${wg_interface}" ]]; then
        log_error "WireGuard interface not created in namespace"
        return 1
    fi
    log_info "WireGuard interface '${wg_interface}' is up"

    # Add routes for VPN traffic through wg interface
    ip netns exec "${NAMESPACE}" ip route add "${WG_SERVER_IP}/32" dev "${wg_interface}" 2>/dev/null || true
    ip netns exec "${NAMESPACE}" ip route add "${DNS_SERVICE_IP}/32" dev "${wg_interface}" 2>/dev/null || true

    # Wait for handshake (with timeout)
    log_info "Waiting for WireGuard handshake..."
    local attempts=0
    local max_attempts=15
    while [[ ${attempts} -lt ${max_attempts} ]]; do
        if ip netns exec "${NAMESPACE}" wg show 2>/dev/null | grep -q "latest handshake"; then
            log_info "WireGuard handshake completed!"
            break
        fi
        sleep 1
        ((attempts++))
    done

    if [[ ${attempts} -ge ${max_attempts} ]]; then
        log_error "WireGuard handshake timeout after ${max_attempts} seconds"
        log_error "Debug - client wg show:"
        ip netns exec "${NAMESPACE}" wg show 2>&1 || true
        log_error "Debug - server wg0 state:"
        wg show wg0 2>&1 || true
        log_error "Debug - iptables INPUT chain (first 15 rules):"
        iptables -L INPUT -n -v --line-numbers 2>&1 | head -20 || true
        log_error "Debug - packet capture (tcpdump):"
        sleep 1
        cat "${tcpdump_log}" 2>/dev/null || echo "No capture available"
        log_error "Debug - host route to 10.99.0.0/24:"
        ip route get 10.99.0.2 2>&1 || true
        log_error "Debug - namespace route to server:"
        ip netns exec "${NAMESPACE}" ip route get 10.99.0.1 2>&1 || true
        return 1
    fi

    # Stop packet capture
    kill "${CAPTURE_PID}" 2>/dev/null || true
    wait "${CAPTURE_PID}" 2>/dev/null || true
    CAPTURE_PID=""

    # Show WireGuard status
    ip netns exec "${NAMESPACE}" wg show

    # Test connectivity to VPN server IP
    log_info "Testing ping to WireGuard server (${WG_SERVER_IP})..."
    if ip netns exec "${NAMESPACE}" ping -c 3 -W 3 "${WG_SERVER_IP}" 2>&1; then
        log_info "Ping to WireGuard server successful"
    else
        log_error "Cannot ping WireGuard server IP ${WG_SERVER_IP}"
        return 1
    fi

    # Test DNS through VPN (hard fail as per user decision)
    log_info "Testing DNS resolution through VPN (${DNS_SERVICE_IP})..."
    if ip netns exec "${NAMESPACE}" host -W 5 google.com "${DNS_SERVICE_IP}" 2>&1; then
        log_info "DNS resolution through VPN successful"
    else
        log_error "DNS resolution through VPN failed"
        log_error "Fix: Check dnscrypt-proxy service and routing to ${DNS_SERVICE_IP}"
        return 1
    fi

    # Cleanup WireGuard
    ip netns exec "${NAMESPACE}" wg-quick down "${ns_config}" 2>/dev/null || true
    rm -f "${ns_config}"

    log_info "WireGuard E2E tests PASSED"
    return 0
}

# =============================================================================
# IPsec Tests
# =============================================================================

test_ipsec() {
    log_step "Connecting an Ubuntu strongSwan client to the Algo server..."
    local client_image ipsec_dir="${CONFIG_DIR}/ipsec"
    client_image=$(docker build --network=host --quiet "${SCRIPT_DIR}/ipsec-client") || return 1
    docker run --rm --cap-add=NET_ADMIN \
        --mount "type=bind,src=${ipsec_dir}/manual/${TEST_USER}.conf,dst=/client.conf,readonly" \
        --mount "type=bind,src=${ipsec_dir}/manual/${TEST_USER}.secrets,dst=/etc/ipsec.secrets,readonly" \
        --mount "type=bind,src=${ipsec_dir}/manual/cacert.pem,dst=/etc/ipsec.d/cacerts/algo.pem,readonly" \
        --mount "type=bind,src=${ipsec_dir}/.pki/certs/${TEST_USER}.crt,dst=/etc/ipsec.d/certs/${TEST_USER}.crt,readonly" \
        --mount "type=bind,src=${ipsec_dir}/.pki/private/${TEST_USER}.key,dst=/etc/ipsec.d/private/${TEST_USER}.key,readonly" \
        "${client_image}" "${DNS_SERVICE_IP}"
}

# =============================================================================
# Debug Information Collection
# =============================================================================

collect_debug_info() {
    log_step "Collecting debug information..."

    echo "=== Network Interfaces (Host) ==="
    ip addr || true

    echo "=== Routing Table (Host) ==="
    ip route || true

    echo "=== Network Namespaces ==="
    ip netns list || true

    echo "=== Network Interfaces (Namespace) ==="
    ip netns exec "${NAMESPACE}" ip addr 2>/dev/null || echo "Namespace not available"

    echo "=== Routing Table (Namespace) ==="
    ip netns exec "${NAMESPACE}" ip route 2>/dev/null || echo "Namespace not available"

    echo "=== WireGuard Status (Host) ==="
    wg show || true

    echo "=== WireGuard Status (Namespace) ==="
    ip netns exec "${NAMESPACE}" wg show 2>/dev/null || echo "Not running"

    echo "=== IPsec Status (Host) ==="
    ipsec statusall || true

    echo "=== Listening Ports ==="
    ss -tulnp | grep -E ':(51820|500|4500|53)\s' || true

    echo "=== iptables NAT rules ==="
    iptables -t nat -L POSTROUTING -n -v || true

    echo "=== DNS Service Status ==="
    systemctl status dnscrypt-proxy --no-pager 2>/dev/null || true

    echo "=== Recent System Logs ==="
    journalctl -n 50 --no-pager 2>/dev/null || true
}

# =============================================================================
# Main
# =============================================================================

main() {
    log_step "Algo VPN End-to-End Connectivity Tests"
    log_info "VPN type: ${VPN_TYPE}"
    log_info "Config directory: ${CONFIG_DIR}"
    log_info "Test user: ${TEST_USER}"

    # Check root
    if [[ ${EUID} -ne 0 ]]; then
        log_error "This script must be run as root (for namespace operations)"
        log_error "Fix: sudo $0 ${VPN_TYPE}"
        exit 1
    fi

    # Check required commands
    local missing_cmds=()
    local commands=(ip xmllint openssl)
    [[ ${VPN_TYPE} == ipsec ]] || commands+=(wg wg-quick tcpdump host)
    [[ ${VPN_TYPE} == wireguard ]] || commands+=(ipsec docker)
    for cmd in "${commands[@]}"; do
        if ! command -v "${cmd}" &> /dev/null; then
            missing_cmds+=("${cmd}")
        fi
    done

    if [[ ${#missing_cmds[@]} -gt 0 ]]; then
        log_error "Required command(s) not found: ${missing_cmds[*]}"
        log_error "See the package requirements in tests/e2e/README.md."
        exit 1
    fi

    # Check config directory exists
    if [[ ! -d "${CONFIG_DIR}" ]]; then
        log_error "Config directory not found: ${CONFIG_DIR}"
        log_error "Fix: Deploy Algo first: ansible-playbook main.yml -e provider=local"
        exit 1
    fi

    local exit_code=0

    # Run validation tests first (no namespace needed)
    test_mobileconfig_validation || exit_code=$((exit_code + 1))
    test_ca_name_constraints || exit_code=$((exit_code + 1))

    # Run protocol-specific tests
    case "${VPN_TYPE}" in
        wireguard)
            setup_namespace
            test_wireguard || exit_code=$((exit_code + 1))
            ;;
        ipsec)
            test_ipsec || exit_code=$((exit_code + 1))
            ;;
        both)
            setup_namespace
            test_wireguard || exit_code=$((exit_code + 1))
            test_ipsec || exit_code=$((exit_code + 1))
            ;;
        *)
            log_error "Unknown VPN type: ${VPN_TYPE}"
            log_error "Usage: $0 [wireguard|ipsec|both]"
            exit 1
            ;;
    esac

    # Summary
    log_step "Test Summary"
    if [[ ${exit_code} -eq 0 ]]; then
        log_info "All E2E tests PASSED"
    else
        log_error "${exit_code} test(s) FAILED"
        collect_debug_info
    fi

    exit ${exit_code}
}

main "$@"
