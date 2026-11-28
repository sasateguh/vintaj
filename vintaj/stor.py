"""Stor: objek beralamat kandungan (sha256) + tulis JSON atomik + log JSONL tambah-sahaja."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path


def laluan_objek(data_dir: Path, sha: str, akhiran: str) -> Path:
    return data_dir / "objek" / sha[:2] / f"{sha}.{akhiran}"


def simpan_objek(data_dir: Path, sumber_fail: Path, sha: str, akhiran: str) -> tuple[Path, bool]:
    """Pindah fail sementara ke stor jika belum ada. Pulang (laluan, baharu?)."""
    sasaran = laluan_objek(data_dir, sha, akhiran)
    if sasaran.exists():
        sumber_fail.unlink(missing_ok=True)
        return sasaran, False
    sasaran.parent.mkdir(parents=True, exist_ok=True)
    os.replace(sumber_fail, sasaran)
    os.chmod(sasaran, 0o644)
    return sasaran, True


def sha256_fail(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for ketul in iter(lambda: f.read(1 << 20), b""):
            h.update(ketul)
    return h.hexdigest()


def sha256_json(obj) -> str:
    teks = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(teks.encode("utf-8")).hexdigest()


def tulis_json_atomik(p: Path, obj, gz: bool = False) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{p.name}.", dir=p.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            data = json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8")
            f.write(gzip.compress(data, mtime=0) if gz else data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
        os.chmod(p, 0o644)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def baca_json(p: Path, lalai=None):
    if not p.exists():
        return lalai
    with open(p, "rb") as f:
        data = f.read()
    if p.suffix == ".gz":
        data = gzip.decompress(data)
    return json.loads(data.decode("utf-8"))


def tambah_jsonl(p: Path, rekod: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    baris = json.dumps(rekod, ensure_ascii=False, sort_keys=True) + "\n"
    with open(p, "a", encoding="utf-8") as f:
        f.write(baris)
        f.flush()
        os.fsync(f.fileno())


def ruang_bebas_gb(p: Path) -> float:
    p.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(p).free / 1e9
