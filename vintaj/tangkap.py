"""Tangkap vintaj: katalog + fail setiap dataset (GET bersyarat) + metadata halaman (sehari sekali).

Susun atur data (bawah data_dir/<sumber>/):
  objek/<sha[:2]>/<sha>.parquet      fail dataset, beralamat kandungan (satu salinan setiap versi berbeza)
  meta/<id>/<sha>.json.gz            definisi metadata (medan, glosari, status...) bila ia berubah
  katalog/<cap>.json.gz              senarai katalog bila ia berubah
  catatan/fail.jsonl                 SETIAP versi baharu / perubahan status fail  <- indeks vintaj
  catatan/meta.jsonl                 setiap perubahan definisi atau cap kemas kini metadata
  catatan/katalog.jsonl              dataset ditambah / dibuang dari katalog
  catatan/larian.jsonl               ringkasan setiap larian
Keadaan semasa = state_dir/<sumber>/semasa.json (bukan data terbitan).
"""

from __future__ import annotations

import fcntl
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

from . import katalog, stor
from .ambil import Pengambil
from .konfig import Konfig


def kini() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _cap_fail(masa: str) -> str:
    return masa.replace(":", "").replace("-", "")


class Kunci:
    def __init__(self, p: Path):
        self.p = p
        self.f = None

    def __enter__(self):
        self.p.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(self.p, "w")
        try:
            fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.f.close()
            self.f = None
        return self

    @property
    def dapat(self) -> bool:
        return self.f is not None

    def __exit__(self, *a):
        if self.f:
            fcntl.flock(self.f, fcntl.LOCK_UN)
            self.f.close()


def jalan(k: Konfig, sumber: str = "bnm", hanya_id: list[str] | None = None,
          paksa_meta: bool = False, tanpa_meta: bool = False, cetak=print) -> dict:
    src = k.sumber(sumber)
    d_data = k.data_dir / sumber
    d_state = k.state_dir / sumber
    with Kunci(d_state / "tangkap.lock") as kunci:
        if not kunci.dapat:
            cetak("vintaj tangkap: larian lain masih berjalan — langkau")
            return {"status": "langkau-kunci"}
        return _jalan(k, sumber, src, d_data, d_state, hanya_id, paksa_meta, tanpa_meta, cetak)


