#!/bin/sh

set -eu

user_file=/run/secrets/prometheus_user
pass_file=/run/secrets/prometheus_password

if [ ! -r "$user_file" ] || [ ! -r "$pass_file" ]; then
    echo "create-prometheus-login: missing secret files in /run/secrets/" >&2
    exit 1
fi

PROMETHEUS_USER=$(cat "$user_file")
PROMETHEUS_PASSWORD=$(cat "$pass_file")

if [ -z "$PROMETHEUS_USER" ] || [ -z "$PROMETHEUS_PASSWORD" ]; then
    echo "create-prometheus-login: empty Prometheus credentials in /run/secrets/" >&2
    exit 1
fi

file=/etc/nginx/prometheus.htpasswd

# The password goes through stdin, never as a command-line argument.
hash=$(printf '%s' "$PROMETHEUS_PASSWORD" | openssl passwd -apr1 -stdin)
printf '%s:%s\n' "$PROMETHEUS_USER" "$hash" > "$file"

# Readable by the Nginx workers (user nginx), not by everyone.
chmod 600 "$file"
echo "create-prometheus-login: Prometheus login ready for user $PROMETHEUS_USER"
