"""Ujian tangkapan vintaj atas pelayan HTTP palsu tempatan (tiada rangkaian luar, tiada notifikasi)."""

from __future__ import annotations

import gzip
import hashlib
import html
import json
import os
import shutil
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from vintaj import konfig, tangkap

os.environ["VINTAJ_TANPA_NOTIFY"] = "1"


class Palsu:
    """Keadaan pelayan palsu yang boleh diubah ujian."""

    def __init__(self):
        self.ids = ["a_daily", "b_monthly"]
        self.fail = {"a_daily": b"PAR1-a-v1", "b_monthly": b"PAR1-b-v1"}
        self.status = {}  # id -> kod paksa (cth 404, 403)
        self.meta = {i: {"title": f"T {i}", "status": "active", "last_updated": "2026-11-01T00:00:00+08:00"}
                     for i in self.ids}

    def katalog_html(self) -> str:
        baris = "".join(
            f'<tr data-row data-category="c" data-section="s" data-freq="daily" data-key="2026-11-27" '
            f'data-start="2000-01-01" data-id="{i}" data-title="Tajuk {i}" data-desc="Huraian" data-tags></tr>'
            for i in self.ids)
        return f"<html><table><tbody>{baris}</tbody></table></html>"

    def halaman_html(self, i: str) -> str:
        m = self.meta[i]
        props = {"data": [0, {
            "title": [0, m["title"]], "status": [0, m["status"]],
            "last_updated": [0, m["last_updated"]],
            "fields": [1, [[0, {"name": [0, "date"], "type": [0, "Date"]}]]],
            "download": [0, {"parquet": [0, {"n_rows": [0, 1]}]}],
            "sample_data": [1, [[0, {"date": [0, "2026-11-27"]}]]],
        }]}
        return f'<astro-island uid="x" props="{html.escape(json.dumps(props))}"></astro-island>'


def pelayan(palsu: Palsu):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _hantar(self, kod, badan=b"", kepala=None):
            self.send_response(kod)
            for k, v in (kepala or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(badan)))
            self.end_headers()
            self.wfile.write(badan)

        def do_GET(self):
            p = self.path
            if p == "/data-catalogue":
                return self._hantar(200, palsu.katalog_html().encode())
            if p.startswith("/data-catalogue/"):
                i = p.rsplit("/", 1)[1]
                return self._hantar(200, palsu.halaman_html(i).encode())
            if p.startswith("/dataset/") and p.endswith(".parquet"):
                i = p[len("/dataset/"):-len(".parquet")]
                if i in palsu.status:
                    return self._hantar(palsu.status[i])
                badan = palsu.fail[i]
                etag = '"' + hashlib.md5(badan).hexdigest() + '"'
                if self.headers.get("If-None-Match") == etag:
                    return self._hantar(304)
                return self._hantar(200, badan, {"ETag": etag, "Last-Modified": "Fri, 27 Nov 2026 01:00:00 GMT"})
            return self._hantar(404)

    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