def _jalan(k, sumber, src, d_data, d_state, hanya_id, paksa_meta, tanpa_meta, cetak) -> dict:
    mula = kini()
    t0 = time.monotonic()
    p_semasa = d_state / "semasa.json"
    semasa = stor.baca_json(p_semasa, {"fail": {}, "meta": {}, "katalog": {}, "larian": {}})
    peng = Pengambil(k.http)
    tmp = d_state / "tmp"
    ringkas = {"mula": mula, "sumber": sumber, "diperiksa": 0, "baharu": 0, "sama": 0,
               "ralat": 0, "ralat_id": [], "meta_diperiksa": 0, "meta_berubah": 0,
               "katalog_berubah": False, "bait_baharu": 0}

    # 1. Katalog
    try:
        senarai = katalog.senarai_katalog(peng.teks(src["katalog_url"]))
    except Exception as e:  # noqa: BLE001 — rangkaian / format; larian gagal, keadaan tidak diubah
        senarai = []
        ringkas["ralat_katalog"] = f"{type(e).__name__}: {e}"[:300]
    sebelum_ids = set(semasa["katalog"].get("ids", []))
    if senarai and (not sebelum_ids or len(senarai) >= 0.5 * len(sebelum_ids)):
        ids_kini = [r["id"] for r in senarai]
        sha_kat = stor.sha256_json(sorted(senarai, key=lambda r: r["id"]))
        if sha_kat != semasa["katalog"].get("sha"):
            stor.tulis_json_atomik(d_data / "katalog" / f"{_cap_fail(mula)}.json.gz", senarai, gz=True)
            tambah = sorted(set(ids_kini) - sebelum_ids)
            buang = sorted(sebelum_ids - set(ids_kini))
            stor.tambah_jsonl(d_data / "catatan" / "katalog.jsonl", {
                "masa": mula, "sha256": sha_kat, "bilangan": len(ids_kini),
                "ditambah": tambah, "dibuang": buang})
            semasa["katalog"] = {"sha": sha_kat, "ids": ids_kini, "berubah": mula}
            ringkas["katalog_berubah"] = True
    elif senarai:
        ringkas["ralat_katalog"] = f"katalog mengecil luar biasa: {len(senarai)} < separuh {len(sebelum_ids)}"
    katalog_ok = "ralat_katalog" not in ringkas

    # Dataset diperiksa = katalog semasa ∪ yang pernah dilihat (supaya penghentian/404 juga direkod).
    ids = list(dict.fromkeys(semasa["katalog"].get("ids", []) + sorted(semasa["fail"].keys())))
    if hanya_id:
        ids = [i for i in ids if i in hanya_id] or list(hanya_id)

    # 2. Fail setiap dataset
    ruang_min = float(k.mentah["simpan"].get("ruang_min_gb", 10))
    kod_kekal = set(k.mentah.get("http", {}).get("kod_status_kekal", [404, 410]))
    pemutus = k.mentah.get("http", {}).get("pemutus", {})
    had_berturut = int(pemutus.get("ralat_berturut", 6))
    rehat_saat = float(pemutus.get("rehat_saat", 300))
    berturut, sudah_rehat = 0, False
    for i in ids:
        if berturut >= had_berturut:
            if sudah_rehat:
                # Masih disekat selepas rehat: henti awal; larian seterusnya menyambung (fail yang tidak berubah tidak rugi).
                ringkas["dihenti_awal"] = f"{berturut} ralat sementara berturut selepas rehat {int(rehat_saat)} s"
                break
            cetak(f"vintaj tangkap: {berturut} ralat sementara berturut — rehat {int(rehat_saat)} s")
            time.sleep(rehat_saat)
            sudah_rehat, berturut = True, 0
        ringkas["diperiksa"] += 1
        lama = semasa["fail"].get(i, {})
        url = src["fail_url"].format(id=i)
        j = peng.fail(url, lama.get("etag"), lama.get("last_modified"), folder_tmp=tmp)
        masa = kini()
        berturut = berturut + 1 if (j.status != 200 and j.status != 304 and j.status not in kod_kekal) else 0
        if j.status == 304:
            ringkas["sama"] += 1
            _pulih(d_data, i, lama, masa)
            lama.update({"diperiksa": masa, "status": 200})
            semasa["fail"][i] = lama
            continue
        if j.status != 200:
            ringkas["ralat"] += 1
            ringkas["ralat_id"].append(f"{i}:{j.status}")
            if j.status in kod_kekal:
                # 404/410 = fail hilang/dihentikan: peristiwa vintaj (sekali setiap perubahan status).
                if lama.get("status") != j.status:
                    stor.tambah_jsonl(d_data / "catatan" / "fail.jsonl", {
                        "masa": masa, "id": i, "status": j.status, "ralat": j.ralat,
                        "sha256_sebelum": lama.get("sha256")})
                lama.update({"diperiksa": masa, "status": j.status})
            else:
                # Ralat sementara (403/429/5xx/rangkaian) = larian sahaja; status vintaj tidak berubah.
                lama["ralat_akhir"] = {"masa": masa, "status": j.status}
            semasa["fail"][i] = lama
            continue
        if j.sha256 == lama.get("sha256"):
            j.fail.unlink(missing_ok=True)
            ringkas["sama"] += 1
            _pulih(d_data, i, lama, masa)
            lama.update({"diperiksa": masa, "status": 200, "etag": j.etag, "last_modified": j.last_modified})
            semasa["fail"][i] = lama
            continue
        if stor.ruang_bebas_gb(d_data) < ruang_min:
            j.fail.unlink(missing_ok=True)
            ringkas["ralat"] += 1
            ringkas["ralat_id"].append(f"{i}:ruang")
            stor.tambah_jsonl(d_data / "catatan" / "fail.jsonl", {
                "masa": masa, "id": i, "status": "langkau-ruang", "sha256": j.sha256, "bait": j.bait})
            continue
        _, baharu_objek = stor.simpan_objek(d_data, j.fail, j.sha256, src.get("format", "bin"))
        stor.tambah_jsonl(d_data / "catatan" / "fail.jsonl", {
            "masa": masa, "id": i, "status": 200, "sha256": j.sha256,
            "sha256_sebelum": lama.get("sha256"), "bait": j.bait,
            "etag": j.etag, "last_modified": j.last_modified})
        ringkas["baharu"] += 1
        ringkas["bait_baharu"] += j.bait if baharu_objek else 0
        semasa["fail"][i] = {"sha256": j.sha256, "etag": j.etag, "last_modified": j.last_modified,
                             "bait": j.bait, "berubah": masa, "diperiksa": masa, "status": 200,
                             "pertama": lama.get("pertama", masa)}

    # 3. Metadata halaman (sehari sekali lalai)
    selang = float(k.mentah.get("meta", {}).get("selang_jam", 20)) * 3600
    akhir_meta = semasa["larian"].get("meta_akhir_epoch", 0)
    if not tanpa_meta and (paksa_meta or time.time() - akhir_meta >= selang):
        gagal_meta = 0
        for i in ids:
            if "dihenti_awal" in ringkas:
                break
            ringkas["meta_diperiksa"] += 1
            try:
                m = katalog.meta_dataset(peng.teks(src["halaman_url"].format(id=i)))
            except Exception:  # noqa: BLE001
                m = None
            if m is None:
                gagal_meta += 1
                continue
            definisi, cap = katalog.pecah_meta(m)
            sha_def = stor.sha256_json(definisi)
            lama = semasa["meta"].get(i, {})
            berubah_def = sha_def != lama.get("sha_definisi")
            berubah_cap = cap != lama.get("cap")
            if berubah_def:
                stor.tulis_json_atomik(d_data / "meta" / i / f"{sha_def}.json.gz", definisi, gz=True)
            if berubah_def or berubah_cap:
                stor.tambah_jsonl(d_data / "catatan" / "meta.jsonl", {
                    "masa": kini(), "id": i, "sha_definisi": sha_def,
                    "definisi_berubah": berubah_def, "cap": cap})
                ringkas["meta_berubah"] += 1
            semasa["meta"][i] = {"sha_definisi": sha_def, "cap": cap, "diperiksa": kini()}
        ringkas["meta_gagal"] = gagal_meta
        if gagal_meta <= max(3, 0.1 * len(ids)):
            semasa["larian"]["meta_akhir_epoch"] = time.time()
        else:
            ringkas["ralat_meta"] = f"{gagal_meta} halaman gagal dihurai"

    # 4. Status larian + amaran
    ringkas["tamat"] = kini()
    ringkas["saat"] = round(time.monotonic() - t0, 1)
    gagal = (not katalog_ok) or ringkas["ralat"] > max(3, 0.1 * max(1, ringkas["diperiksa"])) \
        or "ralat_meta" in ringkas or "dihenti_awal" in ringkas
    ringkas["status"] = "gagal" if gagal else "ok"
    lar = semasa["larian"]
    lar["gagal_berturut"] = (lar.get("gagal_berturut", 0) + 1) if gagal else 0
    lar["akhir"] = ringkas["tamat"]
    lar["akhir_status"] = ringkas["status"]
    if not gagal:
        lar["akhir_ok"] = ringkas["tamat"]
    _amaran(k, sumber, lar, ringkas, cetak)
    stor.tulis_json_atomik(d_state / "semasa.json", semasa)
    rek = dict(ringkas)
    rek["ralat_id"] = rek["ralat_id"][:50]
    stor.tambah_jsonl(d_data / "catatan" / "larian.jsonl", rek)
    cetak(f"vintaj tangkap {sumber}: {ringkas['status']} · diperiksa {ringkas['diperiksa']} · baharu "
          f"{ringkas['baharu']} · sama {ringkas['sama']} · ralat {ringkas['ralat']} · meta "
          f"{ringkas['meta_berubah']}/{ringkas['meta_diperiksa']} · {ringkas['saat']} s")
    return ringkas


