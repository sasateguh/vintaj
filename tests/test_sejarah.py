"""Ujian sejarah vintaj: versi sintetik -> sejarah SCD2, revisi, segmen skema, bina semula tepat."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

try:
    import duckdb
except ImportError:  # pragma: no cover
    duckdb = None

if duckdb is not None:
    from vintaj import sejarah, stor


@unittest.skipIf(duckdb is None, "perlu duckdb (pip install 'vintaj[sejarah]')")
class UjiSejarah(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="vintaj-sej-"))
        self.data = self.d / "data"
        self.state = self.d / "state"
        self.con = duckdb.connect()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def versi(self, masa: str, sql: str, i: str = "x_monthly"):
        tmp = self.d / "tmp.parquet"
        self.con.execute(f"COPY ({sql}) TO '{tmp}' (FORMAT parquet)")
        sha = stor.sha256_fail(tmp)
        stor.simpan_objek(self.data, tmp, sha, "parquet")
        stor.tambah_jsonl(self.data / "catatan" / "fail.jsonl",
                          {"masa": masa, "id": i, "status": 200, "sha256": sha, "bait": 1})
        return sha

    def asof(self, masa: str, i: str = "x_monthly"):
        p = self.data / "sejarah" / f"{i}.parquet"
        return sorted(self.con.execute(
            f"SELECT * EXCLUDE (vintaj_dari, vintaj_hingga) FROM read_parquet('{p}') "
            f"WHERE vintaj_dari <= {sejarah.ts(masa)} AND (vintaj_hingga IS NULL OR vintaj_hingga > {sejarah.ts(masa)})"
        ).fetchall())

    V1 = ("SELECT * FROM (VALUES (DATE '2026-01-01', 'loans', 1, 10.0), (DATE '2026-02-01', 'loans', 1, 11.0), "
          "(DATE '2026-03-01', 'loans', 1, 12.0)) t(date, item, item_level, value)")
    V2 = ("SELECT * FROM (VALUES (DATE '2026-02-01', 'loans', 1, 11.5), (DATE '2026-03-01', 'loans', 1, 12.0), "
          "(DATE '2026-04-01', 'loans', 1, 13.0)) t(date, item, item_level, value)")

    def test_semakan_tambah_buang_dan_bina_semula(self):
        self.versi("2026-11-01T00:00:00Z", self.V1)
        self.versi("2026-11-02T00:00:00Z", self.V2)
        r = sejarah.bina(self.data, self.state, cetak=lambda *_: None)
        self.assertEqual(r["ralat"], [])
        self.assertEqual(r["semakan"], 1)
        self.assertEqual(len(self.asof("2026-11-01T12:00:00Z")), 3)
        v2 = self.asof("2026-11-02T00:00:00Z")
        self.assertIn((__import__("datetime").date(2026, 2, 1), "loans", 1, 11.5), v2)
        self.assertNotIn(11.0, [x[3] for x in v2])
        rv = self.con.execute(f"SELECT kunci, lajur, lama, baru FROM read_parquet('{self.data}/revisi/x_monthly.parquet')").fetchall()
        self.assertEqual(len(rv), 1)
        self.assertEqual(rv[0][1:], ("value", "11.0", "11.5"))
        self.assertEqual(json.loads(rv[0][0]), {"date": "2026-02-01", "item": "loans", "item_level": 1})
        h = sejarah.sahkan(self.data, cetak=lambda *_: None)
        self.assertEqual((h["disemak"], h["padan"]), (2, 2))
        st = json.loads((self.state / "sejarah.json").read_text())
        self.assertEqual(st["x_monthly"]["kunci"], ["date", "item", "item_level"])
        vv = self.con.execute(f"SELECT n_baris, n_tambah, n_buang, n_semakan FROM read_parquet('{self.data}/versi.parquet') ORDER BY dilihat").fetchall()
        self.assertEqual(vv, [(3, 3, 0, 0), (3, 2, 2, 1)])

    def test_bertambah_tidak_mengulang_versi_lama(self):
        self.versi("2026-11-01T00:00:00Z", self.V1)
        sejarah.bina(self.data, self.state, cetak=lambda *_: None)
        self.versi("2026-11-02T00:00:00Z", self.V2)
        r = sejarah.bina(self.data, self.state, cetak=lambda *_: None)
        self.assertEqual(r["versi_diguna"], 1)
        r = sejarah.bina(self.data, self.state, cetak=lambda *_: None)
        self.assertEqual(r["versi_diguna"], 0)
        self.assertEqual(sejarah.sahkan(self.data, cetak=lambda *_: None)["padan"], 2)

    def test_skema_berubah_jadi_segmen_baharu(self):
        self.versi("2026-11-01T00:00:00Z", self.V1)
        self.versi("2026-11-02T00:00:00Z", "SELECT *, 'x' AS note FROM (" + self.V2 + ")")
        r = sejarah.bina(self.data, self.state, cetak=lambda *_: None)
        self.assertEqual(r["skema_berubah"], ["x_monthly"])
        seg = self.data / "sejarah" / "x_monthly.s1.parquet"
        self.assertTrue(seg.exists())
        terbuka = self.con.execute(f"SELECT count(*) FROM read_parquet('{seg}') WHERE vintaj_hingga IS NULL").fetchone()[0]
        self.assertEqual(terbuka, 0)
        self.assertEqual(len(self.asof("2026-11-02T00:00:00Z")), 3)

    def test_objek_hilang_henti_dataset_itu_sahaja(self):
        self.versi("2026-11-01T00:00:00Z", self.V1)
        sha2 = self.versi("2026-11-02T00:00:00Z", self.V2)
        self.versi("2026-11-01T00:00:00Z", self.V1, i="y_daily")
        stor.laluan_objek(self.data, sha2, "parquet").unlink()
        r = sejarah.bina(self.data, self.state, cetak=lambda *_: None)
        self.assertEqual(len(r["ralat"]), 1)
        self.assertIn("x_monthly", r["ralat"][0])
        self.assertTrue((self.data / "sejarah" / "y_daily.parquet").exists())

    def test_baris_pendua_ditutup_satu_satu(self):
        self.versi("2026-11-01T00:00:00Z", "SELECT * FROM (VALUES (1, 'a'), (1, 'a')) t(n, s)")
        self.versi("2026-11-02T00:00:00Z", "SELECT * FROM (VALUES (1, 'a')) t(n, s)")
        sejarah.bina(self.data, self.state, cetak=lambda *_: None)
        self.assertEqual(len(self.asof("2026-11-01T00:00:00Z")), 2)
        self.assertEqual(len(self.asof("2026-11-02T00:00:00Z")), 1)
        self.assertEqual(sejarah.sahkan(self.data, cetak=lambda *_: None)["padan"], 2)


if __name__ == "__main__":
    unittest.main()
