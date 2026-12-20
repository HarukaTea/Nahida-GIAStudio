"""Parallel Blender CLI driver: convert a directory of HarukaGIStudio FBX exports to embedded GLBs.

Expects input directory tree containing <internalName>/<internalName>.fbx (+ companion *.png).
Outputs <out_dir>/models/<internalName>.glb and <out_dir>/convert_report.json.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

WORKER_SCRIPT = Path(__file__).resolve().parent / "blender_worker.py"


def find_blender(explicit: str | None = None) -> Path:
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return p
        raise FileNotFoundError(f"Blender executable not found: {p}")
    found = shutil.which("blender")
    if found:
        return Path(found)
    base = Path(r"C:\Program Files\Blender Foundation")
    if base.is_dir():
        candidates = sorted(base.glob("Blender */blender.exe"), reverse=True)
        if candidates:
            return candidates[0]
    raise FileNotFoundError("Could not find blender.exe. Pass --blender explicitly.")


def discover_fbx_items(input_dirs: list[Path], models_dir: Path, skip_existing: bool) -> list[dict]:
    by_name: dict[str, Path] = {}
    for root in input_dirs:
        if not root.is_dir():
            continue
        for fbx in sorted(root.rglob("*.fbx")):
            name = fbx.stem
            if name.endswith("_ColMesh") or name.endswith("_Col"):
                continue
            prev = by_name.get(name)
            if prev is None:
                by_name[name] = fbx
            else:
                prev_pngs = len(list(prev.parent.glob("*.png")))
                cur_pngs = len(list(fbx.parent.glob("*.png")))
                if cur_pngs > prev_pngs:
                    by_name[name] = fbx

    items = []
    for name, fbx in sorted(by_name.items()):
        glb = models_dir / f"{name}.glb"
        if skip_existing and glb.is_file() and glb.stat().st_size > 0:
            continue
        items.append({"internalName": name, "fbx": str(fbx), "glb": str(glb)})
    return items


def load_manifest_items(manifest_path: Path, models_dir: Path, skip_existing: bool) -> list[dict]:
    rows = json.loads(manifest_path.read_text("utf-8"))
    items = []
    for row in rows:
        name = row["internalName"]
        glb = models_dir / f"{name}.glb"
        if skip_existing and glb.is_file() and glb.stat().st_size > 0:
            continue
        items.append({"internalName": name, "fbx": row["fbx"], "glb": str(glb)})
    return items


def run_chunk(blender: Path, chunk_id: int, items: list[dict], max_tex: int, texture_pools: list[str], work_dir: Path) -> list[dict]:
    job_path = work_dir / f"job_{chunk_id}.json"
    report_path = work_dir / f"report_{chunk_id}.json"
    job_path.write_text(json.dumps({"maxTex": max_tex, "texturePools": texture_pools, "items": items}, ensure_ascii=False), "utf-8")
    cmd = [str(blender), "--background", "--factory-startup", "--python", str(WORKER_SCRIPT), "--", str(job_path), str(report_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0 or not report_path.is_file():
        raise RuntimeError(f"Blender worker {chunk_id} failed (rc={proc.returncode}):\n{proc.stderr[-1500:]}\n{proc.stdout[-1500:]}")
    return json.loads(report_path.read_text("utf-8"))


def main():
    parser = argparse.ArgumentParser(description="Batch convert exported FBX models to GLB using Blender CLI.")
    parser.add_argument("inputs", nargs="*", type=Path, help="Input directory(s) containing exported FBX folders")
    parser.add_argument("--manifest", type=Path, default=None, help="Optional pre-filtered JSON manifest of {internalName, fbx}")
    parser.add_argument("-o", "--out-dir", type=Path, required=True, help="Output library root (writes models/*.glb)")
    parser.add_argument("--report", type=Path, help="Output conversion report JSON (default: <out-dir>/convert_report.json)")
    parser.add_argument("--blender", type=str, default=None, help="Path to blender.exe")
    parser.add_argument("--workers", type=int, default=max(1, min(6, (os.cpu_count() or 4) // 2)), help="Parallel Blender processes")
    parser.add_argument("--max-tex", type=int, default=1024, help="Maximum texture dimension (0 = keep original)")
    parser.add_argument("--texture-pool", nargs="*", type=Path, default=[], help="Optional shared PNG texture directories for cross-.blk fallback")
    parser.add_argument("--skip-existing", action="store_true", help="Skip models whose .glb already exists")
    args = parser.parse_args()

    blender = find_blender(args.blender)
    models_dir = args.out_dir / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    report_out = args.report or (args.out_dir / "convert_report.json")

    items = load_manifest_items(args.manifest, models_dir, args.skip_existing) if args.manifest else discover_fbx_items(args.inputs, models_dir, args.skip_existing)
    if not items:
        print("No FBX models to convert.")
        return

    workers = max(1, min(args.workers, len(items)))
    chunks = [items[i::workers] for i in range(workers)]
    print(f"Converting {len(items)} FBX models using {workers} Blender worker(s) ({blender.name})...", flush=True)

    all_results: list[dict] = []
    texture_pools = [str(p.resolve()) for p in args.texture_pool if p.is_dir()]
    with tempfile.TemporaryDirectory(prefix="nahidagia_blend_") as tmp:
        tmp_dir = Path(tmp)
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(run_chunk, blender, idx, chunk, args.max_tex, texture_pools, tmp_dir): idx for idx, chunk in enumerate(chunks)}
            for fut in as_completed(futs):
                idx = futs[fut]
                res = fut.result()
                all_results.extend(res)
                ok = sum(1 for r in res if r.get("status") == "ok")
                warn = sum(1 for r in res if r.get("status") == "warning")
                err = sum(1 for r in res if r.get("status") == "error")
                print(f"[chunk {idx}] done: {len(res)} total (ok={ok}, warn={warn}, err={err})", flush=True)

    all_results.sort(key=lambda r: r["internalName"])
    report_out.parent.mkdir(parents=True, exist_ok=True)
    report_out.write_text(json.dumps(all_results, ensure_ascii=False, indent=2), "utf-8")

    summary = {
        "total": len(all_results),
        "ok": sum(1 for r in all_results if r.get("status") == "ok"),
        "warning": sum(1 for r in all_results if r.get("status") == "warning"),
        "no_static_export": sum(1 for r in all_results if r.get("status") == "no_static_export"),
        "error": sum(1 for r in all_results if r.get("status") == "error"),
    }
    print("Conversion summary:", json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
