from __future__ import annotations

import html
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .config import Settings
from .crm import CRMClient, CRMError
from .executor import Executor
from .store import ProposalStore


CSS = """
body{margin:0;font-family:Inter,Arial,sans-serif;background:#f6f4ef;color:#24231f}
header{background:#254f45;color:white;padding:18px 28px;display:flex;justify-content:space-between;align-items:center}
a{color:#24584d} .wrap{max-width:1180px;margin:0 auto;padding:24px}
.counts{display:flex;gap:10px;flex-wrap:wrap}.pill{background:#fff;border:1px solid #ddd5c7;border-radius:6px;padding:8px 12px}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid #ddd5c7}th,td{padding:10px;border-bottom:1px solid #eee8dc;text-align:left;vertical-align:top}th{font-size:12px;text-transform:uppercase;color:#6f695c}
.panel{background:#fff;border:1px solid #ddd5c7;border-radius:8px;padding:18px;margin:16px 0}pre{white-space:pre-wrap;overflow:auto;background:#20251f;color:#e8f2e9;padding:14px;border-radius:6px}
button{background:#2e5d50;color:white;border:0;border-radius:6px;padding:10px 14px;cursor:pointer}.danger{background:#8d3f34}.muted{color:#706b60}textarea{width:100%;min-height:80px}
"""


def run(host: str = "127.0.0.1", port: int = 8765):
    settings = Settings.from_env()
    store = ProposalStore(settings.database_path)
    client = CRMClient(settings.api_base_url, settings.token)
    parent_id = settings.bellhaven_parent_id or ""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path.startswith("/proposal/"):
                self.render_detail(parsed.path.split("/")[-1], parent_id)
            else:
                params = parse_qs(parsed.query)
                self.render_index(params.get("status", [""])[0], params.get("category", [""])[0])

        def do_POST(self):
            parsed = urlparse(self.path)
            length = int(self.headers.get("Content-Length", 0))
            form = parse_qs(self.rfile.read(length).decode())
            key = parsed.path.split("/")[-1]
            note = form.get("note", [""])[0]
            try:
                if parsed.path.startswith("/approve/"):
                    store.decide(key, "approved", note)
                    Executor(store, client, parent_id or _parent_from_evidence(store.get_by_key(key))).apply(key)
                elif parsed.path.startswith("/reject/"):
                    store.decide(key, "rejected", note)
                elif parsed.path.startswith("/retry/"):
                    Executor(store, client, parent_id or _parent_from_evidence(store.get_by_key(key))).apply(key)
            except Exception as exc:
                self.respond(500, page("Error", f"<div class='panel'><h2>Operation failed</h2><pre>{html.escape(str(exc))}</pre></div>"))
                return
            self.send_response(303)
            self.send_header("Location", f"/proposal/{key}")
            self.end_headers()

        def render_index(self, status: str, category: str):
            rows = store.list_proposals(status, category)
            all_rows = store.list_proposals()
            counts = {}
            for row in all_rows:
                counts[row["status"]] = counts.get(row["status"], 0) + 1
            body = "<div class='counts'>" + "".join(f"<div class='pill'><b>{html.escape(k)}</b> {v}</div>" for k, v in sorted(counts.items())) + "</div>"
            body += "<form><p>Status <input name='status' value='%s'> Category <input name='category' value='%s'> <button>Filter</button></p></form>" % (html.escape(status), html.escape(category))
            body += "<table><tr><th>Status</th><th>Category</th><th>Confidence</th><th>Title</th><th>Key</th></tr>"
            for r in rows:
                body += f"<tr><td>{r['status']}</td><td>{r['category']}</td><td>{r['confidence_score']:.1f}</td><td><a href='/proposal/{r['stable_key']}'>{html.escape(r['title'])}</a></td><td class='muted'>{r['stable_key']}</td></tr>"
            body += "</table>"
            self.respond(200, page("Bellhaven CRM Review", body))

        def render_detail(self, key: str, fallback_parent: str):
            row = store.get_by_key(key)
            actions = json.loads(row["proposed_actions"])
            evidence = json.loads(row["supporting_evidence"])
            current = {}
            if row["target_account_id"]:
                try:
                    current = client.get_account(row["target_account_id"])
                except CRMError as exc:
                    current = {"error": str(exc)}
            body = f"<p><a href='/'>Back to queue</a></p><div class='panel'><h2>{html.escape(row['title'])}</h2><p><b>Status</b> {row['status']} · <b>Category</b> {row['category']} · <b>Confidence</b> {row['confidence_score']}</p><p>{html.escape(row['stable_key'])}</p></div>"
            body += section("Website Evidence", evidence.get("website"))
            body += section("Current CRM Account", current)
            body += section("Top Candidates and Reasons", evidence.get("candidates"))
            body += section("Financial SOP Evidence", evidence.get("financial_sop", {}))
            body += section("Exact API Actions", actions)
            body += section("Prior API Result", json.loads(row["api_result"] or "{}"))
            body += f"<div class='panel'><form method='post' action='/approve/{key}'><label>Reviewer note</label><textarea name='note'>{html.escape(row['reviewer_note'] or '')}</textarea><p><button>Approve and apply</button></p></form>"
            body += f"<form method='post' action='/reject/{key}'><textarea name='note' placeholder='Reason for rejection'>{html.escape(row['reviewer_note'] or '')}</textarea><p><button class='danger'>Reject without writing</button></p></form>"
            body += f"<form method='post' action='/retry/{key}'><input type='hidden' name='note' value='{html.escape(row['reviewer_note'] or '')}'><p><button>Retry approved operation</button></p></form></div>"
            self.respond(200, page("Proposal Review", body))

        def respond(self, status, body):
            encoded = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Review app listening on http://{host}:{port}")
    server.serve_forever()


def _parent_from_evidence(row: dict) -> str:
    evidence = json.loads(row["supporting_evidence"])
    for action in json.loads(row["proposed_actions"]):
        if action["type"] == "create_account":
            return action["fields"]["parent_id"]
        if "parent_id" in action.get("fields", {}):
            return action["fields"]["parent_id"]
    return ""


def section(title: str, data) -> str:
    return f"<div class='panel'><h2>{html.escape(title)}</h2><pre>{html.escape(json.dumps(data, indent=2, sort_keys=True))}</pre></div>"


def page(title: str, body: str) -> str:
    return f"<!doctype html><html><head><title>{html.escape(title)}</title><style>{CSS}</style></head><body><header><h1>{html.escape(title)}</h1><span>approval-gated CRM writes</span></header><main class='wrap'>{body}</main></body></html>"


if __name__ == "__main__":
    run()
