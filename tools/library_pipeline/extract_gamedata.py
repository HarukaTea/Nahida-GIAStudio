"""Extract official Miliastra (Beyond) metadata from AnimeGameData (zip or folder).

Produces a normalized JSON index containing:
- by_internal: Beyd_Gadget_* -> official templateId, Chinese name, category, bounds, aliases
- by_template_id: str(templateId) -> entry
- unlisted_base: BeyondGadgetBase rows (e.g. upcoming/unlisted 20003675..20004665)
- monsters: BeyondMonsterTemplate + BeyondMonsterBase entries
"""
from __future__ import annotations

import argparse
import json
import zipfile
from collections import defaultdict
from pathlib import Path

REQUIRED_FILES = {
    "gadget_list": "ExcelBinOutput/BeyondGadgetListExcelConfigData.json",
    "gadget_base": "ExcelBinOutput/BeyondGadgetBaseExcelConfigData.json",
    "gadgets": "ExcelBinOutput/GadgetExcelConfigData.json",
    "monster_base": "ExcelBinOutput/BeyondMonsterBaseExcelConfigData.json",
    "monster_tpl": "ExcelBinOutput/BeyondMonsterTemplateExcelConfigData.json",
    "official_entity": "ExcelBinOutput/BeyondOfficialEntityExcelConfigData.json",
    "textmap": "TextMap/TextMapCHS.json",
}

PRIMITIVE_IDS = {
    10009001: "长方体",
    10009002: "球体",
    10009003: "平面",
    10009004: "三棱柱",
    10009005: "五棱柱",
    10009006: "三棱锥",
    10009007: "五棱锥",
    10009008: "圆柱",
    10009009: "圆锥",
    10009010: "线框长方体",
    10009011: "线框圆柱",
}

THEME_PREFIXES = {
    "ZD": "至冬",
    "Ndkl": "挪德卡莱",
    "LJC": "垃圾场工业",
    "Ljxs": "垃圾场工业",
    "NXZ": "那夏镇",
    "Nt": "纳塔",
    "Fd": "枫丹",
    "FD": "枫丹",
    "Xm": "须弥",
    "Dq": "稻妻",
    "Ly": "璃月",
    "Md": "蒙德",
    "Bhyl": "边海灯塔",
    "CWL": "宠物乐园",
}


def read_json_source(source: Path, rel_path: str):
    if source.is_file() and source.suffix.lower() == ".zip":
        with zipfile.ZipFile(source) as zf:
            names = zf.namelist()
            match = next((n for n in names if n.endswith("/" + rel_path) or n == rel_path), None)
            if not match:
                raise FileNotFoundError(f"Missing {rel_path} inside {source}")
            return json.loads(zf.read(match).decode("utf-8"))
    direct = source / rel_path
    if direct.is_file():
        return json.loads(direct.read_text("utf-8"))
    flat = source / Path(rel_path).name
    if flat.is_file():
        return json.loads(flat.read_text("utf-8"))
    raise FileNotFoundError(f"Missing {rel_path} under {source}")


def infer_category(internal_name: str, template_id: int | None, kind: str | None, legacy_group: str | None = None) -> str:
    if template_id in PRIMITIVE_IDS:
        return "几何体"
    if kind == "DROP_GATHER":
        return "掉落物"
    if internal_name.startswith("Beyd_Tile_"):
        return "地块"
    if internal_name.startswith("Beyd_Struct_") or internal_name.startswith("Beyd_Gadget_Struct_"):
        return "建筑构件"
    if internal_name.startswith(("Beyd_Monster_", "Beyd_Animal_")):
        return "生物模型"
    if legacy_group and not legacy_group.startswith(("补充", "原始")):
        return legacy_group
    if template_id is not None and 10005000 <= template_id < 10006000:
        return "交互机关"
    if template_id is not None and 10006000 <= template_id < 10007000:
        return "挑战装置"
    toks = internal_name.split("_")
    sub = toks[2] if len(toks) > 2 else ""
    if sub in ("Tree", "Grass", "Stone", "Rock", "Lvy", "Berg", "WaterFall"):
        return "自然景观"
    if sub in ("Build", "Gigas"):
        return "建筑构件"
    if sub in ("Light", "Prop"):
        return "建筑装饰"
    return legacy_group or "建筑装饰"


def infer_theme_tags(internal_name: str) -> list[str]:
    toks = internal_name.split("_")
    body = "_".join(toks[3:]) if len(toks) > 3 else internal_name
    tags = []
    for prefix, label in THEME_PREFIXES.items():
        if body.startswith(prefix):
            if label not in tags:
                tags.append(label)
            break
    if "_ZD" in internal_name and "至冬" not in tags:
        tags.append("至冬")
    return tags