def _pulih(d_data: Path, i: str, lama: dict, masa: str) -> None:
    """Fail yang pernah ralat (404/410/5xx) kini 200 dengan kandungan sama = rekod pemulihan status."""
    if lama.get("status") not in (None, 200):
        stor.tambah_jsonl(d_data / "catatan" / "fail.jsonl", {
            "masa": masa, "id": i, "status": 200, "pulih_dari": lama.get("status"),
            "sha256": lama.get("sha256")})


def _amaran(k: Konfig, sumber: str, lar: dict, ringkas: dict, cetak) -> None:
    ambang = int(k.mentah.get("amaran", {}).get("gagal_berturut", 3))
    notify = os.path.expanduser(k.mentah.get("amaran", {}).get("notify", ""))
    if lar["gagal_berturut"] >= ambang and not lar.get("dimaklum"):
        sebab = ringkas.get("ralat_katalog") or ringkas.get("ralat_meta") or \
            f"{ringkas['ralat']} fail gagal ({', '.join(ringkas['ralat_id'][:5])})"
        mesej = (f"vintaj: tangkapan {sumber} gagal {lar['gagal_berturut']} kali berturut. Sebab: {sebab}. "
                 f"Kesan: vintaj data rasmi tidak direkod (tidak boleh dibina semula kemudian). "
                 f"Buat: semak ~/vintaj/state/{sumber}/semasa.json + log cron VINTAJ, baiki punca "
                 f"(format laman berubah = kemas katalog.py).")
        _hantar(notify, mesej, "warn", cetak)
        lar["dimaklum"] = True
    elif lar["gagal_berturut"] == 0 and lar.get("dimaklum"):
        _hantar(notify, f"vintaj: tangkapan {sumber} pulih — larian ok semula.", "info", cetak)
        lar["dimaklum"] = False


def _hantar(notify: str, mesej: str, tahap: str, cetak) -> None:
    cetak(f"AMARAN[{tahap}]: {mesej}")
    if notify and os.path.exists(notify) and not os.environ.get("VINTAJ_TANPA_NOTIFY"):
        try:
            subprocess.run([notify, mesej, tahap], timeout=60, check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            pass
