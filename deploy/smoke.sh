#!/usr/bin/env bash
# Public smoke test of a running installation, from outside the server's loopback.
#   deploy/smoke.sh https://<DOMAIN>
# Checks: API health, the Mini App shell and its security headers, SPA deep links,
# that the API refuses requests without Telegram initData, and that the webhook path
# does not answer a guessed path (the secret header is checked by the bot itself).
# Sends nothing to Telegram.
set -uo pipefail
BASE=${1:?base url required, e.g. https://shop.example.com}
BASE=${BASE%/}
fail=0

check() {  # check <label> <expected-code> <curl args...>
  local label=$1 want=$2; shift 2
  local got
  got=$(curl -s -o /dev/null -m 10 -w '%{http_code}' "$@")
  if [[ $got == "$want" ]]; then
    printf 'ok    %-44s %s\n' "$label" "$got"
  else
    printf 'FAIL  %-44s %s (want %s)\n' "$label" "$got" "$want"
    fail=1
  fi
}

check "API health"                           200 "$BASE/api/health"
check "Mini App shell"                       200 "$BASE/"
check "SPA deep link falls back to the shell" 200 "$BASE/catalog"
check "API without initData is refused"      401 "$BASE/api/v1/me"
check "unknown webhook path is refused"      404 -X POST "$BASE/tg-not-the-secret" -d "{}"

headers=$(curl -s -D - -o /dev/null -m 10 "$BASE/")
for h in content-security-policy strict-transport-security x-content-type-options; do
  if grep -qi "^$h:" <<<"$headers"; then
    printf 'ok    %-44s present\n' "header $h"
  else
    printf 'FAIL  %-44s missing\n' "header $h"
    fail=1
  fi
done
exit $fail
