import json
import sqlite3
from pathlib import Path

import pytest

from bellhaven_reconcile.crm import CRMClient, CRMError
from bellhaven_reconcile.executor import Executor
from bellhaven_reconcile.matching import generate_proposals, match_location, score_candidate
from bellhaven_reconcile.models import Account, WebsiteLocation
from bellhaven_reconcile.normalize import normalize_care_type, normalize_phone, normalize_street
from bellhaven_reconcile.scraper import BellhavenScraper, IncompleteScrapeError
from bellhaven_reconcile.store import ProposalStore


DETAIL_HTML = """
<h1>Bellhaven Healthcare Centre of Ashland</h1>
<dl class="detail">
<dt>Address</dt><dd>1631 Claremont Avenue<br>Ashland, OH 44805</dd>
<dt>Care Offerings</dt><dd><span class="badge">Short-Term Rehabilitation &amp; Nursing</span><span class="badge">Memory Support</span></dd>
<dt>Administrator</dt><dd>Rosa Dietz</dd>
<dt>Phone</dt><dd>(734) 319-7813</dd>
</dl>
"""


def loc(**overrides):
    data = dict(
        slug="bellhaven-healthcare-centre-of-ashland",
        source_url="https://example.test/communities/bellhaven-healthcare-centre-of-ashland",
        name="Bellhaven Healthcare Centre of Ashland",
        street="1631 Claremont Avenue",
        city="Ashland",
        state="OH",
        zip="44805",
        care_offerings=["Short-Term Rehabilitation & Nursing"],
        phone="(734) 319-7813",
        administrator="Rosa Dietz",
    )
    data.update(overrides)
    return WebsiteLocation(**data)


def acct(**overrides):
    data = dict(
        account_id="001A",
        name="Bellhaven Health Care Center of Ashland",
        parent_id="BELL",
        parent_name="Bellhaven Senior Living (Parent Account)",
        billing_street="1631 Claremont Ave",
        billing_city="Ashland",
        billing_state="OH",
        billing_zip="44805",
        care_type="Skilled Nursing",
        status="Active",
        phone="(734) 319-7813",
        lifetime_revenue=0,
        outstanding_ar=0,
        chow_current_account="",
        duplicate_of_account="",
        note="",
        created_by_candidate=False,
        updated_at="2026-08-27 00:00:00Z",
    )
    data.update(overrides)
    return Account(**data)


def test_detail_parser_extracts_multiple_care_offerings_and_entities():
    parsed = BellhavenScraper(base_url="https://example.test").parse_detail(
        "/communities/bellhaven-healthcare-centre-of-ashland", DETAIL_HTML
    )
    assert parsed.name == "Bellhaven Healthcare Centre of Ashland"
    assert parsed.street == "1631 Claremont Avenue"
    assert parsed.city == "Ashland"
    assert parsed.state == "OH"
    assert parsed.zip == "44805"
    assert parsed.care_offerings == ["Short-Term Rehabilitation & Nursing", "Memory Support"]
    assert parsed.administrator == "Rosa Dietz"


def test_link_discovery_uses_pagination_and_homepage_links():
    pages = {
        "https://example.test/": '<a href="/communities/bellhaven-meadows-of-findlay">New</a>',
        "https://example.test/communities": '<a href="/communities/a">A</a><a href="/communities?page=2">Next</a>',
        "https://example.test/communities?page=2": '<a href="/communities/b">B</a><a href="/communities?page=3">Next</a>',
        "https://example.test/communities?page=3": '<a href="/communities/a">A again</a>',
    }
    scraper = BellhavenScraper(base_url="https://example.test", fetcher=lambda url: pages[url])
    links = scraper.discover_links()
    assert links == ["/communities/a", "/communities/b", "/communities/bellhaven-meadows-of-findlay"]


def test_scraper_blocks_incomplete_location_counts():
    scraper = BellhavenScraper(base_url="https://example.test", min_locations=2)
    with pytest.raises(IncompleteScrapeError):
        scraper.validate_locations([loc()])


def test_normalization_handles_street_suffixes_directions_centre_and_phone():
    assert normalize_street("1631 West Claremont Avenue") == normalize_street("1631 W Claremont Ave.")
    assert normalize_street("55 Ridgewood Centre Road") == normalize_street("55 Ridgewood Center Rd")
    assert normalize_phone("+1 (734) 319-7813") == "7343197813"


def test_care_type_normalization_maps_site_offerings_to_crm_values():
    assert normalize_care_type(["Short-Term Rehabilitation & Nursing"]) == "Skilled Nursing"
    assert normalize_care_type(["Memory Support"]) == "Memory Care"


def test_exact_identity_ignores_stale_po_box_when_name_and_geo_match():
    candidate = acct(billing_street="PO Box 517", name="Bellhaven of Ashtabula", billing_city="Ashtabula", billing_zip="44004")
    website = loc(name="Bellhaven of Ashtabula", street="918 Lake Ave", city="Ashtabula", zip="44004")
    scored = score_candidate(website, candidate, "BELL")
    assert scored.score >= 76
    assert "po_box_penalty_waived" in scored.reasons


def test_rebranding_matches_exact_address_even_when_name_changes():
    website = loc(name="Bellhaven Gardens of Monroe", street="750 Stewart Rd", city="Monroe", zip="48162")
    candidate = acct(name="Cedar Trail of Monroe", billing_street="750 Stewart Road", billing_city="Monroe", billing_zip="48162")
    assert score_candidate(website, candidate, "BELL").score >= 82


