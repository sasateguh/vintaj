"""Hurai katalog data.bnm.gov.my: baris jadual katalog + metadata (props Astro) halaman setiap dataset."""

from __future__ import annotations

import html
import json
import re

_BARIS = re.compile(r"<tr\s+data-row\b([^>]*)>", re.S)
_ATRIB = re.compile(r'\b(data-[a-z-]+)(?:="([^"]*)")?')
_PULAU = re.compile(r'<astro-island\b[^>]*\bprops="([^"]*)"', re.S)

# Medan baris katalog yang disimpan (nama atribut HTML -> kunci).
_MEDAN_BARIS = {
    "data-id": "id",
    "data-category": "kategori",
    "data-section": "seksyen",
    "data-freq": "kekerapan",
    "data-key": "obs_akhir",
    "data-start": "obs_awal",
    "data-title": "tajuk",
    "data-desc": "huraian",
    "data-tags": "tag",
}


def senarai_katalog(teks_html: str) -> list[dict]:
    """Senarai dataset dari jadual katalog (satu <tr data-row> setiap dataset)."""
    hasil = []
    dilihat = set()
    for m in _BARIS.finditer(teks_html):
        rek = {}
        for nama, nilai in _ATRIB.findall(m.group(1)):
            if nama in _MEDAN_BARIS:
                rek[_MEDAN_BARIS[nama]] = html.unescape(nilai or "")
        i = rek.get("id")
        if not i or i in dilihat:
            continue
        if not re.fullmatch(r"[a-z0-9_\-]+", i):
            continue  # id pelik = jangan bina URL daripadanya
        dilihat.add(i)
        hasil.append(rek)
    return hasil


def _nyahkod(x):
    """Format props Astro: [0, nilai] = nilai biasa/objek, [1, senarai] = tatasusunan."""
    if isinstance(x, list) and len(x) == 2 and isinstance(x[0], int):
        jenis, nilai = x
        if jenis == 0:
            return _nyahkod(nilai)
        if jenis == 1 and isinstance(nilai, list):
            return [_nyahkod(i) for i in nilai]
        return nilai
    if isinstance(x, dict):
        return {k: _nyahkod(v) for k, v in x.items()}
    return x


def meta_dataset(teks_html: str) -> dict | None:
    """Metadata satu dataset (tajuk, medan, glosari, last_updated, status, cite...) atau None."""
    for m in _PULAU.finditer(teks_html):
        try:
            props = json.loads(html.unescape(m.group(1)))
        except json.JSONDecodeError:
            continue
        d = _nyahkod(props)
        if not isinstance(d, dict):
            continue
        for v in d.values():
            if isinstance(v, dict) and "fields" in v and "download" in v:
                return v
    return None


# Pratonton yang berubah setiap kemas kini data — tidak disimpan langsung.
MEDAN_PRATONTON = ("sample_data", "chart")
# Cap kemas kini: berubah setiap kali data dikemas kini — direkod dalam log (kecil), bukan objek baharu.
MEDAN_CAP = ("last_updated", "data_as_of", "last_obs", "next_update", "download")


def pecah_meta(meta: dict) -> tuple[dict, dict]:
    """Pulang (definisi, cap). Definisi = tajuk, medan, glosari, metodologi, status... (objek disimpan
    hanya bila ia berubah). Cap = cap masa + saiz muat turun (direkod setiap perubahan dalam log)."""
    definisi = {k: v for k, v in meta.items() if k not in MEDAN_PRATONTON and k not in MEDAN_CAP}
    cap = {k: meta.get(k) for k in MEDAN_CAP if k in meta}
    return definisi, cap
