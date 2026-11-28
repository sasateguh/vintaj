"""Ujian pakej set data: kad diisi dari data, sahkan dahulu, log larian ditapis."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

try:
    import duckdb  # noqa: F401
except ImportError:  # pragma: no cover
    duckdb = None


@unittest.skipIf(duckdb is None, "perlu duckdb")
class UjiPakej(unittest.TestCase):
    def test_pakej_kad_dari_data(self):
        from tests.test_mcp import bina_arkib
        from vintaj import konfig, pakej, stor
        d = Path(tempfile.mkdtemp(prefix="vintaj-pakej-"))
        try:
            k = konfig.muat(bina_arkib(d))
            stor.tambah_jsonl(k.data_dir / "bnm" / "catatan" / "larian.jsonl",
                              {"mula": "2026-11-01T00:00:00Z", "diperiksa": 2, "ralat": 0, "status": "ok",
                               "ralat_id": ["rahsia:403"]})
            t = d / "kad.md"
            t.write_text("D={{dataset}} V={{versi}} R={{revisi}} S={{disahkan}}\n{{jadual_seksyen}}\n")
            st = pakej.bina(k, d / "keluar", templat=t, cetak=lambda *_: None)
            kad = (d / "keluar" / "README.md").read_text()
            self.assertIn("D=2 V=3 R=1 S=3/3", kad)
            self.assertEqual(st["dataset_disemak_semula"], 1)
            larian = (d / "keluar" / "bnm" / "catatan" / "larian.jsonl").read_text()
            self.assertNotIn("ralat_id", larian)
            self.assertTrue((d / "keluar" / "bnm" / "sejarah" / "opr_x.parquet").exists())
            t.write_text("{{tiada_kunci}}")
            with self.assertRaises(ValueError):
                pakej.bina(k, d / "keluar2", templat=t, cetak=lambda *_: None)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
