# ops-bot

Telegram-Bot, mit dem ich bei Problemen im Cluster chatten kann. Er reicht die
Nachricht an Claude (Opus 5.5) weiter. Claude untersucht den Fehler mit
Werkzeugen und antwortet im Chat.

```
Telegram ──long polling──► ops-bot ──► Claude-API
                              │           │ Tool-Aufrufe
                              ▼           ▼
               Kubernetes-API (nur lesen), Prometheus, Sonarr/Radarr/Prowlarr-API (nur GET)
```

Der Bot holt die Nachrichten per Long Polling selbst ab. Es gibt also keinen
Ingress und keinen offenen Port, nur ausgehende Verbindungen zu
`api.telegram.org` und `api.anthropic.com`.

## Was er darf

Nur lesen. Der ServiceAccount (`rbac.yaml`) hat ausschliesslich `get/list/watch`:
Pods, Logs, Events, Nodes, Workloads, Ingresses, PVCs, Metriken und
ArgoCD-Applications. **Kein `exec`, keine Secrets, keine Schreibrechte.** Die
HTTP-Werkzeuge senden nur GET-Anfragen und dann nur an `*.svc`-Adressen im
Cluster bzw. an die drei *arr*-APIs.

Werkzeuge: `cluster_overview`, `list_pods`, `pod_logs`, `events`, `describe`,
`list_workloads`, `argocd_apps`, `prometheus_query`, `arr_api`, `http_get`.

Antworten darf nur, wer in `ALLOWED_USER_IDS` steht, und nur im privaten
Chat. Alle anderen Nachrichten werden stillschweigend ignoriert.

## Datenschutz

Was die Werkzeuge zurueckgeben, geht an die Claude-API: Logzeilen,
Release-Namen, Pod-Definitionen. Offensichtliche Zugangsdaten
(`apikey=…`, `token: …`, `Bearer …`, Env-Variablen mit PASS/TOKEN/KEY/SECRET im
Namen) werden vorher geschwaerzt. Diese Schwaerzung ist ein Filter und keine
Garantie.

## Inbetriebnahme

### 1. Telegram-Bot anlegen

In Telegram `@BotFather` anschreiben, `/newbot`, Namen vergeben, Token merken.
Danach `@userinfobot` anschreiben, er nennt die eigene User-ID.

### 2. Claude-API-Key

Das Max-Abo (5x) enthaelt 100 $ API-Guthaben im Monat. Abholen: auf claude.ai
unter Einstellungen > Abrechnung eine Claude-Console-Organisation verknuepfen.
Danach auf <https://platform.claude.com> einen API-Key anlegen. Unter
Limits zusaetzlich ein Monatslimit setzen. Das Guthaben gilt nicht fuer
Claude Code und verfaellt am Monatsende.

### 3. Versiegeln

```sh
./apps/ops-bot/seal-secrets.sh
```

Das Skript fragt Token, Key und User-ID verdeckt ab und schreibt
`secrets-sealedsecret.yaml`. Nur diese verschluesselte Datei kommt ins Repo.

`arr-keys-sealedsecret.yaml` (Sonarr/Radarr/Prowlarr-Keys) ist bereits
versiegelt. Aendert sich ein *arr*-Key, muss sie neu erzeugt werden, sonst
meldet das Werkzeug `arr_api` HTTP 401.

### 4. Committen

ArgoCD synct `argocd/ops-bot.yaml` automatisch. Danach dem Bot `/start` schicken.

## Bedienung

- Frage einfach drauflos: "Sonarr importiert nichts", "Wie geht's dem Cluster?",
  "Warum ist aniworld Degraded?"
- `/neu` startet ein neues Gespraech. Das passiert auch automatisch nach 4 Stunden
  Pause oder wenn der Verlauf ueber 200.000 Tokens waechst.
- `/kosten` zeigt Tokens und geschaetzte Kosten seit dem letzten Pod-Neustart.
- Waehrend der Bot arbeitet, zeigt eine Statusnachricht, welche Werkzeuge er
  gerade aufruft.

## Kosten

Opus 5.5 kostet 4 $ pro 1 Mio. Eingabe-Tokens und 20 $ pro 1 Mio.
Ausgabe-Tokens. Gecachte Eingabe kostet 0,20 $. Eine typische Fehlersuche mit
mehreren Werkzeugaufrufen liegt grob bei 10 bis 40 Cent. Ein billigeres Modell
laesst sich in `deployment.yaml` ueber `MODEL` setzen, z. B.
`claude-sonnet-5-5`. Die Preise in `/kosten` sind fest auf Opus eingestellt.

## Technik

- Kein eigenes Image: `python:3.13-slim` (multi-arch), der Init-Container
  installiert die gepinnten Pakete aus `requirements.txt`. Der Code liegt in
  einer ConfigMap. Eine Aenderung an `bot.py` loest dank Hash-Suffix einen
  Rollout aus.
- Immer genau eine Replica. Zwei Instanzen wuerden sich beim Polling
  gegenseitig die Nachrichten wegnehmen.
- Gespraeche liegen nur im Speicher. Ein Neustart beginnt frisch.
- Refusal-Fallback ist an (`fallbacks: "default"`). Lehnt Opus eine Anfrage ab,
  beantwortet die API sie mit einem anderen Modell.

## Lokal testen

```sh
python -m venv /tmp/venv && /tmp/venv/bin/pip install -r apps/ops-bot/requirements.txt
TELEGRAM_BOT_TOKEN=... ANTHROPIC_API_KEY=... ALLOWED_USER_IDS=... /tmp/venv/bin/python apps/ops-bot/bot.py
```

Lokal nutzt der Bot die eigene kubeconfig (also Admin-Rechte statt des
ServiceAccounts). Prometheus und die *arr*-APIs sind lokal nur per
`kubectl port-forward` und mit angepassten URLs erreichbar.