def extract(source: Path, legacy_inventory: Path | None = None) -> dict:
    glist = read_json_source(source, REQUIRED_FILES["gadget_list"])
    gbase = read_json_source(source, REQUIRED_FILES["gadget_base"])
    gadgets = read_json_source(source, REQUIRED_FILES["gadgets"])
    mbase = read_json_source(source, REQUIRED_FILES["monster_base"])
    mtpl = read_json_source(source, REQUIRED_FILES["monster_tpl"])
    tm = read_json_source(source, REQUIRED_FILES["textmap"])

    legacy_by_tid: dict[int, dict] = {}
    legacy_by_internal: dict[str, dict] = {}
    if legacy_inventory and legacy_inventory.is_file():
        for row in json.loads(legacy_inventory.read_text("utf-8-sig")):
            if isinstance(row.get("id"), int):
                legacy_by_tid[row["id"]] = row
            legacy_by_internal.setdefault(row["internal_name"], row)

    base_by_id = {row["id"]: row for row in gbase}
    gadget_by_id = {row["id"]: row for row in gadgets}

    by_internal_rows: dict[str, list[dict]] = defaultdict(list)
    by_template_id: dict[str, dict] = {}
    used_base_ids: set[int] = set()

    for row in glist:
        kind = row.get("ONJKDMLAOJM")
        if kind in ("ROLESTATUS", "TILEMAP_MATERIAL"):
            continue
        tid = row.get("DMGIKPINJEO")
        if not isinstance(tid, int):
            continue
        icon = row.get("icon", "")
        icon_name = icon.split("/")[-1] if icon else ""
        internal_name = icon_name[3:] if icon_name.startswith("UI_") else icon_name
        if not internal_name:
            continue

        name = tm.get(str(row.get("nameTextMapHash", "")), "").strip()
        b = base_by_id.get(tid)
        if b:
            used_base_ids.add(tid)
            if not name and b.get("IHIKLLINLGO"):
                name = tm.get(str(b["IHIKLLINLGO"]), "").strip()
        if not name and tid in legacy_by_tid:
            name = legacy_by_tid[tid].get("name", "")
        if not name:
            name = internal_name

        g = gadget_by_id.get(b["gadgetId"]) if b and "gadgetId" in b else None
        legacy_group = (legacy_by_tid.get(tid) or legacy_by_internal.get(internal_name) or {}).get("group")
        category = infer_category(internal_name, tid, kind, legacy_group)
        entry = {
            "templateId": tid,
            "internalName": internal_name,
            "name": name,
            "category": category,
            "kind": kind,
            "officialTags": row.get("FDILLBIHICC", []),
            "themeTags": infer_theme_tags(internal_name),
            "gadgetId": b.get("gadgetId") if b else None,
            "prefabPathHash": g.get("prefabPathHash") if g else None,
            "officialBounds": b.get("MNOCHMPDOMA") if b else None,
            "officialCenter": b.get("BOIBJICHLHG") if b else None,
            "loadCost": b.get("CDJDIGHNCIK") if b else None,
            "memoryCost": b.get("LFOOMJHMBPB") if b else None,
        }
        by_internal_rows[internal_name].append(entry)
        by_template_id[str(tid)] = entry

    by_internal: dict[str, dict] = {}
    for internal_name, entries in sorted(by_internal_rows.items()):
        entries.sort(key=lambda e: (0 if e["kind"] == "OFFICIAL" else 1, e["templateId"]))
        primary = dict(entries[0])
        primary["aliases"] = [{"id": str(e["templateId"]), "name": e["name"]} for e in entries]
        by_internal[internal_name] = primary

    unlisted_base = []
    for b in sorted(gbase, key=lambda x: x["id"]):
        if b["id"] in used_base_ids or b["id"] < 10000000:
            continue
        g = gadget_by_id.get(b.get("gadgetId"), {})
        unlisted_base.append({
            "templateId": b["id"],
            "gadgetId": b.get("gadgetId"),
            "name": tm.get(str(b.get("IHIKLLINLGO", "")), "").strip(),
            "prefabPathHash": g.get("prefabPathHash"),
            "officialBounds": b.get("MNOCHMPDOMA"),
            "officialCenter": b.get("BOIBJICHLHG"),
            "loadCost": b.get("CDJDIGHNCIK"),
            "memoryCost": b.get("LFOOMJHMBPB"),
        })

    mtpl_by_id = {x["id"]: x for x in mtpl}
    monsters = []
    for m in mbase:
        tpl_id = m.get("OMGFIEGGNBJ")
        tpl = mtpl_by_id.get(tpl_id, {})
        monsters.append({
            "monsterId": m.get("monsterId"),
            "templateId": tpl_id,
            "name": tm.get(str(tpl.get("JDIBLPCEIFP", "")), "").strip(),
            "configName": tpl.get("KMNABLJOOFH", ""),
        })

    return {
        "schema": "nahidagia-gamedata/1",
        "stats": {
            "uniqueGadgetInternals": len(by_internal),
            "templateIdEntries": len(by_template_id),
            "unlistedBaseCount": len(unlisted_base),
            "monsterCount": len(monsters),
        },
        "by_internal": by_internal,
        "by_template_id": by_template_id,
        "unlisted_base": unlisted_base,
        "monsters": monsters,
    }


def main():
    parser = argparse.ArgumentParser(description="Extract Miliastra official metadata from AnimeGameData.")
    parser.add_argument("source", type=Path, help="Path to AnimeGameData .zip or directory")
    parser.add_argument("-o", "--output", type=Path, required=True, help="Output gamedata_index.json path")
    parser.add_argument("--legacy-inventory", type=Path, default=Path("library/inventory.json"))
    args = parser.parse_args()

    result = extract(args.source, args.legacy_inventory if args.legacy_inventory.is_file() else None)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps(result["stats"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
