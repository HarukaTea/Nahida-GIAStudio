"""Conservative, opt-in relief for overlapping faces of GIA primitives."""
import math
import struct
from collections import defaultdict

from .appearance import normalize_color_spec, normalize_finish_spec, normalize_material_spec
from .coordinates import native_affine, native_object, reflected_affine
from .math3d import add, affine, mv

STEP = .01
PLANE_EPS = .0005
BOX = 10009001
SIDES = {10009004: 3, 10009005: 5, 10009006: 3, 10009007: 5}


def dot(a, b):
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


def sub(a, b):
    return (a[0]-b[0], a[1]-b[1], a[2]-b[2])


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def _float3(values):
    return struct.unpack('<3f', struct.pack('<3f', *values))


def _stored_vector(values, legacy):
    if not legacy:
        return _float3(values)
    # The legacy writer divides by the original wrapper scale. Both the
    # wrapper and its child are then stored separately as float32.
    parent = struct.unpack('<f', struct.pack('<f', .01))[0]
    return [parent*x for x in _float3(v/.01 for v in values)]


def _stored_transform(obj, legacy):
    # Round in GIA space, then return to the axes used by the editor.
    tid = obj['template_id']
    native = native_object(dict(template_id=tid, position=obj['position'], rotation=obj['rotation']))
    native['rotation'] = _float3(native['rotation'])
    native['position'] = _stored_vector(native['position'], legacy)
    native['scale'] = _stored_vector(obj['scale'], legacy)
    return reflected_affine(native_affine(native), tid)


def solid(tid, transform, snapped=False):
    # Same local vertices as modelLibrary.ts.
    if tid == BOX:
        ring = [(-.5, -.5), (.5, -.5), (.5, .5), (-.5, .5)]
    else:
        n = SIDES[tid]
        ring = [(.5*math.sin(math.tau*i/n), .5*math.cos(math.tau*i/n)) for i in range(n)]
    m, p = transform
    if snapped:
        p = [round(x, 2) for x in p]
    bottom, top = [[add(p, mv(m, (x, y, z))) for x, z in ring] for y in (-.5, .5)]
    polygons = [bottom]
    if tid in (10009006, 10009007):
        tip = add(p, mv(m, (0, .5, 0)))
        polygons += [[bottom[i-1], bottom[i], tip] for i in range(len(ring))]
    else:
        polygons.append(top)
        polygons += [[bottom[i-1], bottom[i], top[i], top[i-1]] for i in range(len(ring))]
    faces = []
    for pts in polygons:
        normal = cross(sub(pts[1], pts[0]), sub(pts[2], pts[0]))
        length = math.copysign(math.hypot(*normal), dot(normal, sub(pts[0], p)))
        normal = tuple(x/length for x in normal)
        faces.append((normal, dot(normal, pts[0]), pts))
    return faces


def overlap(pts, faces, skip):
    """Clip a convex face against the other solid. Edge contact has zero area."""
    for k, (n, h, _) in enumerate(faces):
        if k == skip:
            continue
        out = []
        a = pts[-1]
        da = dot(n, a) - h
        for b in pts:
            db = dot(n, b) - h
            if (da > 0) != (db > 0):
                t = da/(da-db)
                out.append(tuple(x+t*(y-x) for x, y in zip(a, b)))
            if db <= 0:
                out.append(b)
            a, da = b, db
        if len(out) < 3:
            return None
        pts = out
    area = sum(math.hypot(*cross(sub(a, pts[0]), sub(b, pts[0])))
               for a, b in zip(pts[1:], pts[2:])) / 2
    if area > 1e-5:
        return tuple(sum(axis)/len(pts) for axis in zip(*pts))


def contacts(i, j, solids):
    for a, (n, h, pts) in enumerate(solids[i]):
        for b, (other, _, corners) in enumerate(solids[j]):
            if dot(n, other) < .9999999 or any(abs(dot(n, p)-h) > PLANE_EPS for p in corners):
                continue
            center = overlap(pts, solids[j], b)
            if center:
                yield (i, a, j, b), center


def crosses_layer(old, new, neighbor, shared=()):
    """A candidate can leap over a thinner detail without ending coplanar."""
    for a, ((n, start, _), (_, end, pts)) in enumerate(zip(old, new)):
        if abs(end-start) < PLANE_EPS:
            continue
        for b, (other, _, corners) in enumerate(neighbor):
            if (a, b) in shared or dot(n, other) < .9999999:
                continue
            height = dot(n, corners[0])
            if abs(height-start) <= PLANE_EPS or (height-start)*(height-end) >= 0:
                continue
            projected = [add(p, [v*(height-end) for v in n]) for p in pts]
            if overlap(projected, neighbor, b):
                return True
    return False


