"""Gudang data untuk MCP: arkib tempatan (hos yang menjalankan tangkap) atau jarak jauh (portal + set data vintaj terbitan).

Antara muka sama untuk kedua-duanya:
  katalog() -> senarai dataset        meta(id) -> definisi + cap kemas kini
  fail(id) -> Parquet semasa          sejarah(id) / revisi(id) / versi() -> Parquet vintaj atau None
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from . import katalog as katalog_mod
from . import stor
from .ambil import Pengambil
from .konfig import Konfig


class GudangArkib:
    """Baca arkib vintaj tempatan (data_dir/<sumber>)."""

    jenis = "arkib"

    def __init__(self, k: Konfig, sumber: str = "bnm"):
        self.k = k
        self.sumber = sumber
        self.src = k.sumber(sumber)
        self.d = k.data_dir / sumber
        self._semasa = None
        self._semasa_masa = 0.0

    def _st(self) -> dict:
        if self._semasa is None or time.time() - self._semasa_masa > 60:
            self._semasa = stor.baca_json(self.k.state_dir / self.sumber / "semasa.json", {}) or {}
            self._semasa_masa = time.time()
        return self._semasa

    def katalog(self) -> list[dict]:
        fail = sorted((self.d / "katalog").glob("*.json.gz"))
        return stor.baca_json(fail[-1], []) if fail else []

    def meta(self, i: str) -> dict | None:
        m = self._st().get("meta", {}).get(i)
        if not m:
            return None
        p = self.d / "meta" / i / f"{m['sha_definisi']}.json.gz"
        definisi = stor.baca_json(p, None)
        if definisi is None:
            return None
        return {**definisi, **(m.get("cap") or {})}

    def fail(self, i: str) -> Path | None:
        f = self._st().get("fail", {}).get(i)
        if not f or not f.get("sha256"):
            return None
        p = stor.laluan_objek(self.d, f["sha256"], self.src.get("format", "parquet"))
        return p if p.exists() else None

    def sejarah(self, i: str) -> Path | None:
        p = self.d / "sejarah" / f"{i}.parquet"
        return p if p.exists() else None

    def revisi(self, i: str) -> Path | None:
        p = self.d / "revisi" / f"{i}.parquet"
        return p if p.exists() else None

    def versi(self) -> Path | None:
        p = self.d / "versi.parquet"
        return p if p.exists() else None


class GudangJauh:
    """Portal semasa (GET bersyarat ke cache) + set data vintaj terbitan untuk sejarah/revisi/versi."""

    jenis = "jauh"

    def __init__(self, k: Konfig, sumber: str = "bnm"):
        self.k = k
        self.sumber = sumber
        self.src = k.sumber(sumber)
        self.m = k.mentah["mcp"]
        self.c = k.cache_dir / sumber
        self.peng = Pengambil(k.http)

    def _segar(self, p: Path, saat: float) -> bool:
        return p.exists() and time.time() - p.stat().st_mtime < saat

    def katalog(self) -> list[dict]:
        p = self.c / "katalog.json"
        if not self._segar(p, self.m["segar_katalog_jam"] * 3600):
            try:
                senarai = katalog_mod.senarai_katalog(self.peng.teks(self.src["katalog_url"]))
                if senarai:
                    stor.tulis_json_atomik(p, senarai)
            except Exception:  # noqa: BLE001 — guna salinan lama bila ada
                pass
        return stor.baca_json(p, []) or []

    def meta(self, i: str) -> dict | None:
        p = self.c / "meta" / f"{i}.json"
        if not self._segar(p, self.m["segar_meta_jam"] * 3600):
            try:
                m = katalog_mod.meta_dataset(self.peng.teks(self.src["halaman_url"].format(id=i)))
                if m:
                    definisi, cap = katalog_mod.pecah_meta(m)
                    stor.tulis_json_atomik(p, {**definisi, **cap})
            except Exception:  # noqa: BLE001
                pass
        return stor.baca_json(p, None)

    def _muat(self, url: str, p: Path, saat: float) -> Path | None:
        """GET bersyarat ke cache; salinan lama dipakai bila rangkaian gagal."""
        if self._segar(p, saat):
            return p
        kepala = stor.baca_json(p.with_suffix(p.suffix + ".kepala.json"), {}) or {}
        j = self.peng.fail(url, kepala.get("etag") if p.exists() else None,
                           kepala.get("last_modified") if p.exists() else None, folder_tmp=p.parent)
        if j.status == 200 and j.fail is not None:
            p.parent.mkdir(parents=True, exist_ok=True)
            j.fail.replace(p)
            stor.tulis_json_atomik(p.with_suffix(p.suffix + ".kepala.json"),
                                   {"etag": j.etag, "last_modified": j.last_modified, "sha256": j.sha256})
            return p
        if j.status == 304 and p.exists():
            p.touch()
            return p
        return p if p.exists() else None

    def fail(self, i: str) -> Path | None:
        if not _id_sah(i):
            return None
        return self._muat(self.src["fail_url"].format(id=i), self.c / "fail" / f"{i}.parquet",
                          self.m["segar_fail_minit"] * 60)

    def _vintaj(self, laluan: str, p: Path) -> Path | None:
        url = self.m.get("vintaj_url")
        if not url:
            return None
        return self._muat(url.format(sumber=self.sumber, laluan=laluan), p, self.m["segar_katalog_jam"] * 3600)

    def sejarah(self, i: str) -> Path | None:
        return self._vintaj(f"sejarah/{i}.parquet", self.c / "sejarah" / f"{i}.parquet") if _id_sah(i) else None

    def revisi(self, i: str) -> Path | None:
        return self._vintaj(f"revisi/{i}.parquet", self.c / "revisi" / f"{i}.parquet") if _id_sah(i) else None

    def versi(self) -> Path | None:
        return self._vintaj("versi.parquet", self.c / "versi.parquet")


def _id_sah(i: str) -> bool:
    import re
    return bool(re.fullmatch(r"[a-z0-9_\-]{1,100}", i or ""))


def istilah() -> dict[str, list[str]]:
    p = Path(__file__).resolve().parent / "istilah.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    return {k: v for k, v in d.items() if not k.startswith("_")}
