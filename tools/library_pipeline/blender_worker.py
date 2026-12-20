"""Blender headless worker: batch convert exported FBX directories into embedded-texture GLB files.

Invoked by convert_fbx_to_glb.py via:
  blender --background --python blender_worker.py -- <job.json> <report.json>
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import traceback
from pathlib import Path

import bpy
import mathutils

COL_RE = re.compile(r"(?:^|_)(?:col|collider|select_col|ocl)(?:$|_|\d)", re.IGNORECASE)
LOD_RE = re.compile(r"^(.*?)_Lod(\d+)(.*)$", re.IGNORECASE)
NON_DIFFUSE_SUFFIXES = (
    "_normal", "_nrm", "_bump", "_smbe", "_lsab", "_rmap", "_lightmap",
    "_mask", "_spec", "_rough", "_metal", "_ao", "_emissive", "_emission",
    "_ilm", "_ramp", "_shadow", "_fx", "_noise", "_flow",
)
DIFFUSE_HINTS = ("_diffuse", "_albedo", "_basecolor", "_color", "_d")


CUTOUT_HINTS = (
    "tree", "leaf", "grass", "lvy", "ivy", "flower", "bush", "vine", "fern",
    "bamboo", "reed", "moss", "guanmu", "daocao", "fence", "cloth", "flag",
    "banner", "curtain", "net", "web", "tent", "canopy", "sail", "feather",
)


def is_collision_name(name: str) -> bool:
    low = (name or "").lower()
    if low.endswith("_col") or "_col_" in low or "select_col" in low or low.endswith("_ocl") or "shadowmesh" in low:
        return True
    return False


def is_cutout_candidate(internal_name: str, mat_name: str) -> bool:
    low = f"{internal_name} {mat_name}".lower()
    if "_bark" in low or "shadowmesh" in low:
        return False
    return any(h in low for h in CUTOUT_HINTS)


def strip_blender_dup(name: str) -> str:
    return re.sub(r"\.\d{3}$", "", name)


def is_non_diffuse_image(stem: str) -> bool:
    low = stem.lower()
    return any(low.endswith(s) or (s + "_") in low for s in NON_DIFFUSE_SUFFIXES)


def pick_diffuse_png(
    mat_name: str,
    png_files: list[Path],
    pool_by_stem: dict[str, Path] | None = None,
    internal_name: str = "",
) -> Path | None:
    clean_mat = strip_blender_dup(mat_name)
    low_mat = clean_mat.lower()

    if png_files:
        # 1. Exact material-prefix + diffuse hint in local export folder
        for p in png_files:
            stem = p.stem.lower()
            for hint in DIFFUSE_HINTS:
                if stem == low_mat + hint or stem.startswith(low_mat + hint + "_"):
                    return p

        # 2. Exact match to material name (e.g. Foo.png)
        for p in png_files:
            if p.stem.lower() == low_mat and not is_non_diffuse_image(p.stem):
                return p

        # 3. Prefix match without trailing _Mat / _01 variants
        base_mat = re.sub(r"(_mat|_material|_inst|_lod\d+|_vo)$", "", low_mat)
        candidates = []
        for p in png_files:
            stem = p.stem.lower()
            if is_non_diffuse_image(stem):
                continue
            score = 0
            if stem.startswith(low_mat):
                score += 6
            elif base_mat and stem.startswith(base_mat):
                score += 4
            if any(h in stem for h in DIFFUSE_HINTS):
                score += 5
            mat_toks = set(re.split(r"[_\-\s]+", low_mat))
            img_toks = set(re.split(r"[_\-\s]+", stem))
            score += len(mat_toks & img_toks)
            candidates.append((score, len(stem), p))

        if candidates:
            candidates.sort(key=lambda x: (-x[0], x[1]))
            if candidates[0][0] >= 5 or len(candidates) == 1:
                return candidates[0][2]

    # 4. Shared texture pool exact lookup by material name + diffuse hint
    if pool_by_stem:
        for hint in DIFFUSE_HINTS:
            hit = pool_by_stem.get(low_mat + hint)
            if hit:
                return hit
        hit = pool_by_stem.get(low_mat)
        if hit:
            return hit
        # Try stripping trailing numeric sub-material suffix e.g. Beyd_Object_Tree_Fs_01_01 -> Beyd_Object_Tree_Fs_01_diffuse
        stripped = re.sub(r"_\d+$", "", low_mat)
        if stripped != low_mat:
            for hint in DIFFUSE_HINTS:
                hit = pool_by_stem.get(stripped + hint)
                if hit:
                    return hit
        # Try base without _mat / _inst
        base_mat = re.sub(r"(_mat|_material|_inst|_lod\d+|_vo)$", "", low_mat)
        if base_mat and base_mat != low_mat:
            for hint in DIFFUSE_HINTS:
                hit = pool_by_stem.get(base_mat + hint)
                if hit:
                    return hit
        # Try deriving Beyd_Object_<body_of_internal_name>_diffuse
        if internal_name:
            obj_name = internal_name.replace("Beyd_Gadget_", "Beyd_Object_", 1).lower()
            for cand in (obj_name, internal_name.lower()):
                for hint in DIFFUSE_HINTS:
                    hit = pool_by_stem.get(cand + hint)
                    if hit:
                        return hit
        # Try Beyd_Object_Tilling_<part>_T4/T2_Diffuse and family _01_Diffuse fallbacks
        for src in (low_mat, internal_name.replace("Beyd_Gadget_", "Beyd_Object_", 1).lower()):
            if not src:
                continue
            m_tail = re.match(r"^beyd_object_[a-z]+_(.+)$", src)
            if m_tail:
                tail = m_tail.group(1)
                tail_01 = re.sub(r"_\d+$", "_01", tail)
                for t in (tail, tail_01):
                    for suffix in ("_t4_diffuse", "_t2_diffuse", "_t1_diffuse", "_diffuse"):
                        hit = pool_by_stem.get("beyd_object_tilling_" + t + suffix)
                        if hit:
                            return hit
            # Family _01 variant (e.g. beyd_object_grass_zdguanmu_02 -> beyd_object_grass_zdguanmu_01_diffuse)
            fam = re.sub(r"_\d+$", "_01", src)
            if fam != src:
                for suffix in ("_diffuse", "_bark_diffuse", "_leaf_diffuse", "_albedo"):
                    hit = pool_by_stem.get(fam + suffix)
                    if hit:
                        return hit

    # 5. Fallback in local folder: any diffuse-hinted PNG
    for p in png_files:
        stem = p.stem.lower()
        if any(h in stem for h in DIFFUSE_HINTS) and not is_non_diffuse_image(stem):
            return p

    # 6. Last resort in local folder: any non-normal/non-SMBE PNG
    for p in png_files:
        if not is_non_diffuse_image(p.stem):
            return p
    return None


def analyze_image_alpha(img, internal_name: str = "", mat_name: str = "") -> str:
    """Return 'OPAQUE' or 'MASK'.

    Genshin Impact _Diffuse textures store specular/smoothness/blend masks in the
    alpha channel on solid buildings, rocks, and terrain tiles. Only foliage and
    cutout materials with genuinely transparent background pixels should use MASK.
    """
    if not is_cutout_candidate(internal_name, mat_name):
        return "OPAQUE"
    try:
        if img.channels < 4 or img.size[0] == 0 or img.size[1] == 0:
            return "OPAQUE"
        w, h = img.size[0], img.size[1]
        total = w * h
        step = max(1, total // 4096)
        pixels = img.pixels[:]
        alphas = pixels[3::4 * step]
        if not alphas:
            return "OPAQUE"
        low = sum(1 for a in alphas if a <= 0.12)
        if low / len(alphas) >= 0.02:
            return "MASK"
        return "OPAQUE"
    except Exception:
        return "OPAQUE"


def downscale_if_needed(img, max_dim: int):
    if max_dim <= 0:
        return
    w, h = img.size[0], img.size[1]
    if w > max_dim or h > max_dim:
        scale = max_dim / max(w, h)
        nw = max(1, int(round(w * scale)))
        nh = max(1, int(round(h * scale)))
        img.scale(nw, nh)


def wire_materials(
    png_files: list[Path],
    max_tex: int,
    pool_by_stem: dict[str, Path] | None = None,
    internal_name: str = "",
) -> tuple[int, list[str], list[str]]:
    loaded_cache: dict[Path, bpy.types.Image] = {}
    packed_count = 0
    missing: list[str] = []
    warnings: list[str] = []

    def get_image(p: Path):
        if p in loaded_cache:
            return loaded_cache[p]
        img = bpy.data.images.load(str(p), check_existing=True)
        downscale_if_needed(img, max_tex)
        img.pack()
        loaded_cache[p] = img
        return img

    used_materials = set()
    for obj in bpy.data.objects:
        if obj.type == "MESH":
            for m in obj.data.materials:
                if m is not None:
                    used_materials.add(m)

    for mat in used_materials:
        nt = mat.node_tree
        if nt is None:
            mat.use_nodes = True
            nt = mat.node_tree
        # Rebuild clean Principled BSDF material for reliable glTF 2.0 PBR export
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        if "Roughness" in bsdf.inputs:
            bsdf.inputs["Roughness"].default_value = 0.85
        if "Metallic" in bsdf.inputs:
            bsdf.inputs["Metallic"].default_value = 0.0
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.25

        png = pick_diffuse_png(mat.name, png_files, pool_by_stem, internal_name)
        if png is None:
            missing.append(mat.name)
            continue

        img = get_image(png)
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])

        alpha_mode = analyze_image_alpha(img, internal_name, mat.name)
        if alpha_mode == "MASK":
            # Blender 4.2+/5.x removed mat.blend_method; glTF exporter maps
            # Math(GREATER_THAN) -> BSDF Alpha to alphaMode="MASK" + alphaCutoff.
            gt = nt.nodes.new("ShaderNodeMath")
            gt.operation = "GREATER_THAN"
            gt.inputs[1].default_value = 0.45
            nt.links.new(tex.outputs["Alpha"], gt.inputs[0])
            nt.links.new(gt.outputs["Value"], bsdf.inputs["Alpha"])
            if hasattr(mat, "blend_method"):
                mat.blend_method = "CLIP"
            if hasattr(mat, "alpha_threshold"):
                mat.alpha_threshold = 0.45
            mat.use_backface_culling = False
        else:
            if hasattr(mat, "blend_method"):
                mat.blend_method = "OPAQUE"

    packed_count = len(loaded_cache)
    return packed_count, missing, warnings


def prune_scene_meshes() -> list[str]:
    """Remove collision meshes and redundant lower LODs when Lod0/Vo exists."""
    warnings: list[str] = []
    mesh_objs = [o for o in bpy.data.objects if o.type == "MESH"]

    def is_unwanted_mesh(o: bpy.types.Object) -> bool:
        clean_obj = strip_blender_dup(o.name)
        clean_mesh = strip_blender_dup(o.data.name) if o.data else ""
        if is_collision_name(clean_obj) or is_collision_name(clean_mesh):
            return True
        mats = [m for m in (o.data.materials if o.data else []) if m is not None]
        if mats and all("shadowmesh" in m.name.lower() for m in mats):
            return True
        return False

    # Group LOD variants by stem
    lod_groups: dict[str, list[tuple[int, bpy.types.Object]]] = {}
    for o in mesh_objs:
        clean = strip_blender_dup(o.name)
        if is_unwanted_mesh(o):
            continue
        m = LOD_RE.match(clean)
        if m:
            key = (m.group(1) + m.group(3)).lower()
            lod_groups.setdefault(key, []).append((int(m.group(2)), o))

    drop_lods: set[bpy.types.Object] = set()
    for key, entries in lod_groups.items():
        if len(entries) > 1:
            min_lod = min(lvl for lvl, _ in entries)
            for lvl, obj in entries:
                if lvl > min_lod:
                    drop_lods.add(obj)

    to_delete = []
    for o in list(bpy.data.objects):
        if o.type == "MESH" and (is_unwanted_mesh(o) or o in drop_lods):
            to_delete.append(o)
        elif o.type in ("LIGHT", "CAMERA"):
            to_delete.append(o)

    for o in to_delete:
        bpy.data.objects.remove(o, do_unlink=True)

    # Bake armature deformations into static meshes for reliable static scenery rendering
    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if armatures:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        for o in list(bpy.data.objects):
            if o.type == "MESH" and any(m.type == "ARMATURE" for m in o.modifiers):
                eval_obj = o.evaluated_get(depsgraph)
                baked = bpy.data.meshes.new_from_object(eval_obj)
                old_mesh = o.data
                o.modifiers.clear()
                o.data = baked
                if old_mesh.users == 0:
                    bpy.data.meshes.remove(old_mesh)
                mat_world = o.matrix_world.copy()
                o.parent = None
                o.matrix_world = mat_world
                warnings.append("baked_static_from_armature")
        for arm in armatures:
            bpy.data.objects.remove(arm, do_unlink=True)

    # Strip vertex color attributes so glTF doesn't multiply Genshin shader masks into albedo
    for o in bpy.data.objects:
        if o.type == "MESH":
            for attr in list(o.data.color_attributes):
                o.data.color_attributes.remove(attr)

    return warnings


def measure_scene_yup() -> tuple[list[float], list[float], int, int]:
    """Return (dimensions_yup, center_yup, total_vertices, total_triangles)."""
    bpy.context.view_layer.update()
    min_b = [float("inf")] * 3
    max_b = [float("-inf")] * 3
    verts = 0
    tris = 0
    found = False

    for o in bpy.data.objects:
        if o.type != "MESH" or not o.data.vertices:
            continue
        found = True
        me = o.data
        verts += len(me.vertices)
        for p in me.polygons:
            tris += max(1, len(p.vertices) - 2)
        mw = o.matrix_world
        for v in me.vertices:
            w = mw @ v.co
            for i in range(3):
                if w[i] < min_b[i]:
                    min_b[i] = w[i]
                if w[i] > max_b[i]:
                    max_b[i] = w[i]

    if not found:
        return [1.0, 1.0, 1.0], [0.0, 0.0, 0.0], 0, 0

    # Blender Z-up (X, Y, Z) -> glTF / Three.js Y-up (X, Z, -Y)
    dx = max_b[0] - min_b[0]
    dy_yup = max_b[2] - min_b[2]
    dz_yup = max_b[1] - min_b[1]
    cx = (min_b[0] + max_b[0]) * 0.5
    cy_yup = (min_b[2] + max_b[2]) * 0.5
    cz_yup = -((min_b[1] + max_b[1]) * 0.5)
    dims = [round(dx, 6), round(dy_yup, 6), round(dz_yup, 6)]
    center = [round(cx, 6), round(cy_yup, 6), round(cz_yup, 6)]
    return dims, center, verts, tris


def convert_one(item: dict, max_tex: int, pool_by_stem: dict[str, Path] | None = None) -> dict:
    internal_name = item["internalName"]
    fbx_path = Path(item["fbx"])
    out_glb = Path(item["glb"])
    out_glb.parent.mkdir(parents=True, exist_ok=True)
    png_files = sorted(fbx_path.parent.glob("*.png"))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    warnings: list[str] = []

    try:
        bpy.ops.import_scene.fbx(filepath=str(fbx_path), global_scale=100.0)
    except Exception as exc:
        # Retry ignoring armature/leaf bones for static compatibility
        bpy.ops.wm.read_factory_settings(use_empty=True)
        try:
            bpy.ops.import_scene.fbx(
                filepath=str(fbx_path),
                global_scale=100.0,
                use_anim=False,
                ignore_leaf_bones=True,
                automatic_bone_orientation=False,
            )
            warnings.append(f"fbx_retry_static:{exc}")
        except Exception as exc2:
            return {
                "internalName": internal_name,
                "status": "error",
                "error": f"{exc2}",
                "fbx": str(fbx_path),
            }

    warnings.extend(prune_scene_meshes())
    mesh_objs = [o for o in bpy.data.objects if o.type == "MESH" and len(o.data.vertices) > 0]
    if not mesh_objs:
        return {
            "internalName": internal_name,
            "status": "no_static_export",
            "fbx": str(fbx_path),
            "warnings": warnings,
        }

    packed, missing, mat_warnings = wire_materials(png_files, max_tex, pool_by_stem, internal_name)
    warnings.extend(mat_warnings)
    dims, center, verts, tris = measure_scene_yup()

    # Purge orphan images so unused FBX images aren't packed into GLB
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)

    bpy.ops.export_scene.gltf(
        filepath=str(out_glb),
        export_format="GLB",
        export_yup=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_animations=False,
        export_skins=False,
        export_lights=False,
        export_cameras=False,
    )

    blob = out_glb.read_bytes()
    sha256 = hashlib.sha256(blob).hexdigest()
    return {
        "internalName": internal_name,
        "status": "warning" if (missing or warnings) else "ok",
        "file": f"models/{out_glb.name}",
        "dimensions": dims,
        "boundsCenter": center,
        "mesh": {
            "vertices": verts,
            "triangles": tris,
            "bytes": len(blob),
            "sha256": sha256,
        },
        "packedImages": packed,
        "missingTextures": missing,
        "warnings": sorted(set(warnings)),
    }


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    job_path = Path(argv[0])
    report_path = Path(argv[1])
    job = json.loads(job_path.read_text("utf-8"))
    max_tex = int(job.get("maxTex", 1024))
    pool_by_stem: dict[str, Path] = {}
    for d in job.get("texturePools", []):
        p = Path(d)
        if p.is_dir():
            for png in p.rglob("*.png"):
                if not is_non_diffuse_image(png.stem):
                    pool_by_stem.setdefault(png.stem.lower(), png)
    results = []
    for idx, item in enumerate(job["items"], 1):
        try:
            res = convert_one(item, max_tex, pool_by_stem)
        except Exception as exc:
            res = {
                "internalName": item["internalName"],
                "status": "error",
                "error": f"{exc}\n{traceback.format_exc()}",
            }
        results.append(res)
        if idx % 25 == 0 or idx == len(job["items"]):
            print(f"[worker] {idx}/{len(job['items'])} {item['internalName']} -> {res['status']}", flush=True)
    report_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), "utf-8")


if __name__ == "__main__":
    main()
