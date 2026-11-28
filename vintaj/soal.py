"""Enjin soalan untuk MCP (dan CLI): cari dataset, terangkan, SQL baca-sahaja, 'seperti pada masa t', versi, revisi.

Keselamatan SQL: setiap soalan = sambungan DuckDB baharu; jadual yang dirujuk dimuat ke memori, kemudian
`enable_external_access=false` + `lock_configuration=true` (fail, rangkaian, COPY, ATTACH, INSTALL disekat dan tidak boleh
dibuka semula), had memori/benang, dan sampukan selepas `had_saat`.
"""

from __future__ import annotations

import datetime as dt
import decimal
import re
import threading

import duckdb

from .gudang import istilah

_KATA_MULA = {"select", "with", "from", "values", "summarize", "describe", "pivot", "unpivot", "table"}
_KOMEN = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
_TOKEN = re.compile(r"[A-Za-z0-9_]+")


class RalatSoal(ValueError):
    pass


def bersih_sql(sql: str) -> str:
    s = _KOMEN.sub(" ", sql or "").strip()
    while s.endswith(";"):
        s = s[:-1].rstrip()
    if not s:
        raise RalatSoal("SQL kosong / empty SQL")
    if ";" in _buang_rentetan(s):
        raise RalatSoal("satu kenyataan sahaja / one statement only")
    kata = s.split(None, 1)[0].lower().lstrip("(")
    if kata not in _KATA_MULA:
        raise RalatSoal(f"hanya pertanyaan baca (SELECT/WITH/FROM/…); dapat '{kata}' / read-only queries only")
    return s


def _buang_rentetan(s: str) -> str:
    return re.sub(r"'(?:[^']|'')*'", "''", s)


def masa_utc(teks: str) -> str:
    """'2026-12-01' (hujung hari UTC) | '2026-12-01T08:00:00Z' | '...+08:00' -> 'YYYY-MM-DD HH:MM:SS' UTC."""
    t = (teks or "").strip()
    if re.fullmatch(r"\d{4}-\d\d-\d\d", t):
        return f"{t} 23:59:59"
    t = t.replace("Z", "+00:00").replace(" ", "T")
    try:
        d = dt.datetime.fromisoformat(t)
    except ValueError as e:
        raise RalatSoal(f"as_of tidak sah: {teks!r} (guna YYYY-MM-DD atau ISO 8601)") from e
    if d.tzinfo is not None:
        d = d.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return d.strftime("%Y-%m-%d %H:%M:%S")


def _nilai(v):
    if isinstance(v, (dt.date, dt.datetime, dt.time)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, bytes):
        return v.hex()
    return v


def _lit(p) -> str:
    return "'" + str(p).replace("'", "''") + "'"


