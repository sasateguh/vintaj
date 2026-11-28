"""Sejarah vintaj (SCD jenis 2) + jadual semakan (revisi), dibina bertambah dari indeks catatan/fail.jsonl.

Untuk setiap dataset (bawah data_dir/<sumber>/):
  sejarah/<id>.parquet   lajur asal + vintaj_dari (TIMESTAMP UTC, mula dilihat) + vintaj_hingga (NULL = masih semasa)
  sejarah/<id>.s<n>.parquet   segmen lama bila skema (nama/jenis lajur) berubah
  revisi/<id>.parquet    nilai yang BERUBAH bagi kunci yang sama antara dua vintaj (lajur, lama, baru)
  versi.parquet          satu baris setiap versi: sha256, dilihat, last_modified, bilangan baris, tambah/buang/semakan
Pertanyaan "seperti pada masa t":
  SELECT * EXCLUDE (vintaj_dari, vintaj_hingga) FROM 'sejarah/<id>.parquet'
  WHERE vintaj_dari <= TIMESTAMP 't' AND (vintaj_hingga IS NULL OR vintaj_hingga > TIMESTAMP 't')
Masa = masa tangkapan (bukti kita); last_modified pelayan disimpan berasingan dalam versi.parquet.
Perlu duckdb (pip install 'vintaj[sejarah]').
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import duckdb

from . import stor

META = ("vintaj_dari", "vintaj_hingga")
_KUNCI_BIGINT = re.compile(r"(^|_)(level|year|quarter|month|week|day|tenure|tenor|no|id|code|auction|series)$")
JENIS_NILAI = ("DOUBLE", "FLOAT", "REAL", "DECIMAL", "HUGEINT")


def q(nama: str) -> str:
    return '"' + nama.replace('"', '""') + '"'


def ts(masa: str) -> str:
    """'2026-11-28T21:50:16Z' -> literal TIMESTAMP DuckDB (UTC)."""
    if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", masa):
        raise ValueError(f"masa tidak sah: {masa!r}")
    return f"TIMESTAMP '{masa[:10]} {masa[11:19]}'"


def lit(p: Path) -> str:
    return "'" + str(p).replace("'", "''") + "'"


def senarai_versi(d_data: Path) -> dict[str, list[dict]]:
    """Versi setiap dataset mengikut masa, dari catatan/fail.jsonl (status 200 dengan sha256 baharu)."""
    hasil: dict[str, list[dict]] = {}
    p = d_data / "catatan" / "fail.jsonl"
    if not p.exists():
        return hasil
    with open(p, encoding="utf-8") as f:
        for baris in f:
            r = json.loads(baris)
            if r.get("status") != 200 or not r.get("sha256") or "pulih_dari" in r:
                continue
            hasil.setdefault(r["id"], []).append(r)
    for v in hasil.values():
        v.sort(key=lambda r: r["masa"])
    return hasil


def _lajur(con, rel_sql: str) -> list[tuple[str, str]]:
    return [(r[0], r[1]) for r in con.execute(f"DESCRIBE {rel_sql}").fetchall()]


def kesan_kunci(con, rel_sql: str, lajur: list[tuple[str, str]]) -> list[str] | None:
    """Kunci = lajur bukan-nilai minimum yang unik dalam versi ini; None jika tiada."""
    n = con.execute(f"SELECT count(*) FROM {rel_sql}").fetchone()[0]

    def unik(cols: list[str]) -> bool:
        if not cols:
            return n <= 1
        c = ", ".join(q(x) for x in cols)
        return con.execute(f"SELECT count(*) FROM (SELECT DISTINCT {c} FROM {rel_sql})").fetchone()[0] == n

    bukan_nilai = [nm for nm, jn in lajur if not jn.upper().startswith(JENIS_NILAI)]
    integer = [nm for nm, jn in lajur if jn.upper() in ("BIGINT", "INTEGER", "SMALLINT", "TINYINT", "UBIGINT")]
    asas = [nm for nm in bukan_nilai if nm not in integer or _KUNCI_BIGINT.search(nm)]
    if unik(asas):
        return asas
    calon = list(asas)
    for nm in integer:
        if nm not in calon:
            calon.append(nm)
            if unik(calon):
                return calon
    return None


def _skema_sha(lajur) -> str:
    return stor.sha256_json([[a, b] for a, b in lajur])[:16]


def bina(d_data: Path, d_state: Path, hanya_id: list[str] | None = None, cetak=print) -> dict:
    """Bina sejarah bertambah. Pulang ringkasan."""
    t0 = time.monotonic()
    p_st = d_state / "sejarah.json"
    st = stor.baca_json(p_st, {})
    versi = senarai_versi(d_data)
    con = duckdb.connect()
    con.execute("SET preserve_insertion_order = true")
    ringkas = {"dataset": 0, "versi_diguna": 0, "semakan": 0, "ralat": [], "skema_berubah": []}
    for i in sorted(versi):
        if hanya_id and i not in hanya_id:
            continue
        ringkas["dataset"] += 1
        try:
            n_v, n_sem, skema_b = _bina_satu(con, d_data, i, versi[i], st, d_state)
            ringkas["versi_diguna"] += n_v
            ringkas["semakan"] += n_sem
            if skema_b:
                ringkas["skema_berubah"].append(i)
        except Exception as e:  # noqa: BLE001 — satu dataset gagal tidak menahan yang lain
            ringkas["ralat"].append(f"{i}: {type(e).__name__}: {e}"[:300])
        stor.tulis_json_atomik(p_st, st)
    _tulis_versi(con, d_data, versi, st)
    ringkas["saat"] = round(time.monotonic() - t0, 1)
    cetak(f"vintaj sejarah: {ringkas['dataset']} dataset · {ringkas['versi_diguna']} versi baharu diguna · "
          f"{ringkas['semakan']} nilai disemak semula · ralat {len(ringkas['ralat'])} · {ringkas['saat']} s")
    for r in ringkas["ralat"][:10]:
        cetak(f"  ralat {r}")
    return ringkas


def _bina_satu(con, d_data: Path, i: str, senarai: list[dict], st: dict, d_state: Path):
    s = st.setdefault(i, {})
    akhir = s.get("masa")
    belum = [v for v in senarai if akhir is None or v["masa"] > akhir]
    d_sej = d_data / "sejarah"
    d_sej.mkdir(parents=True, exist_ok=True)
    p_h = d_sej / f"{i}.parquet"
    n_sem_jumlah = 0
    skema_berubah = False
    for v in belum:
        blob = stor.laluan_objek(d_data, v["sha256"], "parquet")
        if not blob.exists():
            raise FileNotFoundError(f"objek {v['sha256'][:12]} tiada (versi {v['masa']}) — sejarah berhenti di {akhir}")
        baru = f"read_parquet({lit(blob)})"
        lajur = _lajur(con, f"SELECT * FROM {baru}")
        if any(nm in META for nm, _ in lajur):
            raise ValueError("dataset ada lajur bernama vintaj_dari/vintaj_hingga")
        skema = _skema_sha(lajur)
        t = ts(v["masa"])
        stat = {"n_baris": con.execute(f"SELECT count(*) FROM {baru}").fetchone()[0],
                "n_tambah": 0, "n_buang": 0, "n_semakan": 0}
        if p_h.exists() and s.get("skema") != skema:
            # Skema berubah: tutup semua baris terbuka segmen lama, simpan segmen, mula segmen baharu.
            n_seg = int(s.get("segmen", 0)) + 1
            con.execute(f"CREATE OR REPLACE TEMP TABLE h AS SELECT * FROM read_parquet({lit(p_h)})")
            con.execute(f"UPDATE h SET vintaj_hingga = {t} WHERE vintaj_hingga IS NULL")
            _tulis(con, "h", d_sej / f"{i}.s{n_seg}.parquet")
            p_h.unlink()
            s["segmen"] = n_seg
            skema_berubah = True
        if not p_h.exists():
            con.execute(f"CREATE OR REPLACE TEMP TABLE h AS SELECT *, {t} AS vintaj_dari, "
                        f"CAST(NULL AS TIMESTAMP) AS vintaj_hingga FROM {baru}")
            stat["n_tambah"] = stat["n_baris"]
            s["kunci"] = kesan_kunci(con, baru, lajur)
        else:
            stat.update(_kemas_bertambah(con, p_h, baru, lajur, t, s.get("kunci"), d_data, i, v["masa"]))
        _tulis(con, "h", p_h)
        s.update({"sha256": v["sha256"], "masa": v["masa"], "skema": skema})
        s.setdefault("stat", {})[v["masa"]] = stat
        n_sem_jumlah += stat["n_semakan"]
    return len(belum), n_sem_jumlah, skema_berubah


def _kemas_bertambah(con, p_h: Path, baru: str, lajur, t: str, kunci, d_data: Path, i: str, masa: str) -> dict:
    cols = [nm for nm, _ in lajur]
    senarai = ", ".join(q(c) for c in cols)
    con.execute(f"CREATE OR REPLACE TEMP TABLE h AS SELECT * FROM read_parquet({lit(p_h)})")
    con.execute(f"CREATE OR REPLACE TEMP TABLE b AS SELECT {senarai} FROM {baru}")
    con.execute(f"CREATE OR REPLACE TEMP TABLE o AS SELECT rowid AS _rid, {senarai} FROM h WHERE vintaj_hingga IS NULL")
    con.execute(f"CREATE OR REPLACE TEMP TABLE r AS SELECT {senarai} FROM o EXCEPT ALL SELECT {senarai} FROM b")
    con.execute(f"CREATE OR REPLACE TEMP TABLE a AS SELECT {senarai} FROM b EXCEPT ALL SELECT {senarai} FROM o")
    n_buang = con.execute("SELECT count(*) FROM r").fetchone()[0]
    n_tambah = con.execute("SELECT count(*) FROM a").fetchone()[0]
    n_sem = 0
    if n_buang:
        sama = " AND ".join(f"o2.{q(c)} IS NOT DISTINCT FROM r2.{q(c)}" for c in cols)
        con.execute(f"""
            UPDATE h SET vintaj_hingga = {t} WHERE rowid IN (
              SELECT o2._rid FROM
                (SELECT *, row_number() OVER (PARTITION BY {senarai} ORDER BY _rid) AS _rn FROM o) o2
              JOIN (SELECT *, row_number() OVER (PARTITION BY {senarai}) AS _rn FROM r) r2
                ON {sama} AND o2._rn = r2._rn)""")
        if kunci:
            n_sem = _revisi(con, cols, kunci, d_data, i, masa)
    if n_tambah:
        con.execute(f"INSERT INTO h SELECT {senarai}, {t}, CAST(NULL AS TIMESTAMP) FROM a")
    return {"n_tambah": n_tambah, "n_buang": n_buang, "n_semakan": n_sem}


def _revisi(con, cols: list[str], kunci: list[str], d_data: Path, i: str, masa: str) -> int:
    """Kunci sama dalam baris dibuang (r) dan ditambah (a) = semakan nilai. Satu baris setiap lajur berubah."""
    nilai = [c for c in cols if c not in kunci]
    if not nilai:
        return 0
    sambung = " AND ".join(f"r.{q(c)} IS NOT DISTINCT FROM a.{q(c)}" for c in kunci)
    kunci_json = "to_json(struct_pack(" + ", ".join(f"{q(c)} := r.{q(c)}" for c in kunci) + "))::VARCHAR"
    bahagian = [
        f"SELECT {kunci_json} AS kunci, '{c.replace(chr(39), chr(39) * 2)}' AS lajur, "
        f"CAST(r.{q(c)} AS VARCHAR) AS lama, CAST(a.{q(c)} AS VARCHAR) AS baru, "
        f"TRY_CAST(r.{q(c)} AS DOUBLE) AS lama_num, TRY_CAST(a.{q(c)} AS DOUBLE) AS baru_num "
        f"FROM r JOIN a ON {sambung} WHERE r.{q(c)} IS DISTINCT FROM a.{q(c)}"
        for c in nilai]
    con.execute(f"CREATE OR REPLACE TEMP TABLE rv AS SELECT '{i}' AS dataset, {ts(masa)} AS vintaj, * FROM ("
                + " UNION ALL ".join(bahagian) + ")")
    n = con.execute("SELECT count(*) FROM rv").fetchone()[0]
    if n:
        d = d_data / "revisi"
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{i}.parquet"
        if p.exists():
            con.execute(f"CREATE OR REPLACE TEMP TABLE rv AS SELECT * FROM read_parquet({lit(p)}) UNION ALL SELECT * FROM rv")
        _tulis(con, "rv", p)
    return n


def _tulis(con, jadual: str, p: Path) -> None:
    tmp = p.with_name(f".{p.name}.tmp")
    con.execute(f"COPY {jadual} TO {lit(tmp)} (FORMAT parquet, COMPRESSION zstd)")
    os.replace(tmp, p)
    os.chmod(p, 0o644)


def _tulis_versi(con, d_data: Path, versi: dict, st: dict) -> None:
    baris = []
    for i, senarai in versi.items():
        stat = st.get(i, {}).get("stat", {})
        for v in senarai:
            s = stat.get(v["masa"], {})
            baris.append({"dataset": i, "sha256": v["sha256"], "dilihat": v["masa"].replace("T", " ").rstrip("Z"),
                          "last_modified": v.get("last_modified"), "bait": v.get("bait"),
                          "n_baris": s.get("n_baris"), "n_tambah": s.get("n_tambah"),
                          "n_buang": s.get("n_buang"), "n_semakan": s.get("n_semakan")})
    if not baris:
        return
    tmpj = d_data / ".versi.json"
    tmpj.write_text(json.dumps(baris))
    con.execute(f"CREATE OR REPLACE TEMP TABLE vv AS SELECT dataset, sha256, CAST(dilihat AS TIMESTAMP) AS dilihat, "
                f"last_modified, CAST(bait AS BIGINT) AS bait, CAST(n_baris AS BIGINT) AS n_baris, "
                f"CAST(n_tambah AS BIGINT) AS n_tambah, CAST(n_buang AS BIGINT) AS n_buang, "
                f"CAST(n_semakan AS BIGINT) AS n_semakan FROM read_json_auto({lit(tmpj)}) ORDER BY dataset, dilihat")
    _tulis(con, "vv", d_data / "versi.parquet")
    tmpj.unlink(missing_ok=True)


def sahkan(d_data: Path, hanya_id: list[str] | None = None, cetak=print) -> dict:
    """Bina semula setiap versi yang objeknya masih ada dari sejarah, banding multiset dengan objek asal."""
    con = duckdb.connect()
    versi = senarai_versi(d_data)
    hasil = {"disemak": 0, "padan": 0, "tak_padan": [], "tiada_objek": 0}
    for i, senarai in sorted(versi.items()):
        if hanya_id and i not in hanya_id:
            continue
        p_h = d_data / "sejarah" / f"{i}.parquet"
        if not p_h.exists():
            continue
        lajur_h = [nm for nm, _ in _lajur(con, f"SELECT * FROM read_parquet({lit(p_h)})") if nm not in META]
        for v in senarai:
            blob = stor.laluan_objek(d_data, v["sha256"], "parquet")
            if not blob.exists():
                hasil["tiada_objek"] += 1
                continue
            lajur_b = [nm for nm, _ in _lajur(con, f"SELECT * FROM read_parquet({lit(blob)})")]
            if lajur_b != lajur_h:
                continue  # versi dari segmen skema lama
            senarai_c = ", ".join(q(c) for c in lajur_b)
            t = ts(v["masa"])
            asof = (f"SELECT {senarai_c} FROM read_parquet({lit(p_h)}) WHERE vintaj_dari <= {t} "
                    f"AND (vintaj_hingga IS NULL OR vintaj_hingga > {t})")
            asal = f"SELECT {senarai_c} FROM read_parquet({lit(blob)})"
            beza = con.execute(f"SELECT (SELECT count(*) FROM ({asof} EXCEPT ALL {asal})) + "
                               f"(SELECT count(*) FROM ({asal} EXCEPT ALL {asof}))").fetchone()[0]
            hasil["disemak"] += 1
            if beza == 0:
                hasil["padan"] += 1
            else:
                hasil["tak_padan"].append(f"{i}@{v['masa']}: {beza} baris beza")
    cetak(f"vintaj sahkan: {hasil['padan']}/{hasil['disemak']} versi dibina semula tepat · "
          f"tak padan {len(hasil['tak_padan'])} · objek dipangkas {hasil['tiada_objek']}")
    for x in hasil["tak_padan"][:10]:
        cetak(f"  TAK PADAN {x}")
    return hasil
