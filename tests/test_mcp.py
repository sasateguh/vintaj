"""Ujian enjin soalan + pelayan MCP atas arkib mini sintetik (tiada rangkaian)."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import duckdb
except ImportError:  # pragma: no cover
    duckdb = None
try:
    import mcp  # noqa: F401
except ImportError:  # pragma: no cover
    mcp = None

if duckdb is not None:
    from vintaj import konfig, sejarah, stor
    from vintaj.gudang import GudangArkib
    from vintaj.soal import Enjin, RalatSoal, bersih_sql, masa_utc


def bina_arkib(d: Path) -> Path:
    """Arkib mini: opr_x (2 versi, satu nilai disemak) + loans_y (1 versi). Pulang laluan config."""
    data, state = d / "data" / "bnm", d / "state" / "bnm"
    con = duckdb.connect()
    versi = [
        ("2026-11-01T00:00:00Z", "opr_x", "SELECT * FROM (VALUES (DATE '2026-09-03', 2.75::DOUBLE), (DATE '2026-11-05', 2.75::DOUBLE)) t(date, opr)"),
        ("2026-11-02T00:00:00Z", "opr_x", "SELECT * FROM (VALUES (DATE '2026-09-03', 2.75::DOUBLE), (DATE '2026-11-05', 3.00::DOUBLE)) t(date, opr)"),
        ("2026-11-01T00:00:00Z", "loans_y", "SELECT * FROM (VALUES (DATE '2026-10-01', 'household', 1, 100.0)) t(date, sector, sector_level, value)"),
    ]
    semasa = {"fail": {}, "meta": {}, "katalog": {}, "larian": {}}
    for masa, i, sql in versi:
        tmp = d / "tmp.parquet"
        con.execute(f"COPY ({sql}) TO '{tmp}' (FORMAT parquet)")
        sha = stor.sha256_fail(tmp)
        stor.simpan_objek(data, tmp, sha, "parquet")
        stor.tambah_jsonl(data / "catatan" / "fail.jsonl", {"masa": masa, "id": i, "status": 200, "sha256": sha})
        semasa["fail"][i] = {"sha256": sha, "status": 200}
    katalog = [{"id": "opr_x", "tajuk": "Overnight Policy Rate (OPR) Decisions", "huraian": "Policy rate decisions",
                "kekerapan": "irregular", "seksyen": "interest-rates"},
               {"id": "loans_y", "tajuk": "Household loans by purpose", "huraian": "Loans to households",
                "kekerapan": "monthly", "seksyen": "loans"}]
    stor.tulis_json_atomik(data / "katalog" / "20261101T000000Z.json.gz", katalog, gz=True)
    for i in ("opr_x", "loans_y"):
        definisi = {"title": i, "fields": [{"name": "date", "type": "Date", "description": "Date"}],
                    "definitions": [{"term": "OPR", "definition": "policy rate"}], "cite": {"author": "x"}}
        sha_def = stor.sha256_json(definisi)
        stor.tulis_json_atomik(data / "meta" / i / f"{sha_def}.json.gz", definisi, gz=True)
        semasa["meta"][i] = {"sha_definisi": sha_def, "cap": {"last_updated": "2026-11-02T00:00:00+08:00"}}
    stor.tulis_json_atomik(state / "semasa.json", semasa)
    sejarah.bina(data, state, cetak=lambda *_: None)
    p = d / "config" / "vintaj.json"
    p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"simpan": {"data_dir": str(d / "data"), "state_dir": str(d / "state")}}))
    return p


@unittest.skipIf(duckdb is None, "perlu duckdb")
class UjiEnjin(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="vintaj-mcp-"))
        self.k = konfig.muat(bina_arkib(self.d))
        self.e = Enjin(GudangArkib(self.k), self.k)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_cari_dalam_bahasa_melayu(self):
        r = self.e.cari("pinjaman isi rumah")
        self.assertEqual(r["results"][0]["dataset_id"], "loans_y")
        self.assertEqual(self.e.cari("kadar dasar semalaman")["results"][0]["dataset_id"], "opr_x")

    def test_soal_semasa_dan_as_of(self):
        semasa = self.e.soal("SELECT opr FROM opr_x WHERE date = DATE '2026-11-05'")
        self.assertEqual(semasa["rows"], [[3.0]])
        dulu = self.e.soal("SELECT opr FROM opr_x WHERE date = DATE '2026-11-05'", as_of="2026-11-01T12:00:00Z")
        self.assertEqual(dulu["rows"], [[2.75]])
        self.assertEqual(dulu["as_of_utc"], "2026-11-01 12:00:00")
        awal = self.e.soal("SELECT count(*) FROM opr_x", as_of="2026-10-01")
        self.assertEqual(awal["rows"], [[0]])
        self.assertTrue(awal["warnings"])

    def test_revisi_dan_versi(self):
        rv = self.e.revisi("opr_x")["revisions"]
        self.assertEqual([(r["column"], r["old"], r["new"]) for r in rv], [("opr", "2.75", "3.0")])
        v = self.e.versi("opr_x")["versions"]
        self.assertEqual([x["values_revised"] for x in v], [1, 0])

    def test_sql_berbahaya_disekat(self):
        for sql in ["DROP TABLE opr_x", "SELECT 1; SELECT 2", "COPY opr_x TO '/tmp/x.csv'", "ATTACH 'x.db'",
                    "INSTALL httpfs", "SELECT * FROM read_csv('/etc/passwd')"]:
            with self.assertRaises(RalatSoal, msg=sql):
                self.e.soal(sql)
        with self.assertRaises(RalatSoal):
            self.e.soal("SELECT * FROM opr_x, read_text('/etc/hostname')")

    def test_had_baris_dan_rentetan_bernoktah_koma(self):
        r = self.e.soal("SELECT 'a;b' AS s, * FROM opr_x", had_baris=1)
        self.assertEqual((r["row_count"], r["truncated"]), (1, True))

    def test_masa_utc(self):
        self.assertEqual(masa_utc("2026-12-01"), "2026-12-01 23:59:59")
        self.assertEqual(masa_utc("2026-12-01T08:00:00+08:00"), "2026-12-01 00:00:00")
        self.assertEqual(bersih_sql("-- komen\nSELECT 1;"), "SELECT 1")

    def test_terangkan(self):
        t = self.e.terangkan("opr_x")
        self.assertEqual((t["rows"], t["has_vintage_history"]), (2, True))
        self.assertIn("Bank Negara Malaysia", t["source_note"])


@unittest.skipIf(duckdb is None or mcp is None, "perlu mcp + duckdb")
class UjiPelayanMcp(unittest.TestCase):
    def test_stdio_hujung_ke_hujung(self):
        from mcp import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        d = Path(tempfile.mkdtemp(prefix="vintaj-mcp-"))
        try:
            cfg = bina_arkib(d)

            async def main():
                p = StdioServerParameters(command=sys.executable, args=["-m", "vintaj", "mcp", "--arkib"],
                                          cwd=str(Path(__file__).resolve().parent.parent),
                                          env={**os.environ, "VINTAJ_KONFIG": str(cfg)})
                async with stdio_client(p) as (r, w):
                    async with ClientSession(r, w) as s:
                        await s.initialize()
                        nama = sorted(t.name for t in (await s.list_tools()).tools)
                        res = await s.call_tool("query", {"sql": "SELECT opr FROM opr_x ORDER BY date DESC LIMIT 1",
                                                          "as_of": "2026-11-01T12:00:00Z"})
                        return nama, json.loads(res.content[0].text)

            nama, hasil = asyncio.run(asyncio.wait_for(main(), 60))
            self.assertEqual(nama, ["describe_dataset", "get_revisions", "list_versions", "query", "search_datasets"])
            self.assertEqual(hasil["rows"], [[2.75]])
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
