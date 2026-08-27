from __future__ import annotations

import hashlib
import json
from dataclasses import asdict

from .models import Account, Proposal, ScoredCandidate, WebsiteLocation
from .normalize import (
    is_po_box,
    normalize_care_type,
    normalize_phone,
    normalize_street,
    normalize_text,
    similarity,
    street_number,
    street_similarity,
    token_set,
)


def score_candidate(location: WebsiteLocation, account: Account, bellhaven_parent_id: str) -> ScoredCandidate:
    score = 0.0
    reasons: list[str] = []
    if location.zip and location.zip == account.billing_zip:
        score += 22
        reasons.append("exact_zip")
    if location.state and location.state == account.billing_state:
        score += 10
        reasons.append("state")
    if normalize_text(location.city) == normalize_text(account.billing_city):
        score += 14
        reasons.append("city")
    if street_number(location.street) and street_number(location.street) == street_number(account.billing_street):
        score += 12
        reasons.append("street_number")
    street_sim = street_similarity(location.street, account.billing_street)
    if street_sim > 0.93:
        score += 25
        reasons.append("street_exact_or_abbrev")
    elif street_sim > 0.72:
        score += 14
        reasons.append("street_similar")
    elif is_po_box(account.billing_street) and location.zip == account.billing_zip and normalize_text(location.city) == normalize_text(account.billing_city):
        score += 8
        reasons.append("po_box_penalty_waived")
    name_sim = similarity(location.name, account.name)
    if name_sim > 0.92:
        score += 18
        reasons.append("name_exact_or_close")
    elif name_sim > 0.72:
        score += 10
        reasons.append("name_similar")
    shared = token_set(location.name) & token_set(account.name)
    if shared:
        score += min(12, 5 + len(shared) * 4)
        reasons.append("distinctive_name_tokens")
    if account.parent_id == bellhaven_parent_id:
        score += 5
        reasons.append("existing_bellhaven_parent")
    if account.status == "Active":
        score += 4
        reasons.append("active")
    if account.duplicate_of_account:
        score -= 25
        reasons.append("already_duplicate")
    return ScoredCandidate(account, round(score, 2), reasons)


def match_location(location: WebsiteLocation, accounts: list[Account], bellhaven_parent_id: str) -> list[ScoredCandidate]:
    return sorted((score_candidate(location, account, bellhaven_parent_id) for account in accounts), key=lambda c: c.score, reverse=True)


def generate_proposals(
    locations: list[WebsiteLocation],
    accounts: list[Account],
    bellhaven_parent_id: str,
    scrape_complete: bool = True,
) -> list[Proposal]:
    proposals: list[Proposal] = []
    matched_account_ids: set[str] = set()
    for location in locations:
        candidates = match_location(location, accounts, bellhaven_parent_id)
        strong = [c for c in candidates if c.score >= 82]
        best = candidates[0] if candidates else None
        if not best or best.score < 68:
            proposals.append(_create_proposal(location, candidates[:5], bellhaven_parent_id))
            continue
        matched_account_ids.add(best.account.account_id)
        if len(strong) > 1:
            survivor = _choose_survivor(strong, bellhaven_parent_id)
            matched_account_ids.add(survivor.account.account_id)
            for duplicate in strong:
                if duplicate.account.account_id != survivor.account.account_id:
                    if duplicate.account.chow_current_account == survivor.account.account_id:
                        matched_account_ids.add(duplicate.account.account_id)
                        continue
                    proposals.append(_duplicate_proposal(location, survivor.account, duplicate.account, duplicate.score, candidates[:5]))
        changes = desired_field_changes(location, best.account, bellhaven_parent_id)
        if best.account.parent_id != bellhaven_parent_id:
            if best.account.lifetime_revenue > 0 and best.account.outstanding_ar > 0:
                proposals.append(_chow_proposal(location, best, bellhaven_parent_id))
            else:
                proposals.append(_patch_proposal("wrong_parent", location, best, changes, candidates[:5], bellhaven_parent_id))
        elif changes:
            proposals.append(_patch_proposal("field_correction", location, best, changes, candidates[:5], bellhaven_parent_id))
    if scrape_complete:
        website_keys = {(normalize_text(l.city), l.state, l.zip) for l in locations}
        for account in accounts:
            if account.parent_id != bellhaven_parent_id or account.account_id in matched_account_ids or account.name.endswith("(Parent Account)"):
                continue
            key = (normalize_text(account.billing_city), account.billing_state, account.billing_zip)
            if account.status == "Active" and key not in website_keys and not account.duplicate_of_account:
                proposals.append(_former_proposal(account))
    return proposals


def desired_field_changes(location: WebsiteLocation, account: Account, bellhaven_parent_id: str) -> dict:
    desired = {
        "name": location.name,
        "parent_id": bellhaven_parent_id,
        "billing_street": location.street,
        "billing_city": location.city,
        "billing_state": location.state,
        "billing_zip": location.zip,
        "care_type": normalize_care_type(location.care_offerings),
        "status": "Active",
        "phone": location.phone,
    }
    current = {
        "name": account.name,
        "parent_id": account.parent_id,
        "billing_street": account.billing_street,
        "billing_city": account.billing_city,
        "billing_state": account.billing_state,
        "billing_zip": account.billing_zip,
        "care_type": account.care_type,
        "status": account.status,
        "phone": account.phone,
    }
    changes = {}
    for field, value in desired.items():
        if field == "phone":
            if normalize_phone(value) != normalize_phone(current[field]):
                changes[field] = value
        elif field == "billing_street":
            if normalize_street(value) != normalize_street(current[field]):
                changes[field] = value
        elif normalize_text(str(value)) != normalize_text(str(current[field])):
            changes[field] = value
    return changes


