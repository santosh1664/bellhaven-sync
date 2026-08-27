from __future__ import annotations

import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError


class CRMError(RuntimeError):
    pass


class CRMClient:
    def __init__(self, base_url: str, token: str, timeout: int = 15):
        if not token:
            raise CRMError("BELLHAVEN_CRM_TOKEN is required")
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def request(self, method: str, path: str, payload: dict | None = None, params: dict | None = None) -> dict:
        url = self.base_url + path
        if params:
            url += "?" + urlencode(params)
        body = None if payload is None else json.dumps(payload).encode()
        request = Request(
            url,
            data=body,
            method=method,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "bellhaven-reconciler/0.1",
            },
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                data = response.read().decode("utf-8", "replace")
                return json.loads(data) if data else {}
        except HTTPError as exc:
            details = exc.read().decode("utf-8", "replace")
            raise CRMError(f"{method} {path} failed: HTTP {exc.code} {details}") from exc

    def list_accounts(self, page_size: int = 100) -> list[dict]:
        page = 1
        accounts: list[dict] = []
        while True:
            payload = self.request("GET", "/accounts", params={"page": page, "page_size": page_size})
            batch = payload.get("data", [])
            accounts.extend(batch)
            if len(accounts) >= int(payload.get("total", len(accounts))) or not batch:
                return accounts
            page += 1

    def get_account(self, account_id: str) -> dict:
        return self.request("GET", f"/accounts/{account_id}")

    def patch_account(self, account_id: str, fields: dict) -> dict:
        return self.request("PATCH", f"/accounts/{account_id}", fields)

    def create_account(self, fields: dict) -> dict:
        return self.request("POST", "/accounts", fields)

    def find_by_marker(self, marker: str) -> dict | None:
        payload = self.request("GET", "/accounts", params={"q": marker, "page": 1, "page_size": 20})
        for account in payload.get("data", []):
            if marker in (account.get("note") or ""):
                return account
        return None
