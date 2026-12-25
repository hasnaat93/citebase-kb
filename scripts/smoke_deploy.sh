#!/bin/sh
# Post-deploy smoke test with curl only. Usage: sh scripts/smoke_deploy.sh <base-url>
#
# Checks, in order:
#   1. /api/health lists the four roles, each with a non-zero chunk count.
#   2. A support search for the scenario question returns hits and none from KB-029.
#   3. The same search as compliance returns KB-029.
#   4. A nonsense query as support returns the standard not-found text.
#   5. / returns HTML. The hosted site serves public/ from the CDN; a local server only does it
#      when started with CITEBASE_DEV_STATIC=1.
# Every failed check is printed and the exit status is 1 if any failed.
#
# Example against a local server:
#   CITEBASE_DEV_STATIC=1 uv run python -m uvicorn index:app --port 8123 &
#   sh scripts/smoke_deploy.sh http://127.0.0.1:8123

set -u

if [ "$#" -ne 1 ] || [ -z "$1" ]; then
  echo "usage: sh scripts/smoke_deploy.sh <base-url>" >&2
  exit 2
fi
base=${1%/}

QUERY='Does%20an%208%20minute%20door-open%20alarm%20count%20as%20a%20temperature%20excursion%2C%20and%20must%20the%20customer%20be%20notified%3F'
NONSENSE='xqzv%20plorb%20wumpf%20grint'
NOT_FOUND='Not found in the documents searched.'

fails=0
body=$(mktemp) || exit 2
trap 'rm -f "$body"' EXIT INT TERM

pass() { echo "ok    $1"; }
fail() { echo "FAIL  $1"; fails=$((fails + 1)); }

# fetch <path>: body to $body, prints the HTTP status and the content type.
fetch() {
  curl -sS --max-time 30 --retry 3 --retry-delay 2 -o "$body" \
    -w '%{http_code} %{content_type}' "$base$1" 2>/dev/null || echo "000 none"
}

# 1. health
out=$(fetch /api/health)
status=${out%% *}
if [ "$status" != "200" ]; then
  fail "health: HTTP $status"
else
  missing=""
  for role in support engineer ops_manager compliance; do
    grep -q "\"roles_loaded\":\[[^]]*\"$role\"" "$body" || missing="$missing $role(not loaded)"
    grep -q "\"chunk_counts\":{[^}]*\"$role\":[1-9][0-9]*" "$body" || missing="$missing $role(no chunks)"
  done
  if [ -n "$missing" ]; then fail "health:$missing"; else pass "health: four roles, chunk counts above zero"; fi
fi

# 2. support sees evidence, never the restricted contract
out=$(fetch "/api/search?role=support&q=$QUERY")
status=${out%% *}
if [ "$status" != "200" ]; then
  fail "support search: HTTP $status"
else
  if grep -q '"hits":\[{' "$body" && grep -q '"not_found":false' "$body"; then
    pass "support search returns hits"
  else
    fail "support search returned no hits"
  fi
  if grep -q 'KB-029' "$body"; then fail "support search contains KB-029"; else pass "support search has no KB-029"; fi
fi

# 3. compliance sees it
out=$(fetch "/api/search?role=compliance&q=$QUERY")
status=${out%% *}
if [ "$status" != "200" ]; then
  fail "compliance search: HTTP $status"
elif grep -q '"doc_id":"KB-029"' "$body"; then
  pass "compliance search returns KB-029"
else
  fail "compliance search does not return KB-029"
fi

# 4. nonsense as support gives the standard not-found text
out=$(fetch "/api/search?role=support&q=$NONSENSE")
status=${out%% *}
if [ "$status" != "200" ]; then
  fail "nonsense search: HTTP $status"
elif grep -q '"hits":\[\]' "$body" && grep -q "\"note\":\"$NOT_FOUND\"" "$body"; then
  pass "nonsense search gives the standard not-found text"
else
  fail "nonsense search did not give the standard not-found text"
fi

# 5. the page
out=$(fetch /)
status=${out%% *}
type=${out#* }
case "$type" in
  text/html*)
    if [ "$status" = "200" ] && grep -qi '<html' "$body"; then
      pass "/ returns HTML"
    else
      fail "/ returned HTTP $status without an <html> tag"
    fi
    ;;
  *) fail "/ returned HTTP $status with content type '$type', not HTML" ;;
esac

if [ "$fails" -gt 0 ]; then
  echo "$fails check(s) failed"
  exit 1
fi
echo "all checks passed"
