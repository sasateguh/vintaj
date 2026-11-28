"""Bina pakej set data terbitan (Hugging Face + Zenodo) dari arkib: jadual vintaj + indeks + kad dwibahasa.

Setiap angka dalam kad dijana dari data dalam pakej itu sendiri (bukan ditaip). Fail objek asal TIDAK diedar semula:
setiap versi dibina semula dari sejarah dan dibanding dengan fail asal (`vintaj sahkan`) sebelum pakej dibina.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import duckdb

from . import __version__, stor
from .sejarah import sahkan

_LARIAN_AWAM = ("mula", "tamat", "diperiksa", "baharu", "sama", "ralat", "status", "meta_diperiksa",
                "meta_berubah", "katalog_berubah", "dihenti_awal")


def _lit(p) -> str:
    return "'" + str(p).replace("'", "''") + "'"


def bina(k, keluar: Path, sumber: str = "bnm", templat: Path | None = None, cetak=print) -> dict:
    d = k.data_dir / sumber
    h = sahkan(d, cetak=cetak)
    if h["tak_padan"]:
        raise RuntimeError(f"sahkan gagal: {h['tak_padan'][:3]} — pakej TIDAK dibina")
    o = keluar / sumber
    for sub in ("sejarah", "revisi", "meta", "catatan"):
        shutil.rmtree(o / sub, ignore_errors=True)
    (o / "sejarah").mkdir(parents=True, exist_ok=True)
    for p in sorted((d / "sejarah").glob("*.parquet")):
        shutil.copy2(p, o / "sejarah" / p.name)
    if (d / "revisi").exists():
        (o / "revisi").mkdir(parents=True, exist_ok=True)
        for p in sorted((d / "revisi").glob("*.parquet")):
            shutil.copy2(p, o / "revisi" / p.name)
    shutil.copy2(d / "versi.parquet", o / "versi.parquet")

    semasa = stor.baca_json(k.state_dir / sumber / "semasa.json", {})
    katalog = stor.baca_json(sorted((d / "katalog").glob("*.json.gz"))[-1], [])
    con = duckdb.connect()
    kat_json = o / ".katalog.json"
    kat_json.write_text(json.dumps(katalog, ensure_ascii=False))
    con.execute(f"COPY (SELECT * FROM read_json_auto({_lit(kat_json)}) ORDER BY id) TO {_lit(o / 'katalog.parquet')} "
                f"(FORMAT parquet, COMPRESSION zstd)")
    kat_json.unlink()

    (o / "meta").mkdir(parents=True, exist_ok=True)
    for i, m in sorted(semasa.get("meta", {}).items()):
        definisi = stor.baca_json(d / "meta" / i / f"{m['sha_definisi']}.json.gz", None)
        if definisi is not None:
            (o / "meta" / f"{i}.json").write_text(json.dumps({**definisi, **(m.get("cap") or {})},
                                                              ensure_ascii=False, indent=1, sort_keys=True))
    (o / "catatan").mkdir(parents=True, exist_ok=True)
    for nama in ("fail.jsonl", "katalog.jsonl", "meta.jsonl"):
        if (d / "catatan" / nama).exists():
            shutil.copy2(d / "catatan" / nama, o / "catatan" / nama)
    with open(d / "catatan" / "larian.jsonl", encoding="utf-8") as f, \
            open(o / "catatan" / "larian.jsonl", "w", encoding="utf-8") as g:
        for baris in f:
            r = json.loads(baris)
            g.write(json.dumps({x: r[x] for x in _LARIAN_AWAM if x in r}, ensure_ascii=False, sort_keys=True) + "\n")

    st = statistik(con, o)
    st["versi_perisian"] = __version__
    st["disahkan"] = f"{h['padan']}/{h['disemak']}"
    (keluar / "statistik.json").write_text(json.dumps(st, ensure_ascii=False, indent=1, sort_keys=True))
    if templat is not None:
        teks = templat.read_text(encoding="utf-8")
        for kunci, nilai in st.items():
            if not isinstance(nilai, (list, dict)):
                teks = teks.replace("{{" + kunci + "}}", f"{nilai:,}" if isinstance(nilai, int) else str(nilai))
        teks = teks.replace("{{jadual_seksyen}}", _jadual_seksyen(st["seksyen"]))
        if "{{" in teks:
            raise ValueError("templat kad masih ada {{…}} yang tidak diisi")
        (keluar / "README.md").write_text(teks, encoding="utf-8")
    cetak(f"vintaj pakej: {st['dataset']} dataset · {st['baris_semasa']:,} baris semasa · {st['versi']} versi · "
          f"{st['revisi']} revisi · {st['saiz_mb']} MB → {keluar}")
    return st


def statistik(con, o: Path) -> dict:
    v = _lit(o / "versi.parquet")
    st = {}
    st["dataset"], st["versi"] = con.execute(f"SELECT count(DISTINCT dataset), count(*) FROM read_parquet({v})").fetchone()
    awal, akhir = con.execute(f"SELECT min(dilihat), max(dilihat) FROM read_parquet({v})").fetchone()
    st["vintaj_pertama"] = awal.strftime("%Y-%m-%d %H:%M UTC")
    st["vintaj_terakhir"] = akhir.strftime("%Y-%m-%d %H:%M UTC")
    st["baris_semasa"] = int(con.execute(
        f"SELECT sum(n) FROM (SELECT last(n_baris ORDER BY dilihat) AS n FROM read_parquet({v}) GROUP BY dataset)").fetchone()[0])
    sej = _lit(o / "sejarah" / "*.parquet")
    st["baris_sejarah"] = int(con.execute(f"SELECT count(*) FROM read_parquet({sej}, union_by_name=true)").fetchone()[0])
    rev = list((o / "revisi").glob("*.parquet")) if (o / "revisi").exists() else []
    st["revisi"] = int(con.execute(f"SELECT count(*) FROM read_parquet({_lit(o / 'revisi' / '*.parquet')})").fetchone()[0]) if rev else 0
    st["dataset_disemak_semula"] = len(rev)
    st["larian"] = sum(1 for _ in open(o / "catatan" / "larian.jsonl", encoding="utf-8"))
    st["saiz_mb"] = round(sum(p.stat().st_size for p in o.rglob("*") if p.is_file()) / 1e6, 1)
    kat = f"read_parquet({_lit(o / 'katalog.parquet')})"
    lajur = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {kat}").fetchall()}
    ungkapan = "coalesce(" + ", ".join([x for x in ("seksyen", "kategori") if x in lajur] + ["'-'"]) + ")"
    st["seksyen"] = [list(r) for r in con.execute(
        f"SELECT {ungkapan} s, count(*) FROM {kat} GROUP BY s ORDER BY count(*) DESC, s").fetchall()]
    return st


def _jadual_seksyen(seksyen: list) -> str:
    baris = ["| Section | Datasets |", "|---|---|"]
    baris += [f"| {s} | {n} |" for s, n in seksyen]
    return "\n".join(baris)
