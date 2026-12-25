"""Extensible stub adapter for future TikTok Shop / Ads API ingestion."""

from __future__ import annotations

from typing import Any

from src.schemas import IngestAudit, RawCanonicalTable


class TikTokApiAdapter:
    """Future API adapter implementing ``DataSourceAdapter`` (not yet implemented)."""

    def __init__(self, api_base_url: str | None = None) -> None:
        self.api_base_url = api_base_url

    def load(self, *args: Any, **kwargs: Any) -> tuple[RawCanonicalTable, IngestAudit]:
        raise NotImplementedError(
            "TikTokApiAdapter is a reserved interface stub and is not yet implemented."
        )
