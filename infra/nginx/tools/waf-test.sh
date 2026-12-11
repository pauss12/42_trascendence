#!/usr/bin/env bash
set -euo pipefail

BASE="${1:-https://localhost:8443}"
PASS=0
FAIL=0
COOKIE_JAR=$(mktemp)
BIG_BODY=$(mktemp)

trap 'rm -f "$COOKIE_JAR" "$BIG_BODY"' EXIT

check() {
    local name="$1"
    local expected="$2"
    local actual="$3"
    if [[ "$expected" == *"$actual"* ]]; then
        printf "PASS  %-38s expected=%-10s actual=%s\n" "$name" "$expected" "$actual"
        PASS=$((PASS + 1))
    else
        printf "FAIL  %-38s expected=%-10s actual=%s\n" "$name" "$expected" "$actual"
        FAIL=$((FAIL + 1))
    fi
}

status_of() {
    curl -k -s -o /dev/null -w "%{http_code}" "$@" || true
}

echo "=== Normal traffic checks ($BASE) ==="

code=$(status_of "$BASE/")
check "GET / (SPA)" "200" "$code"

csrf_json=$(curl -k -s -c "$COOKIE_JAR" "$BASE/api/auth/csrf/")
csrf_token=$(printf '%s' "$csrf_json" | sed -n 's/.*"token"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')
check "GET /api/auth/csrf/" "200" "$(status_of -b "$COOKIE_JAR" "$BASE/api/auth/csrf/")"

