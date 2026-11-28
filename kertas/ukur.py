"""Ukuran untuk kertas deskriptor Vintaj MY — SEMUA angka kertas datang dari sini (pakej terbitan + log tangkapan).
Guna: .venv/bin/python kertas/ukur.py <folder pakej, cth ~/vintaj-my>  -> JSON ke stdout"""
import json, sys, datetime as dt
from email.utils import parsedate_to_datetime
from pathlib import Path
import duckdb

def main(p):
    p = Path(p).expanduser(); b = p / "bnm"
    con = duckdb.connect()
    st = json.loads((p / "statistik.json").read_text())
    kat = f"read_parquet('{b / 'katalog.parquet'}')"
    st["seksyen_kategori"] = [list(r) for r in con.execute(f"SELECT kategori, seksyen, count(*) FROM {kat} GROUP BY 1, 2 ORDER BY 3 DESC, 2").fetchall()]
    st["kekerapan"] = [list(r) for r in con.execute(f"SELECT kekerapan, count(*) FROM {kat} GROUP BY 1 ORDER BY 2 DESC, 1").fetchall()]
    st["obs_paling_awal"], st["obs_paling_akhir"] = [str(x) for x in con.execute(
        f"SELECT min(obs_awal), max(obs_akhir) FROM {kat} WHERE obs_awal <> ''").fetchone()]
    st["dataset_sebelum_1990"] = con.execute(f"SELECT count(*) FROM {kat} WHERE obs_awal <> '' AND obs_awal < '1990-01-01'").fetchone()[0]
    v = f"read_parquet('{b / 'versi.parquet'}')"
    pertama = con.execute(f"SELECT dataset, dilihat, last_modified, n_baris FROM {v} QUALIFY row_number() OVER (PARTITION BY dataset ORDER BY dilihat)=1").fetchall()
    umur = []
    for d, dilihat, lm, n in pertama:
        if lm:
            t = parsedate_to_datetime(lm).astimezone(dt.timezone.utc).replace(tzinfo=None)
            umur.append((dilihat - t).total_seconds() / 86400)
    st["umur_n"] = len(umur)
    for nama, had in (("umur_1h", 1), ("umur_7h", 7), ("umur_30h", 30), ("umur_90h", 90)):
        st[nama] = sum(1 for u in umur if u <= had)
    st["umur_lebih_90h"] = sum(1 for u in umur if u > 90)
    st["umur_median_h"] = round(sorted(umur)[len(umur) // 2], 1)
    st["terbesar"] = [[d, n] for d, _, _, n in sorted(pertama, key=lambda x: -x[3])[:5]]
    lar = [json.loads(x) for x in (b / "catatan" / "larian.jsonl").read_text().splitlines()]
    st["larian_ralat_maks"] = max(r.get("ralat", 0) for r in lar)
    st["larian_diperiksa_maks"] = max(r.get("diperiksa", 0) for r in lar)
    st["meta_dataset"] = len(list((b / "meta").glob("*.json")))
    medan = 0; glosari = 0
    for f in (b / "meta").glob("*.json"):
        m = json.loads(f.read_text()); medan += len(m.get("fields") or []); glosari += len(m.get("definitions") or [])
    st["medan_jumlah"], st["glosari_jumlah"] = medan, glosari
    print(json.dumps(st, ensure_ascii=False, indent=1, default=str))

main(sys.argv[1])
