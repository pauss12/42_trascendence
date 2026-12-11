#!/bin/sh
# Runs before Nginx starts (official image: /docker-entrypoint.d/).
# Creates a self-signed TLS certificate valid for localhost, 127.0.0.1 and
# the host LAN IP (HOST_IP, detected by `make up`), so a second computer on
# the network can open https://<HOST_IP>:8443.
#
# The certificate is kept in the nginx_certs volume and only recreated when
# it is missing, about to expire, or HOST_IP changed.
set -eu

dir=/etc/nginx/certs
crt="$dir/server.crt"
key="$dir/server.key"

san="DNS:localhost,IP:127.0.0.1"
if [ -n "${HOST_IP:-}" ]; then
    # <HOST_IP>.nip.io: public name for the LAN IP, needed by Google sign-in.
    san="$san,IP:$HOST_IP,DNS:$HOST_IP.nip.io"
fi

mkdir -p "$dir"

if [ -s "$crt" ] && [ -s "$key" ] \
    && [ "$(cat "$dir/san.txt" 2>/dev/null)" = "$san" ] \
    && openssl x509 -in "$crt" -noout -checkend 86400 >/dev/null; then
    echo "gen-cert: reusing certificate for $san"
    exit 0
fi

echo "gen-cert: creating self-signed certificate for $san"
openssl req -x509 -nodes -newkey rsa:2048 -days 365 \
    -subj "/CN=localhost" \
    -addext "subjectAltName=$san" \
    -keyout "$key" -out "$crt" 2>/dev/null
chmod 600 "$key"
echo "$san" > "$dir/san.txt"