class UjiTangkap(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="vintaj-uji-"))
        self.palsu = Palsu()
        self.s = pelayan(self.palsu)
        asas = f"http://127.0.0.1:{self.s.server_address[1]}"
        cfg = json.loads(konfig.LALAI.read_text())
        cfg["sumber"] = {"bnm": dict(cfg["sumber"]["bnm"],
                                     katalog_url=f"{asas}/data-catalogue",
                                     halaman_url=f"{asas}/data-catalogue/{{id}}",
                                     fail_url=f"{asas}/dataset/{{id}}.parquet")}
        cfg["http"].update({"tunda_saat": 0, "cuba_semula": 2, "tunda_cuba_semula_saat": 0})
        cfg["simpan"].update({"data_dir": str(self.d / "data"), "state_dir": str(self.d / "state"),
                              "ruang_min_gb": 0})
        cfg["amaran"]["notify"] = ""
        (self.d / "config").mkdir()
        p = self.d / "config" / "vintaj.json"
        p.write_text(json.dumps(cfg))
        self.k = konfig.muat(p)
        self.data = self.d / "data" / "bnm"

    def tearDown(self):
        self.s.shutdown()
        self.s.server_close()
        shutil.rmtree(self.d, ignore_errors=True)

    def jalan(self, **kw):
        return tangkap.jalan(self.k, "bnm", cetak=lambda *_: None, **kw)

    def log(self, nama):
        p = self.data / "catatan" / nama
        return [json.loads(b) for b in p.read_text().splitlines()] if p.exists() else []

    def test_larian_pertama_simpan_semua_kedua_304(self):
        r1 = self.jalan()
        self.assertEqual((r1["status"], r1["baharu"], r1["sama"]), ("ok", 2, 0))
        self.assertEqual(len(list((self.data / "objek").rglob("*.parquet"))), 2)
        r2 = self.jalan()
        self.assertEqual((r2["baharu"], r2["sama"]), (0, 2))
        self.assertEqual(len(self.log("fail.jsonl")), 2)

    def test_kandungan_berubah_jadi_vintaj_baharu(self):
        self.jalan()
        sha1 = hashlib.sha256(b"PAR1-a-v1").hexdigest()
        self.palsu.fail["a_daily"] = b"PAR1-a-v2"
        r = self.jalan()
        self.assertEqual(r["baharu"], 1)
        akhir = self.log("fail.jsonl")[-1]
        self.assertEqual(akhir["id"], "a_daily")
        self.assertEqual(akhir["sha256_sebelum"], sha1)
        self.assertEqual(akhir["sha256"], hashlib.sha256(b"PAR1-a-v2").hexdigest())

    def test_404_direkod_sekali_dan_pemulihan_direkod(self):
        self.jalan()
        self.palsu.status["b_monthly"] = 404
        self.jalan()
        self.jalan()
        status = [r for r in self.log("fail.jsonl") if r["id"] == "b_monthly" and r["status"] == 404]
        self.assertEqual(len(status), 1)
        del self.palsu.status["b_monthly"]
        self.jalan()
        akhir = self.log("fail.jsonl")[-1]
        self.assertEqual((akhir["id"], akhir.get("pulih_dari")), ("b_monthly", 404))

    def test_403_sementara_tidak_masuk_indeks_vintaj(self):
        self.jalan()
        self.palsu.status["a_daily"] = 403
        r = self.jalan()
        self.assertEqual(r["ralat"], 1)
        self.assertFalse([x for x in self.log("fail.jsonl") if x.get("status") == 403])
        del self.palsu.status["a_daily"]
        self.jalan()
        self.assertFalse([x for x in self.log("fail.jsonl") if "pulih_dari" in x])

    def test_katalog_mengecil_luar_biasa_tidak_dipercayai(self):
        self.palsu.ids = ["a_daily", "b_monthly", "c1", "c2", "c3", "c4"]
        for i in ["c1", "c2", "c3", "c4"]:
            self.palsu.fail[i] = f"PAR1-{i}".encode()
            self.palsu.meta[i] = dict(self.palsu.meta["a_daily"])
        self.jalan()
        self.palsu.ids = ["a_daily"]
        r = self.jalan()
        self.assertEqual(r["status"], "gagal")
        self.assertIn("mengecil", r["ralat_katalog"])
        semasa = json.loads((self.d / "state" / "bnm" / "semasa.json").read_text())
        self.assertEqual(len(semasa["katalog"]["ids"]), 6)

    def test_meta_definisi_lwn_cap(self):
        self.jalan(paksa_meta=True)
        n_obj = len(list((self.data / "meta").rglob("*.json.gz")))
        self.assertEqual(n_obj, 2)
        self.palsu.meta["a_daily"]["last_updated"] = "2026-11-28T00:00:00+08:00"  # cap sahaja
        self.jalan(paksa_meta=True)
        self.assertEqual(len(list((self.data / "meta").rglob("*.json.gz"))), 2)
        self.palsu.meta["a_daily"]["status"] = "discontinued"  # definisi
        self.jalan(paksa_meta=True)
        self.assertEqual(len(list((self.data / "meta").rglob("*.json.gz"))), 3)
        rek = [r for r in self.log("meta.jsonl") if r["id"] == "a_daily"]
        self.assertEqual([r["definisi_berubah"] for r in rek], [True, False, True])
        obj = sorted((self.data / "meta" / "a_daily").glob("*.json.gz"), key=os.path.getmtime)[-1]
        self.assertNotIn("sample_data", json.loads(gzip.decompress(obj.read_bytes())))

    def test_ruang_cakera_rendah_tidak_menulis_objek(self):
        cfg = json.loads((self.d / "config" / "vintaj.json").read_text())
        cfg["simpan"]["ruang_min_gb"] = 10 ** 9
        (self.d / "config" / "vintaj.json").write_text(json.dumps(cfg))
        self.k = konfig.muat(self.d / "config" / "vintaj.json")
        r = self.jalan()
        self.assertEqual(r["baharu"], 0)
        self.assertFalse(list((self.data / "objek").rglob("*.parquet")) if (self.data / "objek").exists() else [])
        self.assertTrue(all(x["status"] == "langkau-ruang" for x in self.log("fail.jsonl")))

    def test_pemutus_henti_awal_bila_terus_disekat(self):
        self.palsu.ids = [f"d{n}" for n in range(10)]
        for i in self.palsu.ids:
            self.palsu.fail[i] = i.encode()
            self.palsu.meta[i] = dict(self.palsu.meta["a_daily"])
            self.palsu.status[i] = 403
        cfg = json.loads((self.d / "config" / "vintaj.json").read_text())
        cfg["http"]["pemutus"] = {"ralat_berturut": 3, "rehat_saat": 0}
        (self.d / "config" / "vintaj.json").write_text(json.dumps(cfg))
        self.k = konfig.muat(self.d / "config" / "vintaj.json")
        r = self.jalan()
        self.assertEqual(r["status"], "gagal")
        self.assertIn("dihenti_awal", r)
        self.assertEqual(r["diperiksa"], 6)  # 3 sebelum rehat + 3 selepas rehat, kemudian henti
        self.assertFalse(self.log("fail.jsonl"))


if __name__ == "__main__":
    unittest.main()
