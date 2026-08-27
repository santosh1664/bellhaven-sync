from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from .config import Settings
from .crm import CRMClient, CRMError
from .matching import generate_proposals
from .models import Account
from .scraper import BellhavenScraper, IncompleteScrapeError
from .store import ProposalStore


def find_bellhaven_parent(accounts: list[Account], configured: str = "") -> str:
    if configured:
        return configured
    for account in accounts:
        if account.name == "Bellhaven Senior Living (Parent Account)":
            return account.account_id
    raise CRMError("Bellhaven parent account not found")


def run_pipeline(settings: Settings, min_locations: int = 30, dry_run: bool = True) -> dict:
    scraper = BellhavenScraper(settings.website_url, min_locations=min_locations)
    scrape_complete = True
    try:
        locations = scraper.scrape()
    except IncompleteScrapeError:
        locations = []
        scrape_complete = False
        raise
    client = CRMClient(settings.api_base_url, settings.token)
    raw_accounts = client.list_accounts()
    accounts = [Account.from_api(a) for a in raw_accounts]
    parent_id = find_bellhaven_parent(accounts, settings.bellhaven_parent_id)
    proposals = generate_proposals(locations, accounts, parent_id, scrape_complete=scrape_complete)
    store = ProposalStore(settings.database_path)
    run_id = store.upsert_run(locations, proposals, crm_count=len(accounts), scrape_complete=scrape_complete)
    return {
        "run_id": run_id,
        "website_count": len(locations),
        "crm_count": len(accounts),
        "bellhaven_parent_id": parent_id,
        "proposal_counts": dict(Counter(p.category for p in proposals)),
        "pending_count": len([r for r in store.list_proposals(status="pending")]),
    }


def export_reports(settings: Settings, path: str = "reports") -> dict:
    out = Path(path)
    out.mkdir(parents=True, exist_ok=True)
    store = ProposalStore(settings.database_path)
    rows = store.list_proposals()
    decision_log = [
        {
            "stable_key": r["stable_key"],
            "category": r["category"],
            "title": r["title"],
            "status": r["status"],
            "reviewer_note": r["reviewer_note"],
            "api_result": json.loads(r["api_result"] or "{}"),
            "error": r["error"],
        }
        for r in rows
    ]
    (out / "decision-log.json").write_text(json.dumps(decision_log, indent=2, sort_keys=True) + "\n")
    counts = Counter(r["status"] for r in rows)
    categories = Counter(r["category"] for r in rows)
    lines = [
        "# Bellhaven CRM Reconciliation Final Audit",
        "",
        f"- Total proposals in local database: {len(rows)}",
        f"- Proposal counts by category: {dict(categories)}",
        f"- Proposal counts by status: {dict(counts)}",
        "",
        "## Applied Results",
    ]
    for row in rows:
        if row["status"] == "applied":
            lines.append(f"- {row['category']}: {row['title']} ({row['stable_key']})")
    lines.extend(["", "## Rejections and Remaining Uncertainty"])
    for row in rows:
        if row["status"] == "rejected":
            lines.append(f"- {row['category']}: {row['title']} - {row['reviewer_note']}")
    (out / "final-audit.md").write_text("\n".join(lines) + "\n")
    return {"decision_log": str(out / "decision-log.json"), "audit": str(out / "final-audit.md")}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["run", "export-reports"])
    parser.add_argument("--db", default="")
    parser.add_argument("--min-locations", type=int, default=30)
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    if args.db:
        settings = Settings(settings.website_url, settings.api_base_url, settings.token, args.db, settings.bellhaven_parent_id)
    if args.command == "run":
        print(json.dumps(run_pipeline(settings, min_locations=args.min_locations), indent=2, sort_keys=True))
    else:
        print(json.dumps(export_reports(settings), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
