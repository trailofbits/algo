FROM ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    strongswan libstrongswan-standard-plugins iproute2 iptables dnsutils && \
    rm -rf /var/lib/apt/lists/*

COPY verify.sh /usr/local/bin/verify-ipsec
ENTRYPOINT ["/bin/bash", "/usr/local/bin/verify-ipsec"]
