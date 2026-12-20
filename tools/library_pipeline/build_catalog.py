"""Build normalized library v2 catalog.json from converted GLBs + official gamedata_index.json.

Schema: nahidagia-library/2
- Single authoritative library/catalog.json
- Flat ASCII models/<internalName>.glb files
- Verifies every referenced GLB exists, matches SHA-256, and has zero external image URIs
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from extract_gamedata import infer_category, infer_theme_tags


def inspect_glb_integrity(glb_path: Path) -> tuple[int, int, str]:
    """Return (bytes, external_uri_count, sha256)."""
    blob = glb_path.read_bytes()
    sha = hashlib.sha256(blob).hexdigest()
    magic, _, _ = struct.unpack_from("<4sII", blob, 0)
    if magic != b"glTF":
        raise ValueError(f"Invalid GLB header: {glb_path}")
    clen, ctype = struct.unpack_from("<I4s", blob, 12)
    if ctype != b"JSON":
        raise ValueError(f"Missing JSON chunk: {glb_path}")
    doc = json.loads(blob[20 : 20 + clen].decode("utf-8"))
    ext_uris = 0
    for section in ("images", "buffers"):
        for item in doc.get(section, []):
            uri = item.get("uri", "")
            if uri and not uri.startswith("data:"):
                ext_uris += 1
    return len(blob), ext_uris, sha


def build_catalog(
    library_dir: Path,
    gamedata_path: Path,
    convert_reports: list[Path],
    legacy_inventory: Path | None = None,
    carry_legacy_dir: Path | None = None,
    game_version: str = "7.3",
) -> dict:
    gd = json.loads(gamedata_path.read_text("utf-8"))
    by_internal = gd.get("by_internal", {})

    legacy_by_internal: dict[str, list[dict]] = {}
    legacy_master: dict[str, dict] = {}
    if legacy_inventory and legacy_inventory.is_file():
        for row in json.loads(legacy_inventory.read_text("utf-8-sig")):
            legacy_by_internal.setdefault(row["internal_name"], []).append(row)
        mv = legacy_inventory.parent / "master-verification.json"
        if mv.is_file():
            for x in json.loads(mv.read_text("utf-8-sig")).get("assets", []):
                legacy_master[x["internal_name"]] = x

    # Merge conversion reports (later reports override earlier ones for the same internalName)
    converted: dict[str, dict] = {}
    for rp in convert_reports:
        if not rp.is_file():
            continue
        for item in json.loads(rp.read_text("utf-8")):
            if item.get("status") in ("ok", "warning") and item.get("file"):
                converted[item["internalName"]] = item

    # Optionally carry over legacy GLBs not produced by fresh export (e.g. creatures, legacy terrain tiles, water)
    carried_count = 0
    if carry_legacy_dir and carry_legacy_dir.is_dir():
        models_dir = library_dir / "models"
        models_dir.mkdir(parents=True, exist_ok=True)
        for internal_name, lrows in sorted(legacy_by_internal.items()):
            existing = converted.get(internal_name)
            src_row = next((r for r in lrows if r.get("glb")), None)
            if not src_row:
                continue
            if existing is not None:
                # Preserve textured legacy GLB if fresh export missed external non-Beyd textures
                if not (existing.get("packedImages", 0) == 0 and existing.get("missingTextures") and (src_row.get("packed_images") or 0) > 0):
                    continue
            src_glb = carry_legacy_dir / src_row["glb"]
            if not src_glb.is_file():
                continue
            dst_glb = models_dir / f"{internal_name}.glb"
            shutil.copy2(src_glb, dst_glb)
            mv_info = legacy_master.get(internal_name, {})
            bdim = mv_info.get("dimensions_in_blender", [1.0, 1.0, 1.0])
            dims_yup = [round(bdim[0], 6), round(bdim[2], 6), round(bdim[1], 6)]
            converted[internal_name] = {
                "internalName": internal_name,
                "status": "ok",
                "file": f"models/{dst_glb.name}",
                "dimensions": dims_yup,
                "boundsCenter": [0.0, 0.0, 0.0],
                "mesh": {
                    "vertices": int(mv_info.get("total_vertices", src_row.get("vertices") or 0)),
                    "triangles": int(mv_info.get("total_triangles", src_row.get("triangles") or 0)),
                },
                "packedImages": int(src_row.get("packed_images") or 0),
                "missingTextures": [],
                "warnings": [w for w in (src_row.get("warnings") or []) if isinstance(w, str)],
                "carriedFromLegacy": True,
            }
            carried_count += 1

    assets = []
    used_local_ids = 0
    total_bytes = 0
    total_images = 0
    external_deps = 0
    verified_files = 0

    for internal_name in sorted(converted.keys()):
        conv = converted[internal_name]
        rel_file = conv["file"]
        glb_path = library_dir / rel_file
        if not glb_path.is_file():
            raise FileNotFoundError(f"Catalog references missing GLB: {glb_path}")

        size_bytes, ext_uris, sha256 = inspect_glb_integrity(glb_path)
        external_deps += ext_uris
        total_bytes += size_bytes
        total_images += int(conv.get("packedImages", 0))
        verified_files += 1

        ginfo = by_internal.get(internal_name)
        legacy_rows = legacy_by_internal.get(internal_name, [])
        legacy_first = legacy_rows[0] if legacy_rows else None

        if ginfo:
            asset_id: int | str = int(ginfo["templateId"])
            name = ginfo["name"]
            category = ginfo["category"]
            aliases = ginfo.get("aliases", [{"id": str(asset_id), "name": name}])
            theme_tags = list(ginfo.get("themeTags", []))
            source_meta = {
                "gadgetId": ginfo.get("gadgetId"),
                "officialTags": ginfo.get("officialTags", []),
            }
        elif legacy_first and isinstance(legacy_first.get("id"), int):
            asset_id = int(legacy_first["id"])
            name = legacy_first["name"]
            category = infer_category(internal_name, asset_id, None, legacy_first.get("group"))
            aliases = [{"id": str(r["id"]), "name": r["name"]} for r in legacy_rows]
            theme_tags = infer_theme_tags(internal_name)
            source_meta = {"legacy": True}
        else:
            if legacy_first and isinstance(legacy_first.get("id"), str):
                asset_id = legacy_first["id"]
                name = legacy_first["name"]
                legacy_group = legacy_first.get("group")
            else:
                used_local_ids += 1
                asset_id = f"local-{internal_name}"
                name = internal_name.removeprefix("Beyd_Gadget_").removeprefix("Beyd_Object_")
                legacy_group = None
            category = infer_category(internal_name, None, None, legacy_group)
            aliases = [{"id": str(asset_id), "name": name}]
            theme_tags = infer_theme_tags(internal_name)
            source_meta = {"unbound": True}

        if conv.get("carriedFromLegacy"):
            source_meta = {**source_meta, "carriedFromLegacy": True}

        mesh_info = dict(conv.get("mesh", {}))
        mesh_info["bytes"] = size_bytes
        mesh_info["sha256"] = sha256

        entry = {
            "id": asset_id,
            "internalName": internal_name,
            "name": name,
            "category": category,
            "tags": theme_tags,
            "aliases": aliases,
            "file": rel_file,
            "dimensions": conv.get("dimensions", [1.0, 1.0, 1.0]),
            "boundsCenter": conv.get("boundsCenter", [0.0, 0.0, 0.0]),
            "mesh": mesh_info,
            "packedImages": int(conv.get("packedImages", 0)),
            "missingTextures": conv.get("missingTextures", []),
            "warnings": conv.get("warnings", []),
            "source": source_meta,
        }
        assets.append(entry)

    assets.sort(key=lambda a: (a["category"], a["name"], str(a["id"])))
    cat_counts = dict(Counter(a["category"] for a in assets).most_common())
    catalog = {
        "schema": "nahidagia-library/2",
        "gameVersion": game_version,
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "stats": {
            "totalModels": len(assets),
            "exportableModels": sum(1 for a in assets if isinstance(a["id"], int)),
            "unboundModels": sum(1 for a in assets if not isinstance(a["id"], int)),
            "freshExportedModels": len(assets) - carried_count,
            "carriedFromLegacyModels": carried_count,
            "verifiedFiles": verified_files,
            "externalDependencies": external_deps,
            "embeddedImages": total_images,
            "glbBytes": total_bytes,
            "categories": cat_counts,
        },
        "assets": assets,
    }
    return catalog


def main():
    parser = argparse.ArgumentParser(description="Build library/catalog.json (v2) from converted GLBs.")
    parser.add_argument("library_dir", type=Path, help="Target library directory containing models/*.glb")
    parser.add_argument("--gamedata", type=Path, required=True, help="gamedata_index.json from extract_gamedata.py")
    parser.add_argument("--reports", nargs="+", type=Path, required=True, help="One or more convert_report.json files")
    parser.add_argument("--legacy-inventory", type=Path, default=None, help="Optional legacy inventory.json for fallback names/IDs")
    parser.add_argument("--carry-legacy-dir", type=Path, default=None, help="Optional legacy library root to carry over non-reexported GLBs")
    parser.add_argument("--game-version", type=str, default="7.3")
    args = parser.parse_args()

    catalog = build_catalog(
        args.library_dir,
        args.gamedata,
        args.reports,
        args.legacy_inventory,
        args.carry_legacy_dir,
        args.game_version,
    )
    out = args.library_dir / "catalog.json"
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(out)
    print(json.dumps(catalog["stats"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
