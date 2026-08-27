# Bellhaven CRM Reconciliation

This project reconciles public Bellhaven Senior Living community pages against the assessment CRM sandbox. It scrapes website locations, fetches CRM accounts with pagination, generates explainable proposals, persists reviewer decisions in SQLite, and applies only approved changes through the CRM API.

## Architecture

- `bellhaven_reconcile.scraper` discovers `/communities` pagination plus homepage-only community links and parses detail pages.
- `bellhaven_reconcile.crm` is a small authenticated API client. The token is read from `BELLHAVEN_CRM_TOKEN`.
- `bellhaven_reconcile.matching` scores deterministic evidence: ZIP, state, city, street number, normalized street similarity, name similarity, distinctive tokens, parent, and status.
- `bellhaven_reconcile.store` keeps runs, website snapshots, proposals, decisions, and application results in SQLite.
- `bellhaven_reconcile.executor` refuses unapproved writes, re-fetches live accounts, rechecks CHOW safety, writes deterministic desired values, and verifies after each write.
- `bellhaven_reconcile.review_app` provides a local approval queue.

## Matching Rules

Addresses and geography outweigh names because facilities may be rebranded. Names still contribute through normalized similarity and distinctive shared tokens. Confidence above the strong-match threshold can trigger field corrections or duplicate review; weak matches produce missing-account proposals with rejected candidates shown as evidence.

Care types are normalized from website labels such as `Short-Term Rehabilitation & Nursing` to CRM values such as `Skilled Nursing`. Phone numbers and common address suffixes/directions are normalized before comparison.

## CHOW SOP

If a matched account belongs to another parent and has both `lifetime_revenue > 0` and `outstanding_ar > 0`, the executor creates or reuses a marked Bellhaven account and patches only `chow_current_account` on the old account. It verifies the old parent and financial fields remain unchanged. Otherwise, the proposal may directly re-parent the existing account.

The live executor repeats this safety check immediately before writing, so stale approved proposals cannot perform an unsafe direct parent update.

## Setup

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` with the assessment token. Do not commit `.env`.

## Commands

```bash
export BELLHAVEN_CRM_TOKEN=...
python -m bellhaven_reconcile.pipeline run
python -m bellhaven_reconcile.review_app
python -m pytest
python -m bellhaven_reconcile.pipeline export-reports
```

The review app listens on `http://127.0.0.1:8765` by default.

To apply from the CLI after inspecting a proposal:

```bash
python -m bellhaven_reconcile.apply_reviewed <stable-key> --approve --note "reviewed evidence"
```

## Scheduling

`deploy/bellhaven-reconcile.cron` runs daily at 06:15 UTC. Install it only after editing the deployment paths and creating a protected environment file containing `BELLHAVEN_CRM_TOKEN` and `BELLHAVEN_DB`.

## Demo Walkthrough

1. Run tests.
2. Run the pipeline and show website count, CRM count, Bellhaven parent ID, and proposal counts.
3. Open the review app.
4. Filter pending proposals by category.
5. Open one proposal and review website evidence, current CRM account, candidates, score reasons, financial SOP evidence, and exact API actions.
6. Reject an uncertain proposal with a note.
7. Approve and apply a justified proposal.
8. Export reports.
9. Run the pipeline again to show decided proposals do not return as new pending proposals.

## Assumptions and Limitations

- The CRM API accepts JSON field names matching the list/get account shape.
- There is no delete or merge endpoint, so duplicates are marked inactive and linked to survivors.
- Former-facility proposals are disabled when scraping is incomplete.
- The review app is intended for local trusted use.

## Actual Time Spent

Approximately 1.5 hours in this coding session.
