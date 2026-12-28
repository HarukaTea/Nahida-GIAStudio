"""Miliastra VFX library index, filtering, user favorites/queue, and asset resolution."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

from .branding import environment
from .workspace import bundle_root


SAFE_NAME_RE = re.compile(r'^[A-Za-z0-9_\-\.]+$')


def _is_vfx_library_dir(path: Path) -> bool:
    cat = path / 'catalog.json'
    if not cat.is_file():
        return False
    if (path / 'effects').is_dir():
        return True
    try:
        head = cat.read_text('utf-8-sig')[:512]
        return 'genshin-vfx-library' in head or '"effects"' in head
    except OSError:
        return False


def resolve_vfx_library_root(data_dir: Path | None = None) -> Path:
    env_root = environment('VFX_ROOT')
    if env_root:
        p = Path(env_root).expanduser().resolve()
        if p.is_dir():
            return p
    if data_dir:
        cfg = Path(data_dir) / 'config.local.json'
        if cfg.is_file():
            try:
                raw = json.loads(cfg.read_text('utf-8-sig'))
                if raw.get('vfxRoot'):
                    p = (cfg.parent / raw['vfxRoot']).resolve()
                    if p.is_dir():
                        return p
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
        self.root = self._explicit_root or resolve_vfx_library_root(self.data_dir)
        self.lock = threading.RLock()
        self.state_path = self.data_dir / 'vfx_state.json'
        self.schema = 'genshin-vfx-library/1'
        self.game_version = '7.3'
        self.generated_at = ''
        self.stats: dict = {}
        self.tags: list[dict] = []
        self.effects: list[dict] = []
        self.by_name: dict[str, dict] = {}
        self.by_id: dict[int, dict] = {}
        self.source_groups: list[dict] = []
        self.state = self._load_state()
        self.reload()

    def _load_state(self) -> dict:
        if self.state_path.is_file():
            try:
                d = json.loads(self.state_path.read_text('utf-8'))
                if isinstance(d, dict):
                    return {
                        'favorites': list(dict.fromkeys(d.get('favorites') or [])),
                        'recent': list(dict.fromkeys(d.get('recent') or []))[:40],
                        'queue': list(d.get('queue') or []),
                    }
            except Exception:
                pass
        return {'favorites': [], 'recent': [], 'queue': []}

    def _save_state(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=2), 'utf-8')
        tmp.replace(self.state_path)

    def reload(self) -> dict:
        with self.lock:
            self.root = self._explicit_root or resolve_vfx_library_root(self.data_dir)
            cat_path = self.root / 'catalog.json'
            if not _is_vfx_library_dir(self.root):
                self.effects = []
                self.by_name = {}
                self.by_id = {}
                self.tags = []
                self.source_groups = []
                self.stats = {
                    'totalEffects': 0,
                    'readyEffects': 0,
                    'thumbsCount': 0,
                    'texturesCount': 0,
                    'meshesCount': 0,
                    'libraryRoot': str(self.root),
                    'available': False,
                }
                return self.stats

            raw = json.loads(cat_path.read_text('utf-8-sig'))
            self.schema = raw.get('schema', 'genshin-vfx-library/1')
            self.game_version = str(raw.get('gameVersion', '7.3'))
            self.generated_at = str(raw.get('generatedAt', ''))
            self.tags = list(raw.get('tags') or [])
            effects_dir = self.root / 'effects'
            thumbs_dir = self.root / 'thumbs'

            effects = []
            by_name = {}
            by_id = {}
            group_counts: dict[str, int] = {}
            ready_count = 0
            thumb_count = 0

            for item in raw.get('effects') or []:
                en = str(item.get('effectName') or '').strip()
                if not en:
                    continue
                row = dict(item)
                # Live-check disk so newly unpacked effects appear immediately on reload
                has_vfx = bool(row.get('hasVfx')) or (effects_dir / f'{en}.vfx.json').is_file()
                icon_name = str(row.get('iconName') or f'UI_{en}')
                has_thumb = bool(row.get('thumbUrl')) or (thumbs_dir / f'{icon_name}.webp').is_file()
                row['hasVfx'] = has_vfx
                row['vfxUrl'] = f'/vfx-lib/effects/{en}.vfx.json' if has_vfx else None
                row['thumbUrl'] = f'/vfx-lib/thumbs/{icon_name}.webp' if has_thumb else None
                if has_vfx:
                    ready_count += 1
                if has_thumb:
                    thumb_count += 1
                sg = str(row.get('sourceGroup') or '其他特效')
                group_counts[sg] = group_counts.get(sg, 0) + 1
                # Precompute lowercase search string
                row['_search'] = f"{row.get('id', '')} {row.get('name', '')} {en} {' '.join(row.get('tags') or [])} {sg}".lower()
                effects.append(row)
                by_name[en] = row
                if isinstance(row.get('id'), int):
                    by_id[row['id']] = row

            self.effects = effects
            self.by_name = by_name
            self.by_id = by_id
            self.source_groups = [
                {'name': k, 'count': v}
                for k, v in sorted(group_counts.items(), key=lambda kv: (-kv[1], kv[0]))
            ]
            tex_dir = self.root / 'textures'
            mesh_dir = self.root / 'meshes'
            self.stats = {
                'totalEffects': len(effects),
                'readyEffects': ready_count,
                'thumbsCount': thumb_count,
                'texturesCount': len(list(tex_dir.glob('*.webp'))) if tex_dir.is_dir() else 0,
                'meshesCount': len(list(mesh_dir.glob('*.json'))) if mesh_dir.is_dir() else 0,
                'libraryRoot': str(self.root),
                'available': len(effects) > 0,
            }
            return self.stats

    def _public_item(self, row: dict, fav_set: set[str]) -> dict:
        out = {k: v for k, v in row.items() if not k.startswith('_')}
        out['favorite'] = row['effectName'] in fav_set
        return out

    def search(
        self,
        q: str = '',
        tag_ids: list[int] | None = None,
        source_group: str = '',
        loop_mode: str = 'all',  # all | loop | once
        ready_only: bool = False,
        fav_only: bool = False,
        sort: str = 'ready_id',  # ready_id | id | name | duration | loadCost
        offset: int = 0,
        limit: int = 80,
    ) -> dict:
        with self.lock:
            fav_set = set(self.state['favorites'])
            tokens = [t for t in q.strip().lower().split() if t]
            req_tags = set(tag_ids or [])

            matched = []
            for row in self.effects:
                if ready_only and not row['hasVfx']:
                    continue
                if fav_only and row['effectName'] not in fav_set:
                    continue
                if source_group and row.get('sourceGroup') != source_group:
                    continue
                if loop_mode == 'loop' and not row.get('isLoop'):
                    continue
                if loop_mode == 'once' and row.get('isLoop'):
                    continue
                if req_tags and not req_tags.issubset(set(row.get('tagIds') or [])):
                    continue
                if tokens:
                    hay = row['_search']
                    if not all(tok in hay for tok in tokens):
                        continue
                matched.append(row)

            if sort == 'id':
                matched.sort(key=lambda r: r.get('id', 0))
            elif sort == 'name':
                matched.sort(key=lambda r: (r.get('name', ''), r.get('id', 0)))
            elif sort == 'duration':
                matched.sort(key=lambda r: (0 if r.get('isLoop') else 1, -(r.get('duration') or 0), r.get('id', 0)))
            elif sort == 'loadCost':
                matched.sort(key=lambda r: (-(r.get('loadCost') or 0), r.get('id', 0)))
            else:
                # Prioritize real-time playable VFX first, then exact ID order
                matched.sort(key=lambda r: (0 if r['hasVfx'] else 1, r.get('id', 0)))

            total = len(matched)
            off = max(0, int(offset))
            lim = max(1, min(300, int(limit)))
            page = [self._public_item(r, fav_set) for r in matched[off:off + lim]]
            return {'total': total, 'offset': off, 'limit': lim, 'items': page}

    def set_favorite(self, effect_name: str, favorite: bool) -> list[str]:
        with self.lock:
            favs = [x for x in self.state['favorites'] if x != effect_name]
            if favorite:
                favs.insert(0, effect_name)
            self.state['favorites'] = favs
            self._save_state()
            return list(favs)

    def push_recent(self, effect_name: str) -> list[str]:
        with self.lock:
            rec = [x for x in self.state['recent'] if x != effect_name]
            rec.insert(0, effect_name)
            self.state['recent'] = rec[:40]
            self._save_state()
            return list(self.state['recent'])

    def set_queue(self, items: list[dict]) -> list[dict]:
        with self.lock:
            cleaned = []
            for it in (items or [])[:200]:
                en = str(it.get('effectName') or '').strip()
                if not en:
                    continue
                meta = self.by_name.get(en)
                cleaned.append({
                    'uid': str(it.get('uid') or f'{en}_{len(cleaned)}'),
                    'effectName': en,
                    'id': int(it.get('id') or (meta['id'] if meta else 0)),
                    'name': str(it.get('name') or (meta['name'] if meta else en)),
                    'position': [float(v) for v in (it.get('position') or [0, 0, 0])[:3]],
                    'rotation': [float(v) for v in (it.get('rotation') or [0, 0, 0])[:3]],
                    'scale': [max(0.01, float(v)) for v in (it.get('scale') or [1, 1, 1])[:3]],
                })
            self.state['queue'] = cleaned
            self._save_state()
            return list(cleaned)

    def resolve_asset_file(self, subdir: str, filename: str) -> Path:
        if subdir not in ('effects', 'textures', 'meshes', 'thumbs'):
            raise FileNotFoundError('不支持的资源目录')
        if not filename or not SAFE_NAME_RE.fullmatch(filename) or '..' in filename:
            raise FileNotFoundError('无效的文件名')
        base = (self.root / subdir).resolve()
        target = (base / filename).resolve()
        if not target.is_relative_to(base) or not target.is_file():
            raise FileNotFoundError(f'资源不存在: {subdir}/{filename}')
        return target
