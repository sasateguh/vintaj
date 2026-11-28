"""Muat config: lalai pakej (vintaj/lalai.json) + tindihan (gabungan dalam).

Tindihan dicari mengikut susunan: hujah `laluan` → env VINTAJ_KONFIG → <repo>/config/vintaj.json (klon kerja).
Laluan relatif dalam `simpan` = relatif kepada folder yang memegang folder config/ tindihan (tanpa tindihan: folder semasa).
"""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass
from pathlib import Path

PAKEJ = Path(__file__).resolve().parent
AKAR = PAKEJ.parent
LALAI = PAKEJ / "lalai.json"


def gabung(asas: dict, atas: dict) -> dict:
    hasil = copy.deepcopy(asas)
    for k, v in atas.items():
        if isinstance(v, dict) and isinstance(hasil.get(k), dict):
            hasil[k] = gabung(hasil[k], v)
        else:
            hasil[k] = copy.deepcopy(v)
    return hasil


@dataclass(frozen=True)
class Konfig:
    mentah: dict
    akar: Path

    @property
    def data_dir(self) -> Path:
        return self._laluan(self.mentah["simpan"]["data_dir"])

    @property
    def state_dir(self) -> Path:
        return self._laluan(self.mentah["simpan"]["state_dir"])

    @property
    def cache_dir(self) -> Path:
        return self._laluan(self.mentah["mcp"]["cache_dir"])

    def _laluan(self, p: str) -> Path:
        q = Path(os.path.expanduser(p))
        return q if q.is_absolute() else self.akar / q

    def sumber(self, nama: str) -> dict:
        return self.mentah["sumber"][nama]

    def sumber_aktif(self) -> list[str]:
        return [k for k, v in self.mentah["sumber"].items() if v.get("aktif")]

    @property
    def http(self) -> dict:
        return self.mentah["http"]


def muat(laluan: str | os.PathLike | None = None) -> Konfig:
    with open(LALAI, encoding="utf-8") as f:
        mentah = json.load(f)
    calon = laluan or os.environ.get("VINTAJ_KONFIG")
    p = Path(calon) if calon else AKAR / "config" / "vintaj.json"
    if p.exists():
        with open(p, encoding="utf-8") as f:
            mentah = gabung(mentah, json.load(f))
        akar = p.resolve().parent.parent
    elif calon:
        raise FileNotFoundError(f"config tiada: {p}")
    else:
        akar = Path.cwd()
    return Konfig(mentah=mentah, akar=akar)
