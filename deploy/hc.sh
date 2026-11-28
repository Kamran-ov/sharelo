# healthchecks.io pings, sourced by backup.sh (sh, in the cron container) and autodeploy.sh
# (bash, on the host). Sourced, never run. See docs/ops.md "Alerts".
# shellcheck shell=sh

# hc_ping <url> <suffix> [body]: suffix "/start", "" (success) or "/fail". Empty url = no ping.
# Always returns 0: an alert that cannot be delivered must never fail the job it reports on.
hc_ping() {
  hc_url=$1
  hc_suffix=$2
  hc_body=$(printf '%s' "${3:-}" | head -c 200)
  [ -n "$hc_url" ] || return 0
  if ! curl -fsS -o /dev/null --max-time "${HC_MAX_TIME:-10}" --retry 2 --retry-max-time 20 \
    --data-raw "$hc_body" "$hc_url$hc_suffix" >/dev/null 2>&1; then
    echo "hc ping failed (${hc_suffix:-success})" >&2
  fi
  return 0
}
