"""Leitet Cluster-Meldungen an Telegram weiter (Ersatz fuer Gotify).

POST /message       {"title": ..., "message": ..., "priority": 0-10}  (Gotify-Format)
POST /alertmanager  Alertmanager-Webhook
GET  /healthz

Nur Standardbibliothek, damit der Pod ohne pip-Install sofort startet.
"""
import json
import logging
import os
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
LIMIT = 4000  # Telegram erlaubt 4096 Zeichen pro Nachricht

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("telegram-notify")


def send(text: str, quiet: bool = False) -> None:
    """Schickt text an Telegram, laengere Texte in mehreren Teilen."""
    for i in range(0, len(text), LIMIT):
        body = json.dumps({
            "chat_id": CHAT_ID,
            "text": text[i:i + LIMIT],
            "disable_notification": quiet,
            "link_preview_options": {"is_disabled": True},
        }).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=body,
            headers={"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=15).read()
        except urllib.error.HTTPError as e:
            # Fehlertext ohne URL loggen, die URL enthaelt den Token
            raise RuntimeError(f"Telegram HTTP {e.code}: {e.read()[:300]!r}") from None
        except OSError as e:
            raise RuntimeError(f"Telegram nicht erreichbar: {type(e).__name__}") from None


def from_gotify(data: dict) -> tuple[str, bool]:
    prio = int(data.get("priority") or 5)
    icon = "🔴" if prio >= 8 else "ℹ️" if prio <= 3 else "🔔"
    title = str(data.get("title") or "Meldung")
    return f"{icon} {title}\n\n{data.get('message', '')}".strip(), prio <= 3


def from_alertmanager(data: dict) -> tuple[str, bool]:
    parts = []
    for a in data.get("alerts", []):
        lab, ann = a.get("labels", {}), a.get("annotations", {})
        resolved = a.get("status") == "resolved"
        sev = lab.get("severity", "")
        icon = "✅" if resolved else "🔴" if sev == "critical" else "🟠"
        # "job" ist bei Prometheus der Scrape-Job, nicht der Kubernetes-Job. Bei
        # Alarmen aus kube-state-metrics ohne eigenes pod-Label steht in "pod" der
        # kube-state-metrics-Pod selbst; der ist dann nicht gemeint.
        keys = ["job_name", "cronjob", "deployment", "statefulset", "daemonset",
                "persistentvolumeclaim", "pod", "node"]
        if lab.get("container") == "kube-state-metrics":
            keys.remove("pod")
        obj = next((lab[k] for k in keys if lab.get(k)), "")
        where = " / ".join(x for x in (lab.get("namespace"), obj) if x)
        head = f"{icon} {lab.get('alertname', 'Alarm')}" + (f" [{sev}]" if sev else "")
        if resolved:
            head += " erledigt"
        text = ann.get("summary") or ann.get("description") or ann.get("message") or ""
        parts.append("\n".join(x for x in (head, where, text) if x))
    return "\n\n".join(parts) or "Alertmanager-Meldung ohne Alarme", False


class Handler(BaseHTTPRequestHandler):
    def _reply(self, code: int, text: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(text.encode())

    def do_GET(self):
        self._reply(200 if self.path == "/healthz" else 404, "ok\n")

    def do_POST(self):
        path = self.path.split("?", 1)[0]  # ?token=... von alten Gotify-Aufrufen ignorieren
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            if path == "/message":
                text, quiet = from_gotify(data)
            elif path == "/alertmanager":
                text, quiet = from_alertmanager(data)
            else:
                return self._reply(404, "unbekannter Pfad\n")
            send(text, quiet)
            log.info("gesendet %s: %s", path, text.splitlines()[0][:80])
            self._reply(200, "ok\n")
        except (ValueError, TypeError) as e:
            self._reply(400, f"ungueltige Anfrage: {e}\n")
        except RuntimeError as e:
            log.error("%s", e)
            self._reply(502, f"{e}\n")

    def log_message(self, *args):  # keine Zugriffslogs pro Anfrage
        pass


if __name__ == "__main__":
    log.info("telegram-notify lauscht auf :8080")
    ThreadingHTTPServer(("", 8080), Handler).serve_forever()
