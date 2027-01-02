"""Miliastra VFX library index, filtering, user favorites/queue, and asset resolution."""
from __future__ import annotations

import base64
import json
import math
import re
import shutil
import threading
import uuid
from pathlib import Path

from .branding import environment
from .i18n import tr
from .scene import vec
from .workspace import bundle_root


SAFE_NAME_RE = re.compile(r'^[A-Za-z0-9_\-\.]+$')
MAX_QUEUE_ITEMS = 200


def effect_id(value) -> int:
    if isinstance(value, str) and value.isdecimal():
        value = int(value)
    if type(value) is not int or not 0 < value <= 0xffffffff:
        raise ValueError(tr('请提供有效的特效 ID（正整数）', 'Provide a valid VFX ID (positive integer)'))
    return value


def normalize_vfx_item(item: dict, meta: dict | None = None) -> dict:
    """Keep queue entries and exported anchor transforms in the same format."""
    if not isinstance(item, dict):
        raise ValueError(tr('特效条目必须为对象', 'VFX entry must be a JSON object'))
    meta = meta or {}
    ident = effect_id(item.get('id', meta.get('id')))
    name = str(item.get('effectName') or '').strip() or f'Effect_{ident}'
    return {
        'effectName': name,
        'id': ident,
        'name': str(item.get('name') or meta.get('name') or name),
        'position': vec(item.get('position'), [0, 0, 0]),
        'rotation': vec(item.get('rotation'), [0, 0, 0]),
        'scale': vec(item.get('scale'), [1, 1, 1], scale=True),
    }


def _is_vfx_library_dir(path: Path) -> bool:
    cat = path / 'catalog.json'
    if not cat.is_file():
        return False
    if (path / 'effects').is_dir():
        return True
    try:
        with cat.open(encoding='utf-8-sig') as stream:
            head = stream.read(512)
        return 'genshin-vfx-library' in head or '"effects"' in head
    except (OSError, UnicodeError):
        return False


def _read_catalog(root: Path) -> dict:
    raw = json.loads((root / 'catalog.json').read_text('utf-8-sig'))
    if not isinstance(raw, dict) or not isinstance(raw.get('effects'), list):
        raise ValueError('特效库索引缺少有效的 effects 列表。')
    if any(not isinstance(item, dict) for item in raw['effects']):
        raise ValueError('特效库索引中的条目必须为对象。')
    return raw


