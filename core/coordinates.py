"""Editor (Rz @ Ry @ Rx) <-> GIA (Ry @ Rx @ Rz), in degrees."""
import copy
import math

from .math3d import add, mm, mv, rotation


def reflected_affine(transform, template_id=None):
    """Change basis in either direction, after composing any parent transforms."""
    matrix, position = transform
    # Extracted GLBs mirror X locally. The Three.js 3/5-sided primitives
    # also point the opposite way: mirror X times a local half-turn about Y
    # is mirror Z. Only the mesh basis changes, never the child attachment.
    world = (-1, 1, 1)
    local = (1, 1, -1) if template_id in (10009004, 10009005, 10009006, 10009007) else world
    return ([[world[i] * matrix[i][j] * local[j] for j in range(3)] for i in range(3)],
            [-position[0], position[1], position[2]])


def native_affine(node, parent=None):
    """Decode GIA angles in Z, X, Y application order, in native space."""
    x, y, z = map(math.radians, node.get('rotation', (0, 0, 0)))
    cx, sx = math.cos(x), math.sin(x)
    cy, sy = math.cos(y), math.sin(y)
    cz, sz = math.cos(z), math.sin(z)
    r = [[cy*cz + sy*sx*sz, sy*sx*cz - cy*sz, sy*cx],
         [cx*sz, cx*cz, -sx],
         [cy*sx*sz - sy*cz, cy*sx*cz + sy*sz, cy*cx]]
    scale = node.get('scale', (1, 1, 1))
    m = [[r[i][j] * scale[j] for j in range(3)] for i in range(3)]
    p = list(node.get('position', (0, 0, 0)))
    if parent is None:
        return m, p
    return mm(parent[0], m), add(parent[1], mv(parent[0], p))


def _native_euler(r):
    cx = math.hypot(r[1][0], r[1][1])
    x = math.atan2(-r[1][2], cx)
    if cx > 1e-10:
        y = math.atan2(r[0][2], r[2][2])
        z = math.atan2(r[1][0], r[1][1])
    else:
        # At X = +/-90 degrees only one combination of Y and Z is observable.
        y, z = math.atan2(-r[2][0], r[0][0]), 0.0
    return [math.degrees(v) for v in (x, y, z)]


def native_object(obj):
    result = copy.deepcopy(obj)
    r = rotation(obj.get('rotation', (0, 0, 0)))
    native, result['position'] = reflected_affine((r, obj['position']), obj.get('template_id'))
    result['rotation'] = _native_euler(native)
    if obj.get('decorations'):
        result['decorations'] = [native_object(dec) for dec in obj['decorations']]
    return result
