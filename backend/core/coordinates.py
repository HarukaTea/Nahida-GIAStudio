"""Editor (Rz @ Ry @ Rx) <-> GIA (Ry @ Rx @ Rz), in degrees."""
import copy
import math
import struct

from .math3d import add, affine, mm, mv, rotation


def _basis_signs(template_id):
    # Extracted GLBs mirror X locally. The Three.js 3/5-sided primitives
    # also point the opposite way: mirror X times a local half-turn about Y
    # is mirror Z. The world frame (no template) always mirrors X.
    return (1, 1, -1) if template_id in (10009004, 10009005, 10009006, 10009007) else (-1, 1, 1)


def reflected_affine(transform, template_id=None, *, parent_template_id=None):
    """Change basis in either direction for a world or parent-local transform."""
    matrix, position = transform
    # The host basis at the right of its matrix must cancel the basis on
    # the left of the attachment's matrix when the two are composed.
    parent = _basis_signs(parent_template_id)
    local = _basis_signs(template_id)
    return ([[parent[i] * matrix[i][j] * local[j] for j in range(3)] for i in range(3)],
            [parent[i] * position[i] for i in range(3)])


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


def native_object(obj, *, parent_template_id=None):
    result = copy.deepcopy(obj)
    r = rotation(obj.get('rotation', (0, 0, 0)))
    tid = obj.get('template_id')
    native, result['position'] = reflected_affine((r, obj['position']), tid, parent_template_id=parent_template_id)
    result['rotation'] = _native_euler(native)
    if obj.get('decorations'):
        result['decorations'] = [native_object(dec, parent_template_id=tid) for dec in obj['decorations']]
    return result


def check_affine_match(decoded, wanted, *, expected_editor, parent_template_id=None, native_parent=None):
    """Validate the decoded transform and report its actual maximum component error."""
    target_m, target_p = affine(wanted) if expected_editor else native_affine(wanted)
    target = target_p + sum(target_m, [])

    def compare(node):
        actual = native_affine(node, native_parent)
        if expected_editor:
            actual = reflected_affine(actual, wanted['template_id'], parent_template_id=parent_template_id)
        values = actual[1] + sum(actual[0], [])
        errors = [abs(a - b) for a, b in zip(values, target)]
        return max(errors), all(e <= max(.0002, abs(b) * .000002) for e, b in zip(errors, target))

    error, matches = compare(decoded)
    if matches:
        return error

    # At large scales float32 angle rounding can move a near-zero matrix entry
    # outside tolerance. Only retry with full precision if the stored angles
    # match exactly. Keep the decoded position, scale and parent in both checks.
    angles = wanted.get('rotation', (0, 0, 0))
    if expected_editor:
        r, _ = reflected_affine((rotation(angles), target_p), wanted['template_id'],
                                parent_template_id=parent_template_id)
        angles = _native_euler(r)
    stored = struct.unpack('<3f', struct.pack('<3f', *angles))
    if tuple(decoded['rotation']) != stored or not compare({**decoded, 'rotation': angles})[1]:
        raise ValueError('GIA 世界变换或坐标转换回读不一致')
    return error