def inside(point, faces):
    return all(dot(n, point) <= h + 1e-5 for n, h, _ in faces)


def neighbors(solids):
    # Sweep on the widest world axis. Include both possible adjustment margins.
    bounds = {i: [(min(ax), max(ax)) for ax in zip(*(p for _, _, face in faces for p in face))]
              for i, faces in solids.items()}
    nearby = defaultdict(set)
    if not bounds:
        return nearby
    axis = max(range(3), key=lambda k: max(b[k][1] for b in bounds.values()) -
                                      min(b[k][0] for b in bounds.values()))
    active = []
    count = 0
    margin = 7*STEP  # 0.02 shift, 0.01 expansion and rounding on both sides
    for i in sorted(bounds, key=lambda j: bounds[j][axis][0]):
        active = [j for j in active if bounds[j][axis][1]+margin >= bounds[i][axis][0]]
        for j in active:
            if all(lo <= end+margin and start <= hi+margin
                   for (lo, hi), (start, end) in zip(bounds[i], bounds[j])):
                count += 1
                if count > 100000:
                    raise ValueError('重叠基元过密，请单独导出拼模或取消勾选防闪烁。')
                nearby[i].add(j)
                nearby[j].add(i)
        active.append(i)
    return nearby


def _surface(obj):
    # Match the values actually written by the static encoder. The final flag
    # in each channel only controls inheritance by attached decorations.
    channels = normalize_color_spec(obj), normalize_material_spec(obj), normalize_finish_spec(obj)
    return tuple(spec[:-1] if spec else None for spec in channels)


