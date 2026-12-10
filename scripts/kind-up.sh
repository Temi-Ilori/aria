#!/usr/bin/env bash
# Deploy ARIA to a local kind cluster. Safe to rerun: every step is idempotent.
#
#   scripts/kind-up.sh
#
# 1. creates the kind cluster "aria" if it doesn't exist
# 2. builds the three images for this machine's CPU and loads them into kind
# 3. creates the Secrets from .env (never written to disk or git)
# 4. applies k8s/overlays/kind and waits for Postgres and the dashboard
set -euo pipefail

cd "$(dirname "$0")/.."
CLUSTER=aria
NS=aria

[[ -f .env ]] || { echo "missing .env (copy .env.example and fill it in)" >&2; exit 1; }

# Read one KEY=value from .env without sourcing it (sourcing would execute it).
# Strips one pair of surrounding quotes, as docker compose does: KEY="abc" -> abc
env_value() {
  local v
  v="$(grep -E "^$1=" .env | tail -n1 | cut -d= -f2- | tr -d '\r' || true)"
  if [[ ${#v} -ge 2 && ( ( $v == \"*\" ) || ( $v == \'*\' ) ) ]]; then
    v="${v:1:${#v}-2}"
  fi
  printf '%s' "$v"
}

if ! kind get clusters | grep -qx "$CLUSTER"; then
  kind create cluster --name "$CLUSTER"
fi
kubectl config use-context "kind-$CLUSTER" >/dev/null

echo "==> building images"
docker compose --profile jobs build dashboard trader backtester

echo "==> loading images into kind"
kind load docker-image --name "$CLUSTER" \
  aria-dashboard:local aria-trader:local aria-backtester:local

echo "==> namespace and secrets"
kubectl apply -f k8s/base/namespace.yaml
pg_password="$(env_value POSTGRES_PASSWORD)"
[[ -n "$pg_password" && "$pg_password" != change-me ]] || {
  echo "set POSTGRES_PASSWORD in .env" >&2; exit 1; }

# "create --dry-run | apply" = create or update, without printing the values.
kubectl -n "$NS" create secret generic aria-postgres \
  --from-literal=password="$pg_password" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" create secret generic aria-broker \
  --from-literal=ALPACA_PAPER_KEY="$(env_value ALPACA_PAPER_KEY)" \
  --from-literal=ALPACA_SECRET_KEY="$(env_value ALPACA_SECRET_KEY)" \
  --from-literal=ANTHROPIC_API_KEY="$(env_value ANTHROPIC_API_KEY)" \
  --dry-run=client -o yaml | kubectl apply -f -

echo "==> applying manifests"
kubectl apply -k k8s/overlays/kind

# The image tag is always "local", so Kubernetes can't tell it changed:
# restart the dashboard so it picks up the image just loaded.
kubectl -n "$NS" rollout restart deployment/dashboard

kubectl -n "$NS" rollout status statefulset/postgres --timeout=180s
kubectl -n "$NS" rollout status deployment/dashboard --timeout=180s

cat <<EOF

ARIA is running on kind.
  dashboard:   kubectl -n $NS port-forward svc/dashboard 8080:80   -> http://127.0.0.1:8080
  trade now:   kubectl -n $NS create job --from=cronjob/trader trader-manual-\$(date +%s)
  backtest:    kubectl -n $NS create job --from=cronjob/backtester backtest-\$(date +%s)
  logs:        kubectl -n $NS logs -l app.kubernetes.io/name=trader --tail=50
  pause:       kubectl -n $NS patch cronjob trader -p '{"spec":{"suspend":true}}'
EOF
