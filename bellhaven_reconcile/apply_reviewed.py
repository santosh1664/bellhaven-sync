from __future__ import annotations

import argparse
import json

from .config import Settings
from .crm import CRMClient
from .executor import Executor
from .store import ProposalStore


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("stable_key")
    parser.add_argument("--approve", action="store_true")
    parser.add_argument("--note", default="")
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    store = ProposalStore(settings.database_path)
    if args.approve:
        store.decide(args.stable_key, "approved", args.note)
    client = CRMClient(settings.api_base_url, settings.token)
    row = store.get_by_key(args.stable_key)
    parent_id = settings.bellhaven_parent_id
    if not parent_id:
        for action in json.loads(row["proposed_actions"]):
            fields = action.get("fields", {})
            if fields.get("parent_id"):
                parent_id = fields["parent_id"]
                break
    print(json.dumps(Executor(store, client, parent_id).apply(args.stable_key), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