def _catalog_metric(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def _has_playable_effect(root: Path) -> bool:
    if not (root / 'effects').is_dir():
        return False
    try:
        for row in _read_catalog(root)['effects']:
            name = str(row.get('effectName') or '').strip()
            if name and (root / 'effects' / f'{name}.vfx.json').is_file():
                return True
    except (OSError, ValueError):
        pass
    return False


def resolve_vfx_library_root(data_dir: Path | None = None) -> Path:
    def configured(path: Path) -> Path:
        # The installer always writes to the workspace. An empty or incomplete
        # override must not hide a successful install on the next startup.
        if data_dir:
            local = (Path(data_dir) / 'vfx_library').resolve()
            if (local != path and (local / 'catalog.json').is_file()
                    and not _has_playable_effect(path) and _has_playable_effect(local)):
                return local
        return path

    env_root = environment('VFX_ROOT')
    if env_root:
        p = Path(env_root).expanduser().resolve()
        if p.is_dir():
            return configured(p)
    if data_dir:
        cfg = Path(data_dir) / 'config.local.json'
        if cfg.is_file():
            try:
                raw = json.loads(cfg.read_text('utf-8-sig'))
                if raw.get('vfxRoot'):
                    p = (cfg.parent / raw['vfxRoot']).resolve()
                    if p.is_dir():
                        return configured(p)
            except Exception:
                pass

    candidates: list[Path] = []
    if data_dir:
        dd = Path(data_dir).resolve()
        candidates.extend([
            dd / 'vfx_library',
            dd.parent / 'vfx_library',
            dd.parent / 'GenshinVFXViewer-Haruka' / 'library',
            dd.parent / 'GenshinVFXViewer' / 'library',
        ])
        if dd.parent.name.lower() == 'dist' and len(dd.parents) >= 3:
            repo_root = dd.parents[1]
            candidates.extend([
                repo_root / 'vfx_library',
                repo_root.parent / 'vfx_library',
                repo_root.parent / 'GenshinVFXViewer-Haruka' / 'library',
                repo_root.parent / 'GenshinVFXViewer' / 'library',
            ])
    root = bundle_root()
    candidates.extend([
        root / 'vfx_library',
        root.parent / 'vfx_library',
        root.parent / 'GenshinVFXViewer-Haruka' / 'library',
        root.parent / 'GenshinVFXViewer' / 'library',
    ])
    for c in candidates:
        if _is_vfx_library_dir(c):
            return c.resolve()
    base = Path(data_dir).resolve() if data_dir else root
    return (base / 'vfx_library').resolve()


class VfxLibrary:
    def __init__(self, data_dir: Path, root: Path | None = None):
        self.data_dir = Path(data_dir).resolve()
        self._explicit_root = Path(root).resolve() if root else None
        self.lock = threading.RLock()
        self.state_path = self.data_dir / 'vfx_state.json'
        self.state_warning = ''
        self._backup_pending = False
        try:
            self.reload()
        except (OSError, ValueError, TypeError) as exc:
            # VFX is optional on startup. Explicit roots (including staged
            # installs) and later reloads must still report validation failures.
            if self._explicit_root is not None:
                raise
            self._clear_index(resolve_vfx_library_root(self.data_dir))
            self.stats['loadError'] = f'特效库索引读取失败（{self.root}）。{exc}'
        # Older queue entries may only have an effect name. Resolve their ID
        # against this library, keeping explicit IDs from other packs intact.
        self.state = self._load_state()

    def _clear_index(self, root: Path) -> None:
        self.root = root
        self.schema = 'genshin-vfx-library/1'
        self.game_version = '7.3'
        self.generated_at = ''
        self.stats = dict(totalEffects=0, readyEffects=0, thumbsCount=0, texturesCount=0,
                          meshesCount=0, libraryRoot=str(root), available=False)
        self.tags: list[dict] = []
        self.effects: list[dict] = []
        self.by_name: dict[str, dict] = {}
        self.by_id: dict[int, dict] = {}
        self.source_groups: list[dict] = []

    def _load_state(self) -> dict:
        state = {'favorites': [], 'recent': [], 'queue': []}
        try:
            raw = json.loads(self.state_path.read_bytes())
        except FileNotFoundError:
            return state
        except (OSError, ValueError, RecursionError):
            raw = None
        if not isinstance(raw, dict):
            self._backup_pending = True
            raw = {}
        for key in ('favorites', 'recent'):
            values = raw.get(key, [])
            if not isinstance(values, list):
                self._backup_pending = True
                continue
            names = [v.strip() for v in values if isinstance(v, str) and v.strip()]
            if len(values) != len(names):
                self._backup_pending = True
            state[key] = list(dict.fromkeys(names))
        state['recent'] = state['recent'][:40]

        rows = raw.get('queue', [])
        if not isinstance(rows, list):
            self._backup_pending = True
            rows = []
        uids = set()
        for row in rows:
            if len(state['queue']) >= MAX_QUEUE_ITEMS:
                self._backup_pending = True
                break
            name = row.get('effectName') if isinstance(row, dict) else None
            if not isinstance(name, str) or not name.strip():
                self._backup_pending = True
                continue
            try:
                item = normalize_vfx_item(row, self.by_name.get(name.strip()))
            except (ValueError, OverflowError):
                self._backup_pending = True
                continue
            key = row.get('uid')
            if not isinstance(key, str) or not key or key in uids:
                key = uuid.uuid4().hex
                self._backup_pending = True
            uids.add(key)
            state['queue'].append({'uid': key, **item})
        if self._backup_pending:
            self.state_warning = '特效记录异常，已恢复可用数据。下次保存时会将原文件备份为 vfx_state.*.bak。'
        return state

    def _save_state(self, **changes) -> None:
        updated = {**self.state, **changes}
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix('.tmp')
        try:
            tmp.write_text(json.dumps(updated, ensure_ascii=False, allow_nan=False, indent=2), 'utf-8')
            # Opening the first preview saves recent history automatically.
            # Do not let that overwrite a partially recoverable user file.
            if self._backup_pending:
                backup = self.state_path.with_suffix(f'.{uuid.uuid4().hex}.bak')
                shutil.copyfile(self.state_path, backup)
                self._backup_pending = False
            tmp.replace(self.state_path)
        finally:
            tmp.unlink(missing_ok=True)
        self.state = updated
        self.state_warning = ''

    def reload(self, *, install_root: Path | None = None) -> dict:
        with self.lock:
            root = (Path(install_root).resolve() if install_root is not None
                    else self._explicit_root or resolve_vfx_library_root(self.data_dir))
            if not _is_vfx_library_dir(root):
                if install_root is not None:
                    raise ValueError('特效库激活失败，请检查安装目录。')
                self._clear_index(root)
                return self.stats

            raw = _read_catalog(root)
            effects_dir = root / 'effects'
            thumbs_dir = root / 'thumbs'

            effects = []
            by_name = {}
            by_id = {}
            group_counts: dict[str, int] = {}
            ready_count = 0
            thumb_count = 0

            for item in raw['effects']:
                en = str(item.get('effectName') or '').strip()
                if not en:
                    continue
                row = dict(item)
                # Older catalogs may omit metrics or store them as decimal strings.
                for key in ('duration', 'loadCost', 'memoryCost'):
                    if key in row:
                        row[key] = _catalog_metric(row[key])
                # A copied or partially installed catalog may describe files that are missing.
                row['effectName'] = en
                has_vfx = (effects_dir / f'{en}.vfx.json').is_file()
                icon_name = str(row.get('iconName') or f'UI_{en}')
                has_thumb = (thumbs_dir / f'{icon_name}.webp').is_file()
                row['hasVfx'] = has_vfx
                row['vfxUrl'] = f'/vfx-lib/effects/{en}.vfx.json' if has_vfx else None
                row['thumbUrl'] = f'/vfx-lib/thumbs/{icon_name}.webp' if has_thumb else None
                if has_vfx:
                    ready_count += 1
                if has_thumb:
                    thumb_count += 1
                sg = str(row.get('sourceGroup') or '其他特效')
                row['sourceGroup'] = sg
                group_counts[sg] = group_counts.get(sg, 0) + 1
                # Precompute lowercase search string
                row['_search'] = f"{row.get('id', '')} {row.get('name', '')} {en} {' '.join(row.get('tags') or [])} {sg}".lower()
                effects.append(row)
                by_name[en] = row
                if isinstance(row.get('id'), int):
                    by_id[row['id']] = row

            source_groups = [
                {'name': k, 'count': v}
                for k, v in sorted(group_counts.items(), key=lambda kv: (-kv[1], kv[0]))
            ]
            tex_dir = root / 'textures'
            mesh_dir = root / 'meshes'
            stats = {
                'totalEffects': len(effects),
                'readyEffects': ready_count,
                'thumbsCount': thumb_count,
                'texturesCount': len(list(tex_dir.glob('*.webp'))) if tex_dir.is_dir() else 0,
                'meshesCount': len(list(mesh_dir.glob('*.json'))) if mesh_dir.is_dir() else 0,
                'libraryRoot': str(root),
                'available': len(effects) > 0,
            }
            if install_root is not None and not ready_count:
                raise ValueError('特效库激活失败，安装目录中没有可播放的特效。')
            # Publish the new index and its metadata together only after the complete scan succeeds.
            self.tags = list(raw.get('tags') or [])
            self.schema = raw.get('schema', 'genshin-vfx-library/1')
            self.game_version = str(raw.get('gameVersion', '7.3'))
            self.generated_at = str(raw.get('generatedAt', ''))
            self.root = root
            self.effects = effects
            self.by_name = by_name
            self.by_id = by_id
            self.source_groups = source_groups
            self.stats = stats
            if install_root is not None:
                self._explicit_root = root
                if self._backup_pending:
                    # The newly installed catalog can resolve legacy queue
                    # entries that had only a name when the app started.
                    self._backup_pending = False
                    self.state_warning = ''
                    self.state = self._load_state()
            return self.stats

    def _public_item(self, row: dict, fav_set: set[str]) -> dict:
        out = {k: v for k, v in row.items() if not k.startswith('_')}
        out['favorite'] = row['effectName'] in fav_set
        return out

    def search(
        self,
        q: str = '',
        tag_ids: list[int] | None = None,
        tag_names: list[str] | None = None,
        tag_mode: str = 'all',  # all | any
        source_group: str = '',
        loop_mode: str = 'all',  # all | loop | once
        ready_only: bool = False,
        fav_only: bool = False,
        recent_only: bool = False,
        max_load_cost: float | None = None,
        sort: str = 'ready_id',  # ready_id | id | name | duration | loadCost | loadCostAsc
        offset: int = 0,
        limit: int = 80,
    ) -> dict:
        with self.lock:
            fav_set = set(self.state['favorites'])
            recent_rank = {name: i for i, name in enumerate(self.state['recent'])}
            tokens = [t for t in q.strip().lower().split() if t]
            req_tags = set(tag_ids or [])
            if tag_names:
                name_to_id = {str(t.get('name', '')).strip().lower(): int(t['id']) for t in self.tags if 'id' in t}
                for tn in tag_names:
                    tid = name_to_id.get(str(tn).strip().lower())
                    if tid is not None:
                        req_tags.add(tid)
                    else:
                        # Unknown tag name yields empty intersection in AND mode
                        if tag_mode != 'any':
                            req_tags.add(-1)

            matched = []
            for row in self.effects:
                if ready_only and not row['hasVfx']:
                    continue
                if fav_only and row['effectName'] not in fav_set:
                    continue
                if recent_only and row['effectName'] not in recent_rank:
                    continue
                if source_group and row.get('sourceGroup') != source_group:
                    continue
                if loop_mode == 'loop' and not row.get('isLoop'):
                    continue
                if loop_mode == 'once' and row.get('isLoop'):
                    continue
                if max_load_cost is not None:
                    lc = row.get('loadCost')
                    if lc is None or lc > max_load_cost:
                        continue
                if req_tags:
                    row_tags = set(row.get('tagIds') or [])
                    if tag_mode == 'any':
                        if not (req_tags & row_tags):
                            continue
                    elif not req_tags.issubset(row_tags):
                        continue
                if tokens:
                    hay = row['_search']
                    if not all(tok in hay for tok in tokens):
                        continue
                matched.append(row)

            if recent_only and sort == 'ready_id':
                matched.sort(key=lambda r: recent_rank.get(r['effectName'], 999999))
            elif sort == 'id':
                matched.sort(key=lambda r: r.get('id', 0))
            elif sort == 'name':
                matched.sort(key=lambda r: (r.get('name', ''), r.get('id', 0)))
            elif sort == 'duration':
                matched.sort(key=lambda r: (0 if r.get('isLoop') else 1, -(r.get('duration') or 0), r.get('id', 0)))
            elif sort == 'loadCost':
                matched.sort(key=lambda r: (-(r.get('loadCost') or 0), r.get('id', 0)))
            elif sort == 'loadCostAsc':
                matched.sort(key=lambda r: (1 if r.get('loadCost') is None else 0, r.get('loadCost') or 0, r.get('id', 0)))
            else:
                # Prioritize real-time playable VFX first, then exact ID order
                matched.sort(key=lambda r: (0 if r['hasVfx'] else 1, r.get('id', 0)))

            total = len(matched)
            off = max(0, int(offset))
            lim = max(1, min(5000, int(limit)))
            page = [self._public_item(r, fav_set) for r in matched[off:off + lim]]
            return {'total': total, 'offset': off, 'limit': lim, 'items': page}

    def inspect(self, idents: list, include_thumbnails: bool = False) -> dict:
        with self.lock:
            fav_set = set(self.state['favorites'])
            items, missing, thumbs = [], [], []
            for ident in idents:
                row = None
                if isinstance(ident, int) and not isinstance(ident, bool):
                    row = self.by_id.get(ident)
                elif isinstance(ident, str):
                    s = ident.strip().lstrip('#')
                    if s.isdecimal():
                        row = self.by_id.get(int(s))
                    if row is None:
                        row = self.by_name.get(s)
                if not row:
                    missing.append(ident)
                    continue
                pub = self._public_item(row, fav_set)
                items.append(pub)
                if include_thumbnails and len(thumbs) < 6 and row.get('thumbUrl'):
                    icon_name = str(row.get('iconName') or f"UI_{row['effectName']}")
                    try:
                        p = self.resolve_asset_file('thumbs', f'{icon_name}.webp')
                        thumbs.append({
                            'id': row.get('id'),
                            'effectName': row['effectName'],
                            'name': row.get('name', ''),
                            'webp': base64.b64encode(p.read_bytes()).decode('ascii'),
                        })
                    except OSError:
                        pass
            out = {'items': items, 'missing': missing, 'available': bool(self.stats.get('available'))}
            if thumbs:
                out['thumbnails'] = thumbs
            return out

    def queue_summary(self) -> dict:
        with self.lock:
            total_load = 0.0
            total_mem = 0.0
            rows = []
            for item in self.state['queue']:
                meta = self.by_name.get(item['effectName']) or self.by_id.get(item['id'])
                lc = meta.get('loadCost') if meta else None
                mc = meta.get('memoryCost') if meta else None
                if lc is not None:
                    total_load += lc
                if mc is not None:
                    total_mem += mc
                rows.append({
                    **item,
                    'loadCost': lc,
                    'memoryCost': mc,
                    'isLoop': meta.get('isLoop') if meta else None,
                    'duration': meta.get('duration') if meta else None,
                })
            return {
                'count': len(rows),
                'totalLoadCost': round(total_load, 2),
                'totalMemoryCost': round(total_mem, 2),
                'queue': rows,
            }

    def set_favorite(self, effect_name: str, favorite: bool) -> list[str]:
        with self.lock:
            favs = [x for x in self.state['favorites'] if x != effect_name]
            if favorite:
                favs.insert(0, effect_name)
            self._save_state(favorites=favs)
            return list(favs)

    def push_recent(self, effect_name: str) -> list[str]:
        with self.lock:
            rec = [x for x in self.state['recent'] if x != effect_name]
            rec.insert(0, effect_name)
            self._save_state(recent=rec[:40])
            return list(self.state['recent'])

    def set_queue(self, items: list[dict]) -> list[dict]:
        with self.lock:
            if not isinstance(items, list) or len(items) > MAX_QUEUE_ITEMS:
                raise ValueError(tr(f'特效队列必须为列表，最多 {MAX_QUEUE_ITEMS} 项', f'VFX queue must be a list of at most {MAX_QUEUE_ITEMS} items'))
            cleaned = []
            uids = set()
            for it in items:
                en = it.get('effectName') if isinstance(it, dict) else None
                en = en.strip() if isinstance(en, str) else ''
                if not en:
                    raise ValueError(tr('特效队列条目缺少 effectName', 'VFX queue entry is missing effectName'))
                uid = str(it.get('uid') or f'{en}_{len(cleaned)}')
                if uid in uids:
                    raise ValueError(tr('特效队列条目标识重复', 'Duplicate VFX queue entry UID'))
                uids.add(uid)
                cleaned.append({'uid': uid, **normalize_vfx_item(it, self.by_name.get(en))})
            self._save_state(queue=cleaned)
            return list(cleaned)

    def resolve_asset_file(self, subdir: str, filename: str) -> Path:
        if subdir not in ('effects', 'textures', 'meshes', 'thumbs'):
            raise FileNotFoundError(tr('不支持的资源目录', 'Unsupported asset directory'))
        if not filename or not SAFE_NAME_RE.fullmatch(filename) or '..' in filename:
            raise FileNotFoundError(tr('无效的文件名', 'Invalid filename'))
        base = (self.root / subdir).resolve()
        target = (base / filename).resolve()
        if not target.is_relative_to(base) or not target.is_file():
            raise FileNotFoundError(tr(f'资源不存在: {subdir}/{filename}', f'Asset not found: {subdir}/{filename}'))
        return target
