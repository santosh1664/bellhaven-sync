from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class WebsiteLocation:
    slug: str
    source_url: str
    name: str
    street: str
    city: str
    state: str
    zip: str
    care_offerings: list[str]
    phone: str
    administrator: str = ""


@dataclass(frozen=True)
class Account:
    account_id: str
    name: str
    parent_id: str = ""
    parent_name: str = ""
    billing_street: str = ""
    billing_city: str = ""
    billing_state: str = ""
    billing_zip: str = ""
    care_type: str = ""
    status: str = ""
    phone: str = ""
    lifetime_revenue: float = 0
    outstanding_ar: float = 0
    chow_current_account: str = ""
    duplicate_of_account: str = ""
    note: str = ""
    created_by_candidate: bool = False
    updated_at: str = ""

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "Account":
        fields = {name: data.get(name, "") for name in cls.__dataclass_fields__}
        fields["lifetime_revenue"] = float(fields.get("lifetime_revenue") or 0)
        fields["outstanding_ar"] = float(fields.get("outstanding_ar") or 0)
        fields["created_by_candidate"] = bool(fields.get("created_by_candidate"))
        return cls(**fields)


@dataclass(frozen=True)
class ScoredCandidate:
    account: Account
    score: float
    reasons: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Proposal:
    stable_key: str
    fingerprint: str
    category: str
    title: str
    location_slug: str
    target_account_id: str
    confidence: float
    actions: list[dict[str, Any]]
    evidence: dict[str, Any]
