"""Bina kertas deskriptor Vintaj MY (EN + BM) dari pakej keluaran: angka dari kertas/ukur.py, PDF = pandoc HTML + Chromium.

Guna: python3 kertas/bina.py <folder pakej> <versi kertas> <tarikh "29 November 2026">   (python3 sistem)
Keluaran: <pakej>/kertas/vintaj-my-deskriptor-{en,ms}.pdf + .md terisi; <pakej>/.zenodo-fail (PDF berasingan di Zenodo, D-ZN10 legasi).
Perlu: pandoc + Playwright Chromium (python3 sistem) + pymupdf untuk metadata PDF.
"""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

DI_SINI = Path(__file__).resolve().parent
CSS = """body{font-family:'Liberation Serif','Times New Roman',serif;font-size:10.5pt;line-height:1.45;max-width:none;margin:0}
h1{font-size:16pt;line-height:1.25;margin:0 0 .3em}header p{margin:.15em 0;font-size:10pt}
h2{font-size:12.5pt;margin:1.2em 0 .4em}table{border-collapse:collapse;font-size:8.8pt;margin:.6em 0}
td,th{border:1px solid #999;padding:2px 5px;vertical-align:top}code{font-size:8.8pt}pre{font-size:8.5pt;background:#f4f4f4;padding:6px}
a{color:#1a4d8f;text-decoration:none;word-break:break-all}p,li{text-align:justify;hyphens:auto}"""

FREK = {"en": {"monthly": "monthly", "yearly": "yearly", "daily": "daily", "half_yearly": "half-yearly",
               "quarterly": "quarterly", "irregular": "irregular", "biweekly": "every two weeks"},
        "ms": {"monthly": "bulanan", "yearly": "tahunan", "daily": "harian", "half_yearly": "separuh tahunan",
               "quarterly": "suku tahunan", "irregular": "tidak tetap", "biweekly": "dua mingguan"}}
LABEL = {"en": {"kat": "Category", "sek": "Section", "n": "Datasets", "lain": "Other sections", "frek": "Frequency",
                "baris": "rows", "dan": "and"},
         "ms": {"kat": "Kategori", "sek": "Seksyen (nama portal)", "n": "Dataset", "lain": "Seksyen lain", "frek": "Kekerapan",
                "baris": "baris", "dan": "dan"}}


def manusia(slug: str) -> str:
    return slug.replace("-", " ").replace("bnm", "BNM").capitalize()


def jadual_seksyen(st: dict, bh: str, atas: int = 12) -> tuple[str, int]:
    r = st["seksyen_kategori"]
    L = LABEL[bh]
    baris = [f"| {L['kat']} | {L['sek']} | {L['n']} |", "|---|---|---|"]
    for k, s, n in r[:atas]:
        baris.append(f"| {manusia(k)} | {manusia(s[len(k) + 1:] if s.startswith(k + '-') else s)} | {n} |")
    if len(r) > atas:
        baris.append(f"| | {L['lain']} ({len(r) - atas}) | {sum(n for *_, n in r[atas:])} |")
    return "\n".join(baris), len(r)


def isi(templat: str, st: dict, pakej: Path, bh: str, versi: str, tarikh: str) -> str:
    L = LABEL[bh]
    js, n_sek = jadual_seksyen(st, bh)
    frek = [f"| {L['frek']} | {L['n']} |", "|---|---|"] + [f"| {FREK[bh].get(k, k)} | {n} |" for k, n in st["kekerapan"]]
    terbesar = [f"`{d}` ({n:,} {L['baris']})" for d, n in st["terbesar"][:3]]
    nilai = dict(st)
    nilai.update(tarikh=tarikh, versi_kertas=versi, n_seksyen=n_sek, jadual_seksyen=js, jadual_kekerapan="\n".join(frek),
                 obs_awal_tahun=st["obs_paling_awal"][:4],
                 terbesar=", ".join(terbesar[:-1]) + f" {L['dan']} " + terbesar[-1])
    keluar = templat
    for k, v in nilai.items():
        if isinstance(v, (list, dict)):
            continue
        keluar = keluar.replace("{{" + k + "}}", f"{v:,}" if isinstance(v, int) else str(v))
    if "{{" in keluar:
        sisa = sorted({x.split("}}")[0] for x in keluar.split("{{")[1:]})
        raise ValueError(f"pemegang tempat tidak diisi: {sisa}")
    return keluar


def pdf(md: Path, out: Path, tajuk: str, subjek: str) -> None:
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as t, sync_playwright() as p:
        css = Path(t) / "g.css"
        css.write_text(CSS)
        html = Path(t) / "k.html"
        subprocess.run(["pandoc", str(md), "-s", "-c", str(css), "--embed-resources", "-o", str(html)], check=True)
        b = p.chromium.launch()
        pg = b.new_page()
        pg.goto(html.as_uri())
        pg.pdf(path=str(out), format="A4", margin={"top": "20mm", "bottom": "20mm", "left": "20mm", "right": "20mm"},
               display_header_footer=True, header_template="<span></span>",
               footer_template='<div style="font-size:8pt;width:100%;text-align:center"><span class="pageNumber"></span></div>')
        b.close()
    import pymupdf
    d = pymupdf.open(out)
    d.set_metadata({"title": tajuk, "author": "Aiman Malib", "subject": subjek,
                    "keywords": "real-time data, data vintages, revisions, official statistics, Malaysia, Bank Negara Malaysia open data",
                    "creator": "vintaj kertas/bina.py", "producer": "pandoc + Chromium"})
    d.saveIncr()
    d.close()


def main(pakej: str, versi: str, tarikh: str) -> int:
    pk = Path(pakej).expanduser()
    py_venv = DI_SINI.parent / ".venv" / "bin" / "python"   # duckdb; skrip ini sendiri = python3 sistem (playwright + pymupdf)
    st = json.loads(subprocess.run([str(py_venv), str(DI_SINI / "ukur.py"), str(pk)], check=True,
                                   capture_output=True, text=True).stdout)
    (pk / "kertas").mkdir(exist_ok=True)
    tajuk = {"en": "Vintaj MY: an open archive of dated vintages of Malaysian monetary and financial statistics",
             "ms": "Vintaj MY: arkib terbuka vintaj bertarikh statistik monetari dan kewangan Malaysia"}
    fail = []
    for bh in ("en", "ms"):
        teks = isi((DI_SINI / f"deskriptor-{bh}.md").read_text(encoding="utf-8"), st, pk, bh, versi, tarikh)
        md = pk / "kertas" / f"vintaj-my-deskriptor-{bh}.md"
        md.write_text(teks, encoding="utf-8")
        out = md.with_suffix(".pdf")
        pdf(md, out, tajuk[bh], f"Data descriptor, version {versi}")
        fail.append(f"kertas/{out.name}")
        print(out, out.stat().st_size)
    (pk / ".zenodo-fail").write_text(
        "# PDF deskriptor dimuat sebagai fail berasingan di Zenodo (legasi D-ZN10) supaya Google Scholar mengindeksnya\n"
        + "\n".join(fail) + "\n")
    (pk / "kertas" / "ukuran.json").write_text(json.dumps(st, ensure_ascii=False, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
