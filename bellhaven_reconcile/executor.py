from __future__ import annotations

import copy
import json

from .crm import CRMError
from .models import Account


class Executor:
    def __init__(self, store, client, bellhaven_parent_id: str):
        self.store = store
        self.client = client
        self.bellhaven_parent_id = bellhaven_parent_id

    def apply(self, stable_key: str) -> dict:
        row = self.store.get_by_key(stable_key)
        if row["status"] != "approved":
            raise CRMError("proposal must be approved before writing")
        actions = json.loads(row["proposed_actions"])
        try:
            result = self._apply_actions(row, actions)
            self.store.mark_application(stable_key, "applied", result)
            return result
        except Exception as exc:
            self.store.mark_application(stable_key, "apply_failed", error=str(exc))
            raise

    def _apply_actions(self, row: dict, actions: list[dict]) -> dict:
        created_id = None
        applied = []
        original_parent = None
        original_financials = None
        for action in actions:
            if action["type"] == "create_account":
                marker = action.get("marker") or ("bellhaven-reconciler:" + row["stable_key"][:24])
                existing = self.client.find_by_marker(marker)
                if existing:
                    created = existing
                else:
                    fields = copy.deepcopy(action["fields"])
                    if marker not in fields.get("note", ""):
                        fields["note"] = f"{fields.get('note', '').strip()} Created by approved reconciliation [{marker}].".strip()
                    created_ack = self.client.create_account(fields)
                    created_id = created_ack.get("account_id") or created_ack.get("id")
                    if not created_id:
                        existing = self.client.find_by_marker(marker)
                        if not existing:
                            raise CRMError("create returned no account id and marker lookup failed")
                        created = existing
                    else:
                        created = self.client.get_account(created_id)
                created_id = created["account_id"]
                if created.get("parent_id") != self.bellhaven_parent_id:
                    raise CRMError("created account did not verify under Bellhaven parent")
                applied.append({"create_account": created_id})
            elif action["type"] == "patch_account":
                account_id = action["account_id"]
                live = Account.from_api(self.client.get_account(account_id))
                fields = dict(action["fields"])
                if fields.get("parent_id") and live.lifetime_revenue > 0 and live.outstanding_ar > 0:
                    raise CRMError("live CHOW safety blocked direct parent update")
                if fields.get("chow_current_account") == "__created_account_id__":
                    if not created_id:
                        raise CRMError("CHOW patch requires created account id")
                    original_parent = live.parent_id
                    original_financials = (live.lifetime_revenue, live.outstanding_ar)
                    fields = {"chow_current_account": created_id}
                self.client.patch_account(account_id, fields)
                verified = Account.from_api(self.client.get_account(account_id))
                for field, expected in fields.items():
                    if str(getattr(verified, field)) != str(expected):
                        raise CRMError(f"verification failed for {account_id}.{field}: expected {expected}, got {getattr(verified, field)}")
                if "chow_current_account" in fields:
                    if verified.parent_id != original_parent:
                        raise CRMError("CHOW verification failed: old parent changed")
                    if (verified.lifetime_revenue, verified.outstanding_ar) != original_financials:
                        raise CRMError("CHOW verification failed: old financial fields changed")
                applied.append({"patch_account": account_id, "fields": fields})
            else:
                raise CRMError(f"unsupported action {action['type']}")
        return {"applied": applied}
