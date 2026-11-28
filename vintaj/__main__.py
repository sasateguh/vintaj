"""CLI: python -m vintaj <arahan>.

  tangkap [--sumber bnm] [--id X ...] [--meta | --tanpa-meta]   satu larian tangkapan (cron)
  status  [--sumber bnm]                                         keadaan arkib (baca sahaja)
  sejarah [--sumber bnm] [--id X ...]                            bina sejarah SCD2 + revisi bertambah (perlu duckdb)
  sahkan  [--sumber bnm] [--id X ...]                            bina semula setiap versi dari sejarah, banding objek asal
  mcp     [--arkib] [--sumber bnm]                               pelayan MCP stdio (perlu pip install 'vintaj[mcp]')
  pakej   --keluar DIR [--templat F] [--statik D]                pakej set data terbitan (sahkan dahulu; kad dijana dari data)
"""

from __future__ import annotations

import argparse
import json
import sys

from . import konfig, stor


def _status(k, sumber: str) -> int:
    d_data = k.data_dir / sumber
    semasa = stor.baca_json(k.state_dir / sumber / "semasa.json", None)
    if not semasa:
        print(f"vintaj {sumber}: belum ada larian")
        return 1
    fail = semasa.get("fail", {})
    objek = list((d_data / "objek").rglob("*.*")) if (d_data / "objek").exists() else []
    bait = sum(p.stat().st_size for p in objek)
    versi = 0
    p_fail = d_data / "catatan" / "fail.jsonl"
    if p_fail.exists():
        with open(p_fail, encoding="utf-8") as f:
            versi = sum(1 for baris in f if '"sha256": "' in baris and '"status": 200' in baris)
    lar = semasa.get("larian", {})
    print(json.dumps({
        "sumber": sumber,
        "dataset_dijejak": len(fail),
        "dataset_katalog": len(semasa.get("katalog", {}).get("ids", [])),
        "versi_direkod": versi,
        "objek": len(objek),
        "objek_mb": round(bait / 1e6, 1),
        "larian_akhir": lar.get("akhir"),
        "larian_akhir_status": lar.get("akhir_status"),
        "larian_akhir_ok": lar.get("akhir_ok"),
        "gagal_berturut": lar.get("gagal_berturut", 0),
        "status_bukan_200": {i: v.get("status") for i, v in fail.items() if v.get("status") != 200},
    }, ensure_ascii=False, indent=1))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vintaj")
    sub = ap.add_subparsers(dest="arahan", required=True)
    t = sub.add_parser("tangkap", help="satu larian tangkapan vintaj")
    t.add_argument("--sumber", default="bnm")
    t.add_argument("--id", action="append", help="hadkan kepada dataset ini (boleh berulang)")
    g = t.add_mutually_exclusive_group()
    g.add_argument("--meta", action="store_true", help="paksa semak metadata halaman")
    g.add_argument("--tanpa-meta", action="store_true", help="langkau metadata halaman")
    s = sub.add_parser("status", help="keadaan arkib")
    s.add_argument("--sumber", default="bnm")
    for nama, bantuan in (("sejarah", "bina sejarah SCD2 + revisi (bertambah)"),
                          ("sahkan", "sahkan sejarah membina semula setiap versi tepat")):
        x = sub.add_parser(nama, help=bantuan)
        x.add_argument("--sumber", default="bnm")
        x.add_argument("--id", action="append")
    m = sub.add_parser("mcp", help="pelayan MCP (stdio)")
    m.add_argument("--sumber", default="bnm")
    m.add_argument("--arkib", action="store_true", help="baca arkib tempatan, bukan portal + set data terbitan")
    pk = sub.add_parser("pakej", help="bina pakej set data terbitan")
    pk.add_argument("--sumber", default="bnm")
    pk.add_argument("--keluar", required=True)
    pk.add_argument("--templat", help="templat kad README dengan {{kunci}}")
    pk.add_argument("--statik", help="folder fail statik disalin ke akar pakej (LICENSE, CITATION.cff, .zenodo.json)")
    a = ap.parse_args(argv)
    k = konfig.muat()
    if a.arahan == "tangkap":
        from . import tangkap
        r = tangkap.jalan(k, a.sumber, hanya_id=a.id, paksa_meta=a.meta, tanpa_meta=a.tanpa_meta)
        return 0 if r.get("status") in ("ok", "langkau-kunci") else 2
    if a.arahan == "status":
        return _status(k, a.sumber)
    if a.arahan == "mcp":
        try:
            from . import mcp_server
        except ImportError as e:
            print(f"vintaj: perlu pakej mcp + duckdb — pip install 'vintaj[mcp]' ({e})", file=sys.stderr)
            return 3
        mcp_server.jalan(k, arkib=a.arkib, sumber=a.sumber)
        return 0
    if a.arahan == "pakej":
        import shutil
        from pathlib import Path
        from . import pakej
        keluar = Path(a.keluar).expanduser()
        keluar.mkdir(parents=True, exist_ok=True)
        pakej.bina(k, keluar, a.sumber, templat=Path(a.templat) if a.templat else None)
        if a.statik:
            for p in Path(a.statik).iterdir():
                if p.is_file():
                    shutil.copy2(p, keluar / p.name)
        return 0
    if a.arahan in ("sejarah", "sahkan"):
        try:
            from . import sejarah
        except ImportError:
            print("vintaj: perlu duckdb — pip install 'vintaj[sejarah]'", file=sys.stderr)
            return 3
        d_data, d_state = k.data_dir / a.sumber, k.state_dir / a.sumber
        if a.arahan == "sejarah":
            r = sejarah.bina(d_data, d_state, hanya_id=a.id)
            return 0 if not r["ralat"] else 2
        r = sejarah.sahkan(d_data, hanya_id=a.id)
        return 0 if not r["tak_padan"] else 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