def optimize(objects, *, legacy_decorations=False):
    """Only replace records in the flattened export list, never project nodes."""
    solids, snapped = {}, {}
    for i, obj in enumerate(objects):
        tid = obj['template_id']
        if (tid != BOX and tid not in SIDES) or not obj.get('model_visible', True):
            continue
        if obj.get('color', {}).get('opacity', 100) != 100:
            continue
        transform = _stored_transform(obj, legacy_decorations)
        solids[i] = solid(tid, transform)
        snapped[i] = solid(tid, transform, True)
    nearby = neighbors(solids)
    surfaces = {i: objects[i].get('color') if legacy_decorations else _surface(objects[i])
                for i in solids}

    def pairs(i, j, geometry=solids):
        if surfaces[i] != surfaces[j]:
            yield from contacts(min(i, j), max(i, j), geometry)

    def scan(geometry):
        return dict(hit for i in geometry for j in sorted(nearby[i]) if i < j
                    for hit in pairs(i, j, geometry))

    def hidden(key, center, geometry):
        i, a, j, b = key
        probe = add(center, [v*.001 for v in geometry[i][a][0]])
        return any(inside(probe, geometry[k]) for k in nearby[i] if k != j)

    def risks(geometry):
        hits = scan(geometry)
        exposed = {key for key, center in hits.items() if not hidden(key, center, geometry)}
        return len(hits), exposed

    before, exposed = risks(solids)
    grid_before, grid_exposed = risks(snapped)
    initial = objects[:]

    def cap(k, face):
        tid = objects[k]['template_id']
        return tid == BOX or (face < 2 and tid in (10009004, 10009005))

    # Separate stacked end caps first, so side offsets can be checked against
    # the final layer thicknesses.
    for key in sorted(exposed, key=lambda key: (not cap(key[0], key[1]), key)):
        i, a, j, b = key
        center = dict(pairs(i, j)).get(key)
        if center is None:
            continue
        n, h, _ = solids[i][a]
        # Recess the narrow trim into its backing. Moving large panels apart
        # breaks their shared seams and can introduce new coplanar end caps.
        depth = {k: h-min(dot(n, v) for _, _, face in solids[k] for v in face) for k in (i, j)}
        k, backing = sorted((i, j), key=depth.get)
        candidates = []
        if cap(i, a) and cap(j, b):
            # A flush decal would disappear if pushed inside a larger face.
            if depth[k] >= depth[backing]*.9:
                if abs(h-solids[j][b][1]) < 1e-5:
                    continue
                k = i if h > solids[j][b][1] else j
            obj = objects[k]
            if obj['scale'] != initial[k]['scale']:
                continue
            axes = list(zip(*affine(obj)[0]))
            axis = max(range(3), key=lambda u: abs(dot(n, axes[u]))/obj['scale'][u])
            scale = list(obj['scale'])
            scale[axis] += 2*STEP
            if scale[axis] > 10000:
                continue
            candidates.append(dict(obj, scale=scale))
        elif not cap(i, a) and not cap(j, b) and all(
                objects[t]['template_id'] in (10009004, 10009005) for t in (i, j)):
            if depth[k] >= depth[backing]*.75:
                k, backing = sorted((i, j), key=lambda t: math.prod(objects[t]['scale']))
                if math.prod(objects[k]['scale']) >= .9*math.prod(objects[backing]['scale']):
                    continue
            obj = objects[k]
            if obj['position'] != initial[k]['position']:
                continue
            # The underlying panel must also support the old footprint. Probe
            # corners and edge midpoints halfway between the two prism caps.
            ring = [tuple((u+v)/2 for u, v in zip(x, y))
                    for x, y in zip(solids[k][0][2], solids[k][1][2])]
            probes = ring + [tuple((u+v)/2 for u, v in zip(x, ring[l-1])) for l, x in enumerate(ring)]
            if not all(any(inside(p, solids[t]) for t in nearby[k]
                           if surfaces[t] != surfaces[k]) for p in probes):
                continue
            offsets = [[-round(steps*x)*STEP for x in n] for steps in (2, 1)]
            offsets.append([-math.copysign(STEP, x) if abs(x) > .01 else 0 for x in n])
            origin = _stored_vector(obj['position'], legacy_decorations)
            for delta in offsets:
                position = add(obj['position'], delta)
                actual = sub(_stored_vector(position, legacy_decorations), origin)
                # Far from the origin one representable step can exceed the
                # entire adjustment budget, or swallow the proposed shift.
                if not any(actual) or max(map(abs, actual)) > 2*STEP + PLANE_EPS:
                    continue
                if max(map(abs, position)) <= 1_000_000 and any(
                        inside(add(center, actual), solids[t]) for t in nearby[k]):
                    candidates.append(dict(obj, position=position))
        # Keep decorated hosts in the scan. Changing the host transform would
        # also change the world transforms of its local decorations.
        if not candidates or objects[k].get('decorations'):
            continue
        existing = {hit for t in nearby[k] for hit, _ in pairs(k, t)}
        # Rounding can move a flush trim slightly in front of its own backing.
        # Insetting it across that same face is intentional.
        shared = defaultdict(set)
        for u, f, v, g in existing:
            if u == k:
                shared[v].add((f, g))
            else:
                shared[u].add((g, f))
        grid_hits = {hit for t in nearby[k] for hit, _ in pairs(k, t, snapped)}
        original, grid_original = solids[k], snapped[k]
        for candidate in candidates:
            transform = _stored_transform(candidate, legacy_decorations)
            solids[k] = solid(candidate['template_id'], transform)
            trial = {hit for t in nearby[k] for hit, _ in pairs(k, t)}
            if key in trial or not trial < existing:
                continue
            if any(crosses_layer(original, solids[k], solids[t]) for t in nearby[k]
                   if surfaces[k] != surfaces[t]):
                continue
            # The editor may quantize positions. Simulate it without rounding
            # away the actual GIA precision or snapping unrelated objects.
            snapped[k] = solid(candidate['template_id'], transform, True)
            grid_trial = {hit for t in nearby[k] for hit, _ in pairs(k, t, snapped)}
            if key in grid_trial or not grid_trial <= grid_hits:
                continue
            if any(crosses_layer(grid_original, snapped[k], snapped[t], shared.get(t, ())) for t in nearby[k]
                   if surfaces[k] != surfaces[t]):
                continue
            objects[k] = candidate
            break
        else:
            solids[k], snapped[k] = original, grid_original
    def reported_delta(new, old):
        actual = sub(_stored_vector(new, legacy_decorations), _stored_vector(old, legacy_decorations))
        return [round(x, 8) for x in actual]

    def summary(geometry, count, exposed_keys):
        after = scan(geometry)
        remaining = [dict(indices=[i+1, j+1], faces=[a+1, b+1],
                          covered=hidden((i, a, j, b), center, geometry))
                     for (i, a, j, b), center in after.items()]
        return dict(before=count, after=len(after), exposedBefore=len(exposed_keys),
                    exposedAfter=sum(not r['covered'] for r in remaining), remaining=remaining)

    changes = [dict(index=k+1, name=o['name'], offset=reported_delta(o['position'], old['position']),
                    scaleDelta=reported_delta(o['scale'], old['scale']))
               for k, (old, o) in enumerate(zip(initial, objects)) if old is not o]
    return dict(**summary(solids, before, exposed), adjusted=len(changes), step=STEP,
                changes=changes, grid=summary(snapped, grid_before, grid_exposed))
