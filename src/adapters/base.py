"""Base protocol for pluggable data source adapters (file and future API sources)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from src.schemas import IngestAudit, RawCanonicalTable


@runtime_checkable
class DataSourceAdapter(Protocol):
    """Protocol implemented by file-based and API-based data source adapters.

    Concrete adapters emit a strictly tau-free ``RawCanonicalTable`` paired with
    an ``IngestAudit`` record describing loaded sources, skipped Tier 3 sheets,
    and missing optional canonical columns.
    """

    def load(self, *args: Any, **kwargs: Any) -> tuple[RawCanonicalTable, IngestAudit]:
        """Load source data into a normalized ``RawCanonicalTable`` and audit log."""
        ...