def _choose_survivor(candidates: list[ScoredCandidate], bellhaven_parent_id: str) -> ScoredCandidate:
    return sorted(
        candidates,
        key=lambda c: (c.account.parent_id == bellhaven_parent_id, c.account.status == "Active", c.score, c.account.lifetime_revenue),
        reverse=True,
    )[0]


def _evidence(location: WebsiteLocation | None, candidates: list[ScoredCandidate], extra: dict | None = None) -> dict:
    data = {
        "website": asdict(location) if location else None,
        "candidates": [{"score": c.score, "reasons": c.reasons, "account": asdict(c.account)} for c in candidates],
    }
    if extra:
        data.update(extra)
    return data


def _stable(category: str, slug: str, target: str, actions: list[dict]) -> tuple[str, str]:
    fingerprint = hashlib.sha256(json.dumps(actions, sort_keys=True).encode()).hexdigest()[:24]
    stable_key = hashlib.sha256(f"{category}:{slug}:{target}:{fingerprint}".encode()).hexdigest()[:32]
    return stable_key, fingerprint


def _proposal(category: str, location: WebsiteLocation | None, target_id: str, confidence: float, title: str, actions: list[dict], evidence: dict) -> Proposal:
    slug = location.slug if location else target_id
    stable_key, fingerprint = _stable(category, slug, target_id, actions)
    return Proposal(stable_key, fingerprint, category, title, slug, target_id, confidence, actions, evidence)


def _create_fields(location: WebsiteLocation, bellhaven_parent_id: str, marker: str | None = None) -> dict:
    note = f"Created by approved reconciliation [{marker}]. Source: {location.source_url}" if marker else f"Source: {location.source_url}"
    return {
        "name": location.name,
        "parent_id": bellhaven_parent_id,
        "billing_street": location.street,
        "billing_city": location.city,
        "billing_state": location.state,
        "billing_zip": location.zip,
        "care_type": normalize_care_type(location.care_offerings),
        "status": "Active",
        "phone": location.phone,
        "note": note,
        "created_by_candidate": True,
    }


def _create_proposal(location: WebsiteLocation, candidates: list[ScoredCandidate], bellhaven_parent_id: str) -> Proposal:
    actions = [{"type": "create_account", "fields": _create_fields(location, bellhaven_parent_id)}]
    return _proposal("missing_account", location, "", candidates[0].score if candidates else 0, f"Create CRM account for {location.name}", actions, _evidence(location, candidates))


def _patch_proposal(category: str, location: WebsiteLocation, candidate: ScoredCandidate, changes: dict, candidates: list[ScoredCandidate], bellhaven_parent_id: str) -> Proposal:
    actions = [{"type": "patch_account", "account_id": candidate.account.account_id, "fields": changes}]
    return _proposal(category, location, candidate.account.account_id, candidate.score, f"Update {candidate.account.name}", actions, _evidence(location, candidates))


def _chow_proposal(location: WebsiteLocation, candidate: ScoredCandidate, bellhaven_parent_id: str) -> Proposal:
    marker = "bellhaven-reconciler:" + hashlib.sha256(location.slug.encode()).hexdigest()[:24]
    actions = [
        {"type": "create_account", "marker": marker, "fields": _create_fields(location, bellhaven_parent_id, marker)},
        {"type": "patch_account", "account_id": candidate.account.account_id, "fields": {"chow_current_account": "__created_account_id__"}},
    ]
    return _proposal(
        "chow",
        location,
        candidate.account.account_id,
        candidate.score,
        f"CHOW: create Bellhaven current account for {location.name}",
        actions,
        _evidence(location, [candidate], {"financial_sop": {"lifetime_revenue": candidate.account.lifetime_revenue, "outstanding_ar": candidate.account.outstanding_ar}}),
    )


def _duplicate_proposal(location: WebsiteLocation, survivor: Account, loser: Account, score: float, candidates: list[ScoredCandidate]) -> Proposal:
    fields = {
        "duplicate_of_account": survivor.account_id,
        "status": "Inactive",
        "note": f"Marked duplicate by Bellhaven reconciliation. Survivor: {survivor.account_id}. Evidence: {location.source_url}",
    }
    actions = [{"type": "patch_account", "account_id": loser.account_id, "fields": fields}]
    return _proposal("duplicate", location, loser.account_id, score, f"Mark duplicate {loser.name}", actions, _evidence(location, candidates, {"survivor": survivor.account_id}))


def _former_proposal(account: Account) -> Proposal:
    fields = {
        "status": "Inactive",
        "note": f"{account.note}\nAbsent from current Bellhaven website reconciliation; marked former Bellhaven facility.".strip(),
    }
    actions = [{"type": "patch_account", "account_id": account.account_id, "fields": fields}]
    evidence = {"website": None, "crm_account": asdict(account), "reason": "active Bellhaven account absent from complete website scrape"}
    return _proposal("former_facility", None, account.account_id, 70, f"Mark former Bellhaven facility {account.name}", actions, evidence)
