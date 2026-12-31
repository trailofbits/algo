#!/usr/bin/env bash

set -euo pipefail
umask 077

METHOD="${1:-${METHOD:-cloud}}"
ONDEMAND_CELLULAR="${2:-${ONDEMAND_CELLULAR:-false}}"
ONDEMAND_WIFI="${3:-${ONDEMAND_WIFI:-false}}"
ONDEMAND_WIFI_EXCLUDE="${4:-${ONDEMAND_WIFI_EXCLUDE:-_null}}"
STORE_PKI="${5:-${STORE_PKI:-false}}"
DNS_ADBLOCKING="${6:-${DNS_ADBLOCKING:-false}}"
SSH_TUNNELING="${7:-${SSH_TUNNELING:-false}}"
ENDPOINT="${8:-${ENDPOINT:-localhost}}"
USERS="${9:-${USERS:-user1}}"
REPO_SLUG="${10:-${REPO_SLUG:-trailofbits/algo}}"
REPO_BRANCH="${11:-${REPO_BRANCH:-main}}"
EXTRA_VARS="${12:-${EXTRA_VARS:-placeholder=null}}"
ANSIBLE_EXTRA_ARGS="${13:-${ANSIBLE_EXTRA_ARGS:-}}"

installRequirements() {
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install \
    curl \
    git \
    python3 -y

  # Install uv
  curl -LsSf https://github.com/astral-sh/uv/releases/download/0.13.7/uv-installer.sh | sh
  export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
}

getAlgo() {
  [ ! -d "algo" ] && git clone "https://github.com/${REPO_SLUG}" -b "${REPO_BRANCH}" algo
  cd algo
}

publicIpFromInterface() {
  echo "Couldn't find a valid ipv4 address, using the first IP found on the interfaces as the endpoint."
  DEFAULT_INTERFACE="$(ip -4 route list match default | grep -Eo "dev .*" | awk '{print $2}')"
  ENDPOINT=$(ip -4 addr sh dev "$DEFAULT_INTERFACE" | grep -w inet | head -n1 | awk '{print $2}' | grep -oE '\b([0-9]{1,3}\.){3}[0-9]{1,3}\b')
  export ENDPOINT="${ENDPOINT}"
  echo "Using ${ENDPOINT} as the endpoint"
}

tryGetMetadata() {
  # Helper function to fetch metadata with retry
  local url="$1" headers="$2" response attempt

  # Try up to 2 times
  for attempt in 1 2; do
    if [ -n "$headers" ]; then
      response="$(curl --noproxy '*' -fsS --connect-timeout 5 --max-time "${METADATA_TIMEOUT}" -H "$headers" "$url" || true)"
    else
      response="$(curl --noproxy '*' -fsS --connect-timeout 5 --max-time "${METADATA_TIMEOUT}" "$url" || true)"
    fi

    # If we got a response, return it
    if [ -n "$response" ]; then
      echo "$response"
      return 0
    fi

    # Wait before retry (only on first attempt)
    [ $attempt -eq 1 ] && sleep 2
  done

  # Return empty string if all attempts failed
  echo ""
  return 1
}

ec2MetadataHeader() {
  local response token
  response=$(curl --noproxy '*' -sS --connect-timeout 2 --max-time "${METADATA_TIMEOUT}" \
    -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' \
    --write-out $'\n%{http_code}' http://169.254.169.254/latest/api/token 2>/dev/null) || return 1
  case "${response##*$'\n'}" in
  200)
    token=${response%$'\n'*}
    [[ -n $token && $token != *$'\n'* && $token != *$'\r'* ]] || return 1
    printf 'X-aws-ec2-metadata-token: %s' "$token"
    ;;
  404 | 405)
    # Some Lightsail images only support IMDSv1. Verify AWS before using it.
    [[ $(tryGetMetadata "http://169.254.169.254/latest/meta-data/services/domain" "") == amazonaws.com ]]
    ;;
  *) return 1 ;;
  esac
}

publicIpFromMetadata() {
  # Set default timeout from environment or use 20 seconds
  METADATA_TIMEOUT="${METADATA_TIMEOUT:-20}"

  local ec2_header
  if ec2_header=$(ec2MetadataHeader); then
    if ! ENDPOINT=$(tryGetMetadata "http://169.254.169.254/latest/meta-data/public-ipv4" "$ec2_header") ||
      [[ ! $ENDPOINT =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
      echo "EC2 returned no public IPv4 address. Supply the public VPN endpoint explicitly." >&2
      return 1
    fi
  elif [[ $(cat /sys/class/dmi/id/sys_vendor 2>/dev/null) == 'Amazon EC2' ]]; then
    echo "EC2 metadata is unavailable. Supply the public VPN endpoint explicitly." >&2
    return 1
  elif tryGetMetadata "http://169.254.169.254/metadata/v1/vendor-data" "" | grep DigitalOcean >/dev/null; then
    ENDPOINT="$(tryGetMetadata "http://169.254.169.254/metadata/v1/interfaces/public/0/ipv4/address" "")"
  elif host -t A -W 10 metadata.google.internal 127.0.0.53 >/dev/null; then
    ENDPOINT="$(tryGetMetadata "http://metadata.google.internal/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip" "Metadata-Flavor: Google")"
  elif test "$(tryGetMetadata "http://169.254.169.254/metadata/instance/compute/publisher/?api-version=2017-04-02&format=text" "Metadata:true")" = "Canonical"; then
    ENDPOINT="$(tryGetMetadata "http://169.254.169.254/metadata/instance/network/interface/0/ipv4/ipAddress/0/publicIpAddress?api-version=2017-04-02&format=text" "Metadata:true")"
  fi

  if echo "${ENDPOINT}" | grep -oE "\b([0-9]{1,3}\.){3}[0-9]{1,3}\b"; then
    export ENDPOINT="${ENDPOINT}"
    echo "Using ${ENDPOINT} as the endpoint"
  else
    publicIpFromInterface
  fi
}

deployAlgo() {
  getAlgo

  export ANSIBLE_LOCAL_TEMP="${HOME}/.ansible/tmp"
  export ANSIBLE_REMOTE_TEMP="${HOME}/.ansible/tmp"

  install -m 0600 /dev/null /var/log/algo.log

  local users_json
  local -a ansible_args
  read -r -a ansible_args <<<"--skip-tags debug ${ANSIBLE_EXTRA_ARGS//$'\n'/ }"
  users_json=$(python3 -c 'import json, sys; print(json.dumps({"users": sys.argv[1].split(",")}))' "$USERS")

  ./algo \
    -e provider=local \
    -e local_install_confirmed=true \
    -e "ondemand_cellular=${ONDEMAND_CELLULAR}" \
    -e "ondemand_wifi=${ONDEMAND_WIFI}" \
    -e "ondemand_wifi_exclude=${ONDEMAND_WIFI_EXCLUDE}" \
    -e "store_pki=${STORE_PKI}" \
    -e "dns_adblocking=${DNS_ADBLOCKING}" \
    -e "ssh_tunneling=${SSH_TUNNELING}" \
    -e "endpoint=$ENDPOINT" \
    -e "$users_json" \
    -e server=localhost \
    -e ssh_user=root \
    -e "${EXTRA_VARS}" \
    "${ansible_args[@]}" |
    tee /var/log/algo.log
}

# Bash leaves BASH_SOURCE empty when reading the installer from standard input.
if [[ ${BASH_SOURCE[0]:-$0} == "$0" ]]; then
  cd /opt/
  if [[ $METHOD == cloud && $ENDPOINT == localhost ]]; then
    publicIpFromMetadata
  fi
  installRequirements
  deployAlgo
fi
