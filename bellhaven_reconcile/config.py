from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    website_url: str = "https://analyst-assessment-production.up.railway.app"
    api_base_url: str = "https://analyst-assessment-production.up.railway.app/api/v1"
    token: str = ""
    database_path: str = "data/bellhaven.sqlite3"
    bellhaven_parent_id: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            website_url=os.getenv("BELLHAVEN_WEBSITE_URL", cls.website_url),
            api_base_url=os.getenv("BELLHAVEN_API_BASE_URL", cls.api_base_url),
            token=os.getenv("BELLHAVEN_CRM_TOKEN", ""),
            database_path=os.getenv("BELLHAVEN_DB", cls.database_path),
            bellhaven_parent_id=os.getenv("BELLHAVEN_PARENT_ID", ""),
        )
