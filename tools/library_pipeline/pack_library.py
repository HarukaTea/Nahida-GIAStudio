"""Pack library/ into a deterministic, streaming-safe .tar.xz for core/model_pack.py.

Every entry is stored as a regular file under `library/...`, with `library/catalog.json`
written early and verified against Python's `tarfile.open(..., mode='r|xz')` stream reader.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import lzma
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path


def find_7z() -> str | None:
    found = shutil.which("7z")
    if found:
        return found
    default = Path(r"C:\Program Files\7-Zip\7z.exe")
    return str(default) if default.is_file() else None


def collect_library_files(library_dir: Path) -> list[tuple[Path, str]]:
    catalog_path = library_dir / "catalog.json"
    if not catalog_path.is_file():
        raise FileNotFoundError(f"Missing {catalog_path}")
    doc = json.loads(catalog_path.read_text("utf-8"))
    files: list[tuple[Path, str]] = [(catalog_path, "library/catalog.json")]
    sources = library_dir / "SOURCES.md"
    if sources.is_file():
        files.append((sources, "library/SOURCES.md"))
    seen = {rel for _, rel in files}
    for asset in sorted(doc.get("assets", []), key=lambda a: a.get("file", "")):
        rel = asset.get("file") or asset.get("glb")
        if not rel:
            continue
        p = (library_dir / rel).resolve()
        if not p.is_relative_to(library_dir.resolve()) or not p.is_file():
            raise FileNotFoundError(f"Missing model file referenced by catalog.json: {rel}")
        arcname = "library/" + rel.replace("\\", "/").lstrip("/")
        if arcname not in seen:
            seen.add(arcname)
            files.append((p, arcname))
    thumbs_dir = library_dir / "thumbs"
    if thumbs_dir.is_dir():
        for tp in sorted(thumbs_dir.glob("*.webp")):
            if tp.is_file():
                arcname = "library/thumbs/" + tp.name
                if arcname not in seen:
                    seen.add(arcname)
                    files.append((tp, arcname))
    return files


def build_tar(files: list[tuple[Path, str]], tar_path: Path):
    with tarfile.open(tar_path, mode="w", format=tarfile.PAX_FORMAT) as tf:
        for src, arcname in files:
            info = tf.gettarinfo(str(src), arcname=arcname)
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            info.mode = 0o644
            with src.open("rb") as fh:
                tf.addfile(info, fh)


def compress_xz(tar_path: Path, out_xz: Path, level: int = 6):
    seven_zip = find_7z()
    if seven_zip:
        if out_xz.exists():
            out_xz.unlink()
        cmd = [seven_zip, "a", "-txz", f"-mx={level}", "-mmt=on", str(out_xz), str(tar_path)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0 or not out_xz.is_file():
            raise RuntimeError(f"7z compression failed:\n{proc.stderr}\n{proc.stdout}")
        return
    with tar_path.open("rb") as src, lzma.open(out_xz, "wb", preset=level) as dst:
        shutil.copyfileobj(src, dst, 1024 * 1024)


def collect_thumbs_files(library_dir: Path) -> list[tuple[Path, str]]:
    thumbs_dir = library_dir / "thumbs"
    if not thumbs_dir.is_dir():
        raise FileNotFoundError(f"Missing {thumbs_dir}")
    files: list[tuple[Path, str]] = []
    for tp in sorted(thumbs_dir.glob("*.webp")):
        if tp.is_file():
            files.append((tp, "library/thumbs/" + tp.name))
    if not files:
        raise FileNotFoundError(f"No .webp thumbnails found in {thumbs_dir}")
    return files


def verify_stream(xz_path: Path, expected_count: int, *, require_catalog: bool = True) -> tuple[int, str]:
    sha = hashlib.sha256()
    size = 0
    with xz_path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            sha.update(chunk)
            size += len(chunk)

    count = 0
    has_catalog = False
    with xz_path.open("rb") as raw, tarfile.open(fileobj=raw, mode="r|xz", bufsize=64 * 1024) as arc:
        for item in arc:
            if not item.isfile():
                raise ValueError(f"Unexpected non-file entry in archive: {item.name}")
            rel = Path(item.name).relative_to("library")
            if rel == Path("catalog.json"):
                has_catalog = True
            count += 1
    if (require_catalog and not has_catalog) or count != expected_count:
        raise ValueError(f"Stream verification mismatch: entries={count}, expected={expected_count}, has_catalog={has_catalog}")
    return size, sha.hexdigest()


def main():
    parser = argparse.ArgumentParser(description="Pack library/ into a verified .tar.xz distribution archive.")
    parser.add_argument("library_dir", type=Path, default=Path("library"), nargs="?")
    parser.add_argument("-o", "--output", type=Path, default=None)
    parser.add_argument("--thumbs-only", action="store_true", help="Pack only library/thumbs/*.webp into a standalone archive")
    parser.add_argument("--level", type=int, default=6, help="XZ compression level (1-9, default 6)")
    args = parser.parse_args()

    if args.output is None:
        args.output = Path("dist/NahidaGIAStudio-thumbs-7.3.0-261221.tar.xz" if args.thumbs_only else "dist/NahidaGIAStudio-7.3.0-261220.tar.xz")

    files = collect_thumbs_files(args.library_dir) if args.thumbs_only else collect_library_files(args.library_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    print(f"Packing {len(files)} files from {args.library_dir} -> {args.output} (level={args.level})...", flush=True)

    with tempfile.TemporaryDirectory(prefix="nahidagia_pack_") as tmp:
        tar_path = Path(tmp) / "library.tar"
        build_tar(files, tar_path)
        tar_size = tar_path.stat().st_size
        print(f"Uncompressed tar: {tar_size:,} bytes ({tar_size / 1024**2:.1f} MB). Compressing...", flush=True)
        compress_xz(tar_path, args.output, args.level)

    size, digest = verify_stream(args.output, len(files), require_catalog=not args.thumbs_only)
    result = {
        "output": str(args.output.resolve()),
        "entries": len(files),
        "sizeBytes": size,
        "sizeMB": round(size / (1024 * 1024), 2),
        "sha256": digest,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
