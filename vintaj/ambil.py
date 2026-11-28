"""HTTP sopan: GET bersyarat (ETag / Last-Modified), cuba semula, tunda antara permintaan. Stdlib sahaja."""

from __future__ import annotations

import hashlib
import os
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Jawapan:
    status: int  # 200, 304, atau kod ralat (0 = ralat rangkaian)
    etag: str | None = None
    last_modified: str | None = None
    fail: Path | None = None  # fail sementara (200 sahaja)
    sha256: str | None = None
    bait: int = 0
    ralat: str | None = None


class Pengambil:
    def __init__(self, http: dict):
        self.ejen = http["ejen"]
        self.tunda = float(http.get("tunda_saat", 0.4))
        self.tamat = float(http.get("tamat_saat", 120))
        self.cuba = int(http.get("cuba_semula", 3))
        self.tunda_cuba = float(http.get("tunda_cuba_semula_saat", 5))
        # 403 termasuk: Cloudflare menahan sementara permintaan berturut dari IP pusat data (diukur 28 Nov 2026).
        self.kod_cuba = set(http.get("kod_cuba_semula", [403, 429, 500, 502, 503, 504]))
        self._akhir = 0.0

    def _rehat(self) -> None:
        baki = self.tunda - (time.monotonic() - self._akhir)
        if baki > 0:
            time.sleep(baki)
        self._akhir = time.monotonic()

    def teks(self, url: str) -> str:
        """GET halaman HTML (tanpa syarat). Raise bila gagal selepas cuba semula."""
        j = self.fail(url, None, None, folder_tmp=None)
        if j.status != 200 or j.fail is None:
            raise RuntimeError(f"GET {url} gagal: {j.status} {j.ralat or ''}".strip())
        try:
            return j.fail.read_text(encoding="utf-8", errors="replace")
        finally:
            j.fail.unlink(missing_ok=True)

    def fail(self, url: str, etag: str | None, last_modified: str | None,
             folder_tmp: Path | None) -> Jawapan:
        kepala = {"User-Agent": self.ejen, "Accept-Encoding": "identity"}
        if etag:
            kepala["If-None-Match"] = etag
        if last_modified:
            kepala["If-Modified-Since"] = last_modified
        ralat_akhir = None
        for cubaan in range(1, self.cuba + 1):
            self._rehat()
            req = urllib.request.Request(url, headers=kepala)
            try:
                with urllib.request.urlopen(req, timeout=self.tamat) as r:
                    return self._simpan_badan(r, folder_tmp)
            except urllib.error.HTTPError as e:
                if e.code == 304:
                    return Jawapan(status=304, etag=etag, last_modified=last_modified)
                ralat_akhir = f"HTTP {e.code}"
                if e.code in self.kod_cuba and cubaan < self.cuba:
                    tunggu = _retry_after(e.headers.get("Retry-After")) or self.tunda_cuba * cubaan
                    time.sleep(min(tunggu, 120))
                    continue
                return Jawapan(status=e.code, ralat=ralat_akhir)
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                ralat_akhir = f"{type(e).__name__}: {e}"[:200]
                if cubaan < self.cuba:
                    time.sleep(self.tunda_cuba * cubaan)
                    continue
        return Jawapan(status=0, ralat=ralat_akhir)

    def _simpan_badan(self, r, folder_tmp: Path | None) -> Jawapan:
        if folder_tmp is not None:
            folder_tmp.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".muat.", dir=folder_tmp)
        h = hashlib.sha256()
        n = 0
        try:
            with os.fdopen(fd, "wb") as f:
                for ketul in iter(lambda: r.read(1 << 20), b""):
                    f.write(ketul)
                    h.update(ketul)
                    n += len(ketul)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        panjang = r.headers.get("Content-Length")
        if panjang is not None and panjang.isdigit() and int(panjang) != n:
            Path(tmp).unlink(missing_ok=True)
            return Jawapan(status=0, ralat=f"badan terpotong: {n} != Content-Length {panjang}")
        return Jawapan(status=200, etag=r.headers.get("ETag"),
                       last_modified=r.headers.get("Last-Modified"),
                       fail=Path(tmp), sha256=h.hexdigest(), bait=n)


def _retry_after(nilai: str | None) -> float | None:
    if nilai and nilai.strip().isdigit():
        return float(nilai.strip())
    return None