def test_distinctive_name_tokens_with_matching_geography():
    website = loc(name="Bellhaven at Sycamore Ridge", city="Miamisburg", zip="45342")
    candidate = acct(name="Bellhaven of Sycamore Ridge", billing_city="Miamisburg", billing_zip="45342")
    scored = score_candidate(website, candidate, "BELL")
    assert scored.score >= 85
    assert "distinctive_name_tokens" in scored.reasons


def test_wrong_parent_with_revenue_and_ar_generates_chow():
    proposal = generate_proposals([loc()], [acct(parent_id="OTHER", lifetime_revenue=10, outstanding_ar=5)], "BELL")[0]
    assert proposal.category == "chow"
    assert proposal.actions[0]["type"] == "create_account"
    assert proposal.actions[1]["type"] == "patch_account"
    assert proposal.actions[1]["fields"] == {"chow_current_account": "__created_account_id__"}


def test_wrong_parent_without_ar_generates_direct_reparent():
    proposal = generate_proposals([loc()], [acct(parent_id="OTHER", lifetime_revenue=10, outstanding_ar=0)], "BELL")[0]
    assert proposal.category == "wrong_parent"
    assert proposal.actions[0]["fields"]["parent_id"] == "BELL"


def test_duplicate_detection_marks_loser_inactive():
    proposals = generate_proposals([loc()], [acct(account_id="A"), acct(account_id="B", phone="(999) 999-9999")], "BELL")
    duplicate = [p for p in proposals if p.category == "duplicate"][0]
    assert duplicate.actions[0]["account_id"] == "B"
    assert duplicate.actions[0]["fields"]["duplicate_of_account"] == "A"
    assert duplicate.actions[0]["fields"]["status"] == "Inactive"


def test_former_facility_protection_when_scrape_incomplete():
    proposals = generate_proposals([loc()], [acct(account_id="A"), acct(account_id="FORMER", name="Old Bellhaven", billing_city="X")], "BELL", scrape_complete=False)
    assert all(p.category != "former_facility" for p in proposals)


def test_decided_proposals_do_not_return_pending(tmp_path):
    store = ProposalStore(tmp_path / "state.sqlite3")
    proposal = generate_proposals([loc(phone="(111) 111-1111")], [acct()], "BELL")[0]
    store.upsert_run([loc()], [proposal])
    store.decide(proposal.stable_key, "rejected", "uncertain")
    store.upsert_run([loc(phone="(111) 111-1111")], [proposal])
    rows = store.list_proposals()
    assert rows[0]["status"] == "rejected"


def test_unapproved_proposal_cannot_write(tmp_path):
    store = ProposalStore(tmp_path / "state.sqlite3")
    proposal = generate_proposals([loc(phone="(111) 111-1111")], [acct()], "BELL")[0]
    store.upsert_run([loc()], [proposal])
    with pytest.raises(CRMError):
        Executor(store, client=None, bellhaven_parent_id="BELL").apply(proposal.stable_key)


def test_live_chow_safety_blocks_unsafe_reparent(tmp_path):
    store = ProposalStore(tmp_path / "state.sqlite3")
    proposal = generate_proposals([loc()], [acct(parent_id="OTHER", lifetime_revenue=0, outstanding_ar=0)], "BELL")[0]
    store.upsert_run([loc()], [proposal])
    store.decide(proposal.stable_key, "approved", "")

    class Client:
        def get_account(self, account_id):
            return acct(parent_id="OTHER", lifetime_revenue=1, outstanding_ar=1).__dict__

    with pytest.raises(CRMError):
        Executor(store, Client(), "BELL").apply(proposal.stable_key)


def test_chow_preserves_old_parent_and_resumable_create(tmp_path):
    store = ProposalStore(tmp_path / "state.sqlite3")
    proposal = generate_proposals([loc()], [acct(parent_id="OTHER", lifetime_revenue=1, outstanding_ar=1)], "BELL")[0]
    store.upsert_run([loc()], [proposal])
    store.decide(proposal.stable_key, "approved", "")
    calls = []

    class Client:
        def __init__(self):
            self.old = acct(parent_id="OTHER", lifetime_revenue=1, outstanding_ar=1, chow_current_account="")
            self.created = acct(account_id="NEW", parent_id="BELL", created_by_candidate=True)

        def find_by_marker(self, marker):
            return self.created.__dict__

        def create_account(self, fields):
            raise AssertionError("must reuse existing marker")

        def patch_account(self, account_id, fields):
            calls.append((account_id, fields))
            self.old = acct(parent_id="OTHER", lifetime_revenue=1, outstanding_ar=1, chow_current_account="NEW")
            return {"ok": True}

        def get_account(self, account_id):
            return (self.created if account_id == "NEW" else self.old).__dict__

    Executor(store, Client(), "BELL").apply(proposal.stable_key)
    assert calls == [("001A", {"chow_current_account": "NEW"})]
    row = store.get_by_key(proposal.stable_key)
    assert row["status"] == "applied"


def test_old_chow_account_is_not_reproposed_as_duplicate():
    current = acct(account_id="NEW", created_by_candidate=True)
    old = acct(account_id="OLD", parent_id="OTHER", lifetime_revenue=1, outstanding_ar=1, chow_current_account="NEW")
    proposals = generate_proposals([loc()], [current, old], "BELL")
    assert all(not (p.category == "duplicate" and p.target_account_id == "OLD") for p in proposals)
