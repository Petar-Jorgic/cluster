#!/usr/bin/env bash
# Erzeugt secrets-sealedsecret.yaml mit Telegram-Token, Anthropic-API-Key und
# den erlaubten Telegram-User-IDs. Die Werte werden verdeckt abgefragt und
# landen weder in der Shell-History noch im Repo, nur verschluesselt.
set -euo pipefail
cd "$(dirname "$0")"

read -rsp "Telegram-Bot-Token (von @BotFather): " TG; echo
read -rsp "Anthropic-API-Key (sk-ant-...): " AK; echo
read -rp  "Deine Telegram-User-ID (von @userinfobot), mehrere mit Komma: " IDS

[[ "$TG" =~ ^[0-9]+:[A-Za-z0-9_-]{30,}$ ]] || { echo "Das sieht nicht nach einem Bot-Token aus." >&2; exit 1; }
[[ "$AK" == sk-ant-* ]] || { echo "Der API-Key sollte mit sk-ant- beginnen." >&2; exit 1; }
[[ "$IDS" =~ ^[0-9]+(,[0-9]+)*$ ]] || { echo "User-IDs: nur Zahlen, mit Komma getrennt." >&2; exit 1; }

kubectl create secret generic ops-bot-secrets --namespace ops-bot \
  --from-literal=TELEGRAM_BOT_TOKEN="$TG" \
  --from-literal=ANTHROPIC_API_KEY="$AK" \
  --from-literal=ALLOWED_USER_IDS="$IDS" \
  --dry-run=client -o yaml \
  | kubeseal --format yaml \
      --controller-namespace kube-system --controller-name sealed-secrets-controller \
  > secrets-sealedsecret.yaml

unset TG AK IDS
echo "Fertig: $(pwd)/secrets-sealedsecret.yaml"
