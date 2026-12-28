import type { Vec4, VfxGradient, VfxMinMaxCurve, VfxMinMaxGradient } from './types'

export function evalCurve(keys: number[][] | undefined | null, t: number, fallback = 1): number {
  if (!keys || keys.length === 0) return fallback
  if (keys.length === 1) return keys[0][1]
  if (t <= keys[0][0]) return keys[0][1]
  const last = keys[keys.length - 1]
  if (t >= last[0]) return last[1]
  for (let i = 0; i < keys.length - 1; i++) {
    const k0 = keys[i]
    const k1 = keys[i + 1]
    if (t >= k0[0] && t <= k1[0]) {
      const dt = k1[0] - k0[0]
      if (dt <= 1e-6) return k0[1]
      const u = (t - k0[0]) / dt
      const u2 = u * u
      const u3 = u2 * u
      const h00 = 2 * u3 - 3 * u2 + 1
      const h10 = u3 - 2 * u2 + u
      const h01 = -2 * u3 + 3 * u2
      const h11 = u3 - u2
      const m0 = Number.isFinite(k0[3]) ? k0[3] * dt : 0
      const m1 = Number.isFinite(k1[2]) ? k1[2] * dt : 0
      const v = h00 * k0[1] + h10 * m0 + h01 * k1[1] + h11 * m1
      return Number.isFinite(v) ? v : k0[1] + (k1[1] - k0[1]) * u
    }
  }
  return last[1]
}

export function evalMinMaxCurve(
  curve: VfxMinMaxCurve | undefined | null,
  t: number,
  rand = 0.5,
  fallback = 0,
): number {
  if (!curve) return fallback
  const scalar = Number.isFinite(curve.scalar) ? curve.scalar : fallback
  const minScalar = Number.isFinite(curve.minScalar) ? curve.minScalar! : scalar
  switch (curve.state) {
    case 0: // Constant
      return scalar
    case 1: // Curve
      return scalar * evalCurve(curve.maxCurve, t, 1)
    case 2: { // TwoCurves
      const hi = scalar * evalCurve(curve.maxCurve, t, 1)
      const lo = minScalar * evalCurve(curve.minCurve, t, 1)
      return lo + (hi - lo) * rand
    }
    case 3: // TwoConstants
      return minScalar + (scalar - minScalar) * rand
    default:
      return scalar
  }
}

export function evalGradient(g: VfxGradient | undefined | null, t: number, out: Vec4 = [1, 1, 1, 1]): Vec4 {
  if (!g) {
    out[0] = out[1] = out[2] = out[3] = 1
    return out
  }
  const ct = Math.max(0, Math.min(1, t))
  const cks = g.colorKeys
  if (!cks || cks.length === 0) {
    out[0] = out[1] = out[2] = 1
  } else if (cks.length === 1 || ct <= cks[0][0]) {
    out[0] = cks[0][1]
    out[1] = cks[0][2]
    out[2] = cks[0][3]
  } else if (ct >= cks[cks.length - 1][0]) {
    const last = cks[cks.length - 1]
    out[0] = last[1]
    out[1] = last[2]
    out[2] = last[3]
  } else {
    for (let i = 0; i < cks.length - 1; i++) {
      const a = cks[i]
      const b = cks[i + 1]
      if (ct >= a[0] && ct <= b[0]) {
        const f = g.mode === 1 ? 0 : (ct - a[0]) / Math.max(1e-6, b[0] - a[0])
        out[0] = a[1] + (b[1] - a[1]) * f
        out[1] = a[2] + (b[2] - a[2]) * f
        out[2] = a[3] + (b[3] - a[3]) * f
        break
      }
    }
  }

  const aks = g.alphaKeys
  if (!aks || aks.length === 0) {
    out[3] = 1
  } else if (aks.length === 1 || ct <= aks[0][0]) {
    out[3] = aks[0][1]
  } else if (ct >= aks[aks.length - 1][0]) {
    out[3] = aks[aks.length - 1][1]
  } else {
    for (let i = 0; i < aks.length - 1; i++) {
      const a = aks[i]
      const b = aks[i + 1]
      if (ct >= a[0] && ct <= b[0]) {
        const f = g.mode === 1 ? 0 : (ct - a[0]) / Math.max(1e-6, b[0] - a[0])
        out[3] = a[1] + (b[1] - a[1]) * f
        break
      }
    }
  }
  return out
}

const _tmpA: Vec4 = [1, 1, 1, 1]
const _tmpB: Vec4 = [1, 1, 1, 1]

export function evalMinMaxGradient(
  g: VfxMinMaxGradient | undefined | null,
  t: number,
  rand = 0.5,
  out: Vec4 = [1, 1, 1, 1],
): Vec4 {
  if (!g) {
    out[0] = out[1] = out[2] = out[3] = 1
    return out
  }
  switch (g.state) {
    case 0: { // Single Color
      const c = g.maxColor || [1, 1, 1, 1]
      out[0] = c[0]; out[1] = c[1]; out[2] = c[2]; out[3] = c[3]
      return out
    }
    case 1: // Gradient
      return evalGradient(g.maxGradient, t, out)
    case 2: { // TwoColors
      const lo = g.minColor || [1, 1, 1, 1]
      const hi = g.maxColor || [1, 1, 1, 1]
      out[0] = lo[0] + (hi[0] - lo[0]) * rand
      out[1] = lo[1] + (hi[1] - lo[1]) * rand
      out[2] = lo[2] + (hi[2] - lo[2]) * rand
      out[3] = lo[3] + (hi[3] - lo[3]) * rand
      return out
    }
    case 3: { // TwoGradients
      evalGradient(g.minGradient, t, _tmpA)
      evalGradient(g.maxGradient, t, _tmpB)
      out[0] = _tmpA[0] + (_tmpB[0] - _tmpA[0]) * rand
      out[1] = _tmpA[1] + (_tmpB[1] - _tmpA[1]) * rand
      out[2] = _tmpA[2] + (_tmpB[2] - _tmpA[2]) * rand
      out[3] = _tmpA[3] + (_tmpB[3] - _tmpA[3]) * rand
      return out
    }
    case 4: // RandomColor from gradient
      return evalGradient(g.maxGradient, rand, out)
    default:
      out[0] = out[1] = out[2] = out[3] = 1
      return out
  }
}