uid="waf$(($(date +%s) % 100000000))"
reg_body=$(printf '{"email":"%s@test.dev","username":"%s","password":"Pass!@#123'\''OR"}' "$uid" "$uid")
code=$(status_of -b "$COOKIE_JAR" -c "$COOKIE_JAR" -X POST \
    -H "Origin: $BASE" \
    -H "Content-Type: application/json" \
    -H "X-CSRFToken: $csrf_token" \
    -d "$reg_body" \
    "$BASE/api/auth/register/")
check "POST /api/auth/register/ (normal)" "201" "$code"

csrf_json=$(curl -k -s -b "$COOKIE_JAR" -c "$COOKIE_JAR" "$BASE/api/auth/csrf/")
csrf_token=$(printf '%s' "$csrf_json" | sed -n 's/.*"token"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')

login_body=$(printf '{"email":"%s@test.dev","password":"Pass!@#123'\''OR"}' "$uid")
code=$(status_of -b "$COOKIE_JAR" -c "$COOKIE_JAR" -X POST \
    -H "Origin: $BASE" \
    -H "Content-Type: application/json" \
    -H "X-CSRFToken: $csrf_token" \
    -d "$login_body" \
    "$BASE/api/auth/login/")
check "POST /api/auth/login/ (normal)" "200" "$code"

csrf_json=$(curl -k -s -b "$COOKIE_JAR" -c "$COOKIE_JAR" "$BASE/api/auth/csrf/")
csrf_token=$(printf '%s' "$csrf_json" | sed -n 's/.*"token"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')

match_out=$(curl -k -s -w '\n%{http_code}' -b "$COOKIE_JAR" -c "$COOKIE_JAR" -X POST \
    -H "Origin: $BASE" \
    -H "Content-Type: application/json" \
    -H "X-CSRFToken: $csrf_token" \
    -d '{"difficulty":"easy"}' \
    "$BASE/api/matches/")
match_code=$(printf '%s\n' "$match_out" | tail -n1)
match_resp=$(printf '%s\n' "$match_out" | sed '$d')
match_id=$(printf '%s' "$match_resp" | sed -n 's/.*"id"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' | head -n1)
if [ "$match_code" = "201" ] && [ -n "$match_id" ]; then
    check "POST /api/matches/ (create AI)" "201" "$match_code"
    ap_resp=$(curl -k -s -b "$COOKIE_JAR" -X POST \
        -H "Origin: $BASE" \
        -H "Content-Type: application/json" \
        -H "X-CSRFToken: $csrf_token" \
        "$BASE/api/matches/${match_id}/auto-place/")
    placements=$(printf '%s' "$ap_resp" | sed -n 's/.*"placements"[[:space:]]*:[[:space:]]*\(\[.*\]\).*/\1/p')
    code=$(status_of -b "$COOKIE_JAR" -X POST \
        -H "Origin: $BASE" \
        -H "Content-Type: application/json" \
        -H "X-CSRFToken: $csrf_token" \
        -d "{\"placements\":${placements}}" \
        "$BASE/api/matches/${match_id}/place-ships/")
    check "POST /api/matches/$match_id/place-ships/" "200" "$code"

    code=$(status_of -b "$COOKIE_JAR" -X POST \
        -H "Origin: $BASE" \
        -H "Content-Type: application/json" \
        -H "X-CSRFToken: $csrf_token" \
        -d '{"row":0,"col":0,"turn_number":1}' \
        "$BASE/api/matches/${match_id}/fire/")
    check "POST /api/matches/$match_id/fire/" "200" "$code"
else
    check "POST /api/matches/ (create AI)" "201" "$match_code"
fi

remote_out=$(curl -k -s -w '\n%{http_code}' -b "$COOKIE_JAR" -X POST \
    -H "Origin: $BASE" \
    -H "Content-Type: application/json" \
    -H "X-CSRFToken: $csrf_token" \
    "$BASE/api/matches/remote/")
remote_code=$(printf '%s\n' "$remote_out" | tail -n1)
remote_resp=$(printf '%s\n' "$remote_out" | sed '$d')
remote_id=$(printf '%s' "$remote_resp" | sed -n 's/.*"id"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' | head -n1)
if [ "$remote_code" = "201" ] && [ -n "$remote_id" ]; then
    ws_code=$(status_of --max-time 2 --http1.1 -b "$COOKIE_JAR" \
        -H "Connection: Upgrade" \
        -H "Upgrade: websocket" \
        -H "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" \
        -H "Sec-WebSocket-Version: 13" \
        -H "Origin: $BASE" \
        "$BASE/ws/matches/${remote_id}/")
    check "WS /ws/matches/$remote_id/ handshake" "101" "$ws_code"
else
    check "POST /api/matches/remote/" "201" "$remote_code"
fi

code=$(status_of -b "$COOKIE_JAR" -X POST \
    -H "Origin: $BASE" \
    -H "Content-Type: application/json" \
    -H "X-CSRFToken: $csrf_token" \
    -d '{"password":"Pass!@#123'\''OR","code":"000000"}' \
    "$BASE/api/auth/2fa/disable/")
check "POST /api/auth/2fa/disable/ (normal)" "409" "$code"

code=$(status_of -b "$COOKIE_JAR" -X POST \
    -H "Origin: $BASE" \
    -H "Content-Type: application/json" \
    -H "X-CSRFToken: $csrf_token" \
    -d '{"password":"Pass!@#123'\''OR","confirm":true}' \
    "$BASE/api/account/delete/")
check "POST /api/account/delete/ (normal)" "204" "$code"

check "GET /grafana/api/health" "200" "$(status_of "$BASE/grafana/api/health")"
check "GET /kibana/" "200 302" "$(status_of "$BASE/kibana/")"

echo ""
echo "=== WAF attack & hardening checks ==="

check "SQL injection (query)" "403" \
    "$(status_of "$BASE/api/matches/?id=1'%20OR%20'1'='1")"

check "XSS (register username)" "403" \
    "$(status_of -X POST -H "Content-Type: application/json" \
        -d '{"email":"xss@test.dev","username":"<script>alert(1)</script>","password":"Pass-12345678"}' \
        "$BASE/api/auth/register/")"

check "Path traversal (/api/../../etc/passwd)" "400 403" \
    "$(status_of --path-as-is "$BASE/api/../../etc/passwd")"

check "Path traversal (/?f=../../etc/passwd)" "403" \
    "$(status_of "$BASE/?f=../../etc/passwd")"

check "Command injection" "403" \
    "$(status_of "$BASE/?q=;cat%20/etc/passwd")"

check "Scanner UA (Nikto)" "403" \
    "$(status_of -A "Nikto" "$BASE/")"

check "Scanner UA (sqlmap)" "403" \
    "$(status_of -A "sqlmap" "$BASE/")"

check "Protocol abuse (TRACE)" "403 405" \
    "$(status_of -X TRACE "$BASE/")"

check "Protocol abuse (unknown method)" "403 405" \
    "$(status_of -X FOOBAR "$BASE/")"

check "Protocol abuse (HTTP/1.0)" "403" \
    "$(status_of --http1.0 "$BASE/")"

check "Leaked file probe (/.env)" "403" \
    "$(status_of "$BASE/.env")"

check "Leaked file probe (/.git/config)" "403" \
    "$(status_of "$BASE/.git/config")"

head -c 2097152 /dev/zero | tr '\0' 'a' > "$BIG_BODY"
check "Oversized body (2 MB)" "413" \
    "$(status_of -X POST -H "Content-Type: application/json" --data-binary @"$BIG_BODY" "$BASE/api/auth/login/")"

got_429="0"
for _ in $(seq 1 10); do
    code=$(status_of -X POST -H "Content-Type: application/json" -d '{"email":"x@y.z","password":"bad"}' "$BASE/api/auth/login/")
    if [ "$code" = "429" ]; then
        got_429="429"
        break
    fi
done
check "Login brute force (rate limit)" "429" "$got_429"

echo ""
echo "Summary: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
