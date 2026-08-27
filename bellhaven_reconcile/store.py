from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Any


class ProposalStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    def connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_db(self) -> None:
        with self.connect() as db:
            db.executescript(
                """
                create table if not exists pipeline_runs (
                  id integer primary key autoincrement,
                  started_at text default current_timestamp,
                  website_count integer,
                  crm_count integer,
                  scrape_complete integer,
                  notes text
                );
                create table if not exists website_location_snapshots (
                  id integer primary key autoincrement,
                  run_id integer,
                  slug text,
                  payload text
                );
                create table if not exists proposals (
                  id integer primary key autoincrement,
                  stable_key text unique,
                  fingerprint text,
                  category text,
                  title text,
                  location_slug text,
                  target_account_id text,
                  confidence_score real,
                  proposed_actions text,
                  supporting_evidence text,
                  status text,
                  reviewer_note text default '',
                  created_at text default current_timestamp,
                  updated_at text default current_timestamp,
                  decision_timestamp text,
                  application_timestamp text,
                  api_result text,
                  error text,
                  last_seen_run_id integer
                );
                create table if not exists decisions (
                  id integer primary key autoincrement,
                  stable_key text,
                  decision text,
                  reviewer_note text,
                  created_at text default current_timestamp
                );
                create table if not exists application_results (
                  id integer primary key autoincrement,
                  stable_key text,
                  status text,
                  result text,
                  error text,
                  created_at text default current_timestamp
                );
                """
            )

    def upsert_run(self, locations: list[Any], proposals: list[Any], crm_count: int = 0, scrape_complete: bool = True) -> int:
        with self.connect() as db:
            cur = db.execute(
                "insert into pipeline_runs (website_count, crm_count, scrape_complete, notes) values (?, ?, ?, '')",
                (len(locations), crm_count, int(scrape_complete)),
            )
            run_id = int(cur.lastrowid)
            for location in locations:
                db.execute(
                    "insert into website_location_snapshots (run_id, slug, payload) values (?, ?, ?)",
                    (run_id, location.slug, json.dumps(asdict(location), sort_keys=True)),
                )
            seen = set()
            for proposal in proposals:
                seen.add(proposal.stable_key)
                existing = db.execute("select status from proposals where stable_key = ?", (proposal.stable_key,)).fetchone()
                status = existing["status"] if existing else "pending"
                db.execute(
                    """
                    insert into proposals
                    (stable_key, fingerprint, category, title, location_slug, target_account_id, confidence_score,
                     proposed_actions, supporting_evidence, status, last_seen_run_id)
                    values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    on conflict(stable_key) do update set
                      title=excluded.title,
                      confidence_score=excluded.confidence_score,
                      proposed_actions=excluded.proposed_actions,
                      supporting_evidence=excluded.supporting_evidence,
                      last_seen_run_id=excluded.last_seen_run_id,
                      updated_at=current_timestamp
                    """,
                    (
                        proposal.stable_key,
                        proposal.fingerprint,
                        proposal.category,
                        proposal.title,
                        proposal.location_slug,
                        proposal.target_account_id,
                        proposal.confidence,
                        json.dumps(proposal.actions, sort_keys=True),
                        json.dumps(proposal.evidence, sort_keys=True),
                        status,
                        run_id,
                    ),
                )
            db.execute(
                "update proposals set status='superseded', updated_at=current_timestamp where status='pending' and last_seen_run_id != ?",
                (run_id,),
            )
            return run_id

    def list_proposals(self, status: str = "", category: str = "") -> list[dict]:
        query = "select * from proposals where 1=1"
        params = []
        if status:
            query += " and status = ?"
            params.append(status)
        if category:
            query += " and category = ?"
            params.append(category)
        query += " order by status, category, confidence_score desc"
        with self.connect() as db:
            return [dict(r) for r in db.execute(query, params)]

    def get_by_key(self, stable_key: str) -> dict:
        with self.connect() as db:
            row = db.execute("select * from proposals where stable_key = ?", (stable_key,)).fetchone()
            if not row:
                raise KeyError(stable_key)
            return dict(row)

    def decide(self, stable_key: str, status: str, note: str) -> None:
        if status not in {"approved", "rejected"}:
            raise ValueError(status)
        with self.connect() as db:
            db.execute(
                "update proposals set status=?, reviewer_note=?, decision_timestamp=current_timestamp, updated_at=current_timestamp where stable_key=?",
                (status, note, stable_key),
            )
            db.execute("insert into decisions (stable_key, decision, reviewer_note) values (?, ?, ?)", (stable_key, status, note))

    def mark_application(self, stable_key: str, status: str, result: dict | None = None, error: str = "") -> None:
        with self.connect() as db:
            db.execute(
                "update proposals set status=?, application_timestamp=case when ?='applied' then current_timestamp else application_timestamp end, api_result=?, error=?, updated_at=current_timestamp where stable_key=?",
                (status, status, json.dumps(result or {}, sort_keys=True), error, stable_key),
            )
            db.execute(
                "insert into application_results (stable_key, status, result, error) values (?, ?, ?, ?)",
                (stable_key, status, json.dumps(result or {}, sort_keys=True), error),
            )
