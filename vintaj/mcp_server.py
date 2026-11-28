"""Pelayan MCP vintaj (stdio). Sokong SDK mcp 1.x (FastMCP) dan 2.x (MCPServer).

Jalankan:  vintaj mcp            (jarak jauh: portal semasa + set data vintaj terbitan)
           vintaj mcp --arkib    (arkib tempatan hos yang menjalankan `vintaj tangkap`)
"""

from __future__ import annotations

try:  # mcp 2.x
    from mcp.server.mcpserver import MCPServer as _Pelayan
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Pelayan
from mcp.types import ToolAnnotations

from . import __version__
from .gudang import GudangArkib, GudangJauh
from .konfig import Konfig
from .soal import Enjin, RalatSoal

ARAHAN = (
    "Malaysian official open data with dated vintages. Data source: Bank Negara Malaysia open data portal "
    "(data.bnm.gov.my). Workflow: search_datasets (English or Malay keywords) -> describe_dataset (fields, units, "
    "glossary) -> query (DuckDB SQL; table name = dataset_id). Pass as_of to query the data exactly as it was "
    "published at a past time (UTC; a bare date means the end of that day); vintages start 2026-11-28. "
    "list_versions and get_revisions show when a dataset changed and which values were revised. "
    "Always state 'Source: Bank Negara Malaysia' when presenting values."
)


def bina(k: Konfig, arkib: bool = False, sumber: str = "bnm"):
    gudang = GudangArkib(k, sumber) if arkib else GudangJauh(k, sumber)
    enjin = Enjin(gudang, k)
    pelayan = _Pelayan("vintaj", instructions=ARAHAN)
    baca = ToolAnnotations(readOnlyHint=True, openWorldHint=not arkib)

    def _jalan(fungsi, *a, **kw):
        try:
            return fungsi(*a, **kw)
        except RalatSoal as e:
            return {"error": str(e)}

    @pelayan.tool(annotations=baca)
    def search_datasets(query: str, limit: int = 10) -> dict:
        """Find datasets by keywords in English or Malay (e.g. 'exchange rate', 'kadar pertukaran', 'pinjaman
        perumahan', 'OPR'). Returns dataset ids, titles, frequency and coverage."""
        return _jalan(enjin.cari, query, limit)

    @pelayan.tool(annotations=baca)
    def describe_dataset(dataset_id: str) -> dict:
        """Fields (name, type, description with units), glossary, methodology, last update, row count and sample
        rows of one dataset. Call this before writing SQL."""
        return _jalan(enjin.terangkan, dataset_id)

    @pelayan.tool(annotations=baca)
    def query(sql: str, as_of: str | None = None, max_rows: int = 200) -> dict:
        """Run one read-only DuckDB SQL query. Table names are dataset ids (e.g. SELECT * FROM opr_decisions
        ORDER BY date DESC LIMIT 5). Optional as_of (YYYY-MM-DD or ISO 8601, UTC) answers with the data exactly as
        published at that time, from the vintage history."""
        return _jalan(enjin.soal, sql, as_of, max_rows)

    @pelayan.tool(annotations=baca)
    def list_versions(dataset_id: str, limit: int = 50) -> dict:
        """Versions of a dataset file captured by vintaj: capture time (UTC), server Last-Modified, rows added,
        removed and values revised."""
        return _jalan(enjin.versi, dataset_id, limit)

    @pelayan.tool(annotations=baca)
    def get_revisions(dataset_id: str, since: str | None = None, limit: int = 100) -> dict:
        """Values that changed for the same key between vintages (column, old value, new value, vintage time)."""
        return _jalan(enjin.revisi, dataset_id, since, limit)

    return pelayan


def jalan(k: Konfig, arkib: bool = False, sumber: str = "bnm") -> None:
    bina(k, arkib, sumber).run()


__all__ = ["bina", "jalan", "__version__"]