class Enjin:
    def __init__(self, gudang, k):
        self.g = gudang
        self.m = k.mentah["mcp"]
        src = gudang.src
        self.nota = (f"{src.get('atribusi', '')}. {src.get('kenyataan_terma', '')} ({src.get('terma_url', '')}). "
                     "Not affiliated with or endorsed by the source.").strip()

    # --- katalog -------------------------------------------------------------
    def _ids(self) -> dict[str, dict]:
        return {r["id"]: r for r in self.g.katalog()}

    def cari(self, kata: str, had: int = 10) -> dict:
        q = (kata or "").lower().strip()
        token = [t for t in re.findall(r"[a-z0-9_\-]+", q) if len(t) >= 2]
        tambahan = []
        for frasa, en in istilah().items():
            if re.search(r"(?<![a-z])" + re.escape(frasa) + r"(?![a-z])", q):
                tambahan.extend(en)
        kunci = list(dict.fromkeys(token + [t.lower() for t in tambahan]))
        hasil = []
        for r in self.g.katalog():
            tajuk, huraian = r.get("tajuk", "").lower(), r.get("huraian", "").lower()
            lain = f"{r.get('kategori', '')} {r.get('seksyen', '')}".lower()
            skor = 0
            for t in kunci:
                skor += 3 * (t in tajuk) + 2 * (t in r["id"]) + (t in huraian) + (t in lain)
            if skor:
                hasil.append((skor, r))
        hasil.sort(key=lambda x: (-x[0], x[1]["id"]))
        return {"query": kata, "keywords": kunci,
                "results": [{"dataset_id": r["id"], "title": r.get("tajuk"), "frequency": r.get("kekerapan"),
                             "first_obs": r.get("obs_awal"), "last_obs": r.get("obs_akhir"),
                             "category": r.get("seksyen") or r.get("kategori"), "score": s}
                            for s, r in hasil[: max(1, min(int(had), 50))]],
                "source_note": self.nota}

    def terangkan(self, i: str) -> dict:
        ids = self._ids()
        if i not in ids:
            raise RalatSoal(f"dataset tidak dikenali: {i!r} — guna search_datasets / unknown dataset")
        m = self.g.meta(i) or {}
        p = self.g.fail(i)
        keluar = {
            "dataset_id": i, "title": m.get("title") or ids[i].get("tajuk"),
            "description": m.get("description") or ids[i].get("huraian"),
            "frequency": m.get("frequency") or ids[i].get("kekerapan"),
            "status": m.get("status"), "first_obs": m.get("first_obs"), "last_obs": m.get("last_obs"),
            "last_updated": m.get("last_updated"),
            "fields": [{k: f.get(k) for k in ("name", "type", "title", "description") if f.get(k) is not None}
                       for f in (m.get("fields") or [])],
            "glossary": [{"term": d.get("term"), "definition": d.get("definition")}
                         for d in (m.get("definitions") or [])[:15]],
            "methodology": _pendek(m.get("methodology")),
            "cite": m.get("cite"),
            "has_vintage_history": self.g.sejarah(i) is not None,
            "source_note": self.nota,
        }
        if p is not None:
            con = duckdb.connect()
            keluar["rows"] = con.execute(f"SELECT count(*) FROM read_parquet({_lit(p)})").fetchone()[0]
            lajur = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM read_parquet({_lit(p)})").fetchall()]
            susun = ' ORDER BY "date"' if "date" in lajur else ""
            for nama, arah in (("sample_first", ""), ("sample_last", " DESC")):
                cur = con.execute(f"SELECT * FROM read_parquet({_lit(p)}){susun}{arah if susun else ''} LIMIT 3")
                keluar[nama] = [dict(zip(lajur, map(_nilai, b))) for b in cur.fetchall()]
        return keluar

    # --- SQL -----------------------------------------------------------------
    def soal(self, sql: str, as_of: str | None = None, had_baris: int = 200) -> dict:
        s = bersih_sql(sql)
        ids = self._ids()
        dirujuk = [t for t in dict.fromkeys(x.lower() for x in _TOKEN.findall(_buang_rentetan(s))) if t in ids]
        if not dirujuk:
            raise RalatSoal("tiada dataset dikenali dalam SQL; nama jadual = dataset_id (cth opr_decisions) / "
                            "no known dataset referenced; table names are dataset ids")
        if len(dirujuk) > int(self.m["had_jadual"]):
            raise RalatSoal(f"terlalu banyak jadual ({len(dirujuk)} > {self.m['had_jadual']})")
        had = max(1, min(int(had_baris), int(self.m["had_baris"])))
        t = masa_utc(as_of) if as_of else None
        con = duckdb.connect()
        con.execute(f"SET memory_limit = '{self.m['had_memori']}'")
        con.execute("SET threads = 2")
        amaran = []
        for i in dirujuk:
            if t:
                p = self.g.sejarah(i)
                if p is None:
                    raise RalatSoal(f"sejarah vintaj tiada untuk {i} / no vintage history available")
                awal = con.execute(f"SELECT min(vintaj_dari) FROM read_parquet({_lit(p)})").fetchone()[0]
                if awal is not None and t < awal.strftime("%Y-%m-%d %H:%M:%S"):
                    amaran.append(f"{i}: as_of sebelum vintaj pertama ({awal.isoformat()} UTC) — jadual kosong")
                con.execute(f'CREATE TABLE "{i}" AS SELECT * EXCLUDE (vintaj_dari, vintaj_hingga) '
                            f"FROM read_parquet({_lit(p)}) WHERE vintaj_dari <= TIMESTAMP '{t}' "
                            f"AND (vintaj_hingga IS NULL OR vintaj_hingga > TIMESTAMP '{t}')")
            else:
                p = self.g.fail(i)
                if p is None:
                    raise RalatSoal(f"fail dataset {i} tidak dapat dimuat / file unavailable")
                con.execute(f'CREATE TABLE "{i}" AS SELECT * FROM read_parquet({_lit(p)})')
        con.execute("SET enable_external_access = false")
        con.execute("SET lock_configuration = true")
        pemasa = threading.Timer(float(self.m["had_saat"]), con.interrupt)
        pemasa.start()
        try:
            cur = con.execute(s)
            lajur = [d[0] for d in cur.description] if cur.description else []
            baris = cur.fetchmany(had + 1)
        except duckdb.InterruptException as e:
            raise RalatSoal(f"melebihi {self.m['had_saat']} s / query timed out") from e
        except duckdb.Error as e:
            raise RalatSoal(f"{type(e).__name__}: {str(e)[:500]}") from e
        finally:
            pemasa.cancel()
            con.close()
        return {"columns": lajur, "rows": [[_nilai(v) for v in b] for b in baris[:had]],
                "row_count": min(len(baris), had), "truncated": len(baris) > had,
                "tables": dirujuk, "as_of_utc": t, "warnings": amaran, "source_note": self.nota}

    # --- vintaj --------------------------------------------------------------
    def versi(self, i: str, had: int = 50) -> dict:
        p = self.g.versi()
        if p is None:
            raise RalatSoal("indeks versi tiada / version index unavailable")
        con = duckdb.connect()
        cur = con.execute(f"SELECT dilihat, last_modified, n_baris, n_tambah, n_buang, n_semakan, sha256 "
                          f"FROM read_parquet({_lit(p)}) WHERE dataset = ? ORDER BY dilihat DESC LIMIT ?",
                          [i, max(1, min(int(had), 500))])
        lajur = ["captured_utc", "server_last_modified", "rows", "rows_added", "rows_removed", "values_revised", "sha256"]
        return {"dataset_id": i, "versions": [dict(zip(lajur, map(_nilai, b))) for b in cur.fetchall()],
                "source_note": self.nota}

    def revisi(self, i: str, sejak: str | None = None, had: int = 100) -> dict:
        p = self.g.revisi(i)
        if p is None:
            return {"dataset_id": i, "revisions": [], "note": "tiada revisi direkod / no revisions recorded yet",
                    "source_note": self.nota}
        con = duckdb.connect()
        syarat, hujah = "", []
        if sejak:
            syarat, hujah = " WHERE vintaj >= CAST(? AS TIMESTAMP)", [masa_utc(sejak)]
        cur = con.execute(f"SELECT vintaj, kunci, lajur, lama, baru FROM read_parquet({_lit(p)}){syarat} "
                          f"ORDER BY vintaj DESC LIMIT ?", hujah + [max(1, min(int(had), 1000))])
        lajur = ["vintage_utc", "key", "column", "old", "new"]
        return {"dataset_id": i, "revisions": [dict(zip(lajur, map(_nilai, b))) for b in cur.fetchall()],
                "source_note": self.nota}


def _pendek(teks, n: int = 1500):
    if not teks:
        return teks
    if isinstance(teks, (list, dict)):
        teks = str(teks)
    return teks if len(teks) <= n else teks[:n] + " …"
