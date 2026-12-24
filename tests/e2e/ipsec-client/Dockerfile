FROM ubuntu:24.04@sha256:562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    strongswan libstrongswan-standard-plugins iproute2 iptables dnsutils && \
    rm -rf /var/lib/apt/lists/*

COPY verify.sh /usr/local/bin/verify-ipsec
ENTRYPOINT ["/bin/bash", "/usr/local/bin/verify-ipsec"]
