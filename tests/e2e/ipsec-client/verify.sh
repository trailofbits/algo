#!/usr/bin/env bash
set -euo pipefail

dns_server=${1:?Pass the VPN DNS address}
gateway=$(ip -4 route show default | awk '{ print $3; exit }')
# Reach the server over the Docker bridge and retain the signed rightid.
sed "s/^    right=.*/    right=${gateway}/" /client.conf > /etc/ipsec.conf
connection=$(awk '$1 == "conn" { print $2; exit }' /etc/ipsec.conf)

ipsec start
for ((i=0; i<20; i++)); do
    [[ -S /run/charon.ctl ]] && break
    sleep 1
done
timeout 45 ipsec up "${connection}"
status=$(ipsec status "${connection}")
grep 'ESTABLISHED' <<< "${status}"
grep 'INSTALLED, TUNNEL' <<< "${status}"

# Bind DNS to the address covered by the negotiated outbound IPsec policy.
client_ip=$(ip -4 xfrm policy list dir out | awk '
    $1 == "src" && $3 == "dst" && $4 == "0.0.0.0/0" { split($2, address, "/"); print address[1]; exit }
')
test -n "${client_ip}"
dig -b "${client_ip}" +tries=1 +timeout=6 +short "@${dns_server}" example.com A | grep -E '^[0-9]+\.'
echo "IPsec client resolved DNS through the tunnel"
