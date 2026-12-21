"""Deterministic vectorised 3D noise fields for the boulder build (numpy only).

Every field is seeded explicitly and derived from integer lattice hashing, so
the same inputs give the same vertices on any numpy build. Coordinates are in
metres (or cell units for Voronoi); all functions take an (N, 3) float array.
"""
import numpy as np

_U64 = np.uint64
_S1 = _U64(0x9E3779B97F4A7C15)
_M1 = _U64(0xBF58476D1CE4E5B9)
_M2 = _U64(0x94D049BB133111EB)
_LATTICE_OFFSET = 1 << 20  # keeps negative lattice coordinates non-negative for uint64 casting
_TWO_NEG53 = 1.0 / 9007199254740992.0


def _mix(h):
    with np.errstate(over="ignore"):
        h = (h ^ (h >> _U64(30))) * _M1
        h = (h ^ (h >> _U64(27))) * _M2
    return h ^ (h >> _U64(31))


def _cell_hash(ix, iy, iz, seed):
    """SplitMix64-style hash of an integer lattice cell."""
    with np.errstate(over="ignore"):
        x = (ix + _LATTICE_OFFSET).astype(_U64)
        y = (iy + _LATTICE_OFFSET).astype(_U64)
        z = (iz + _LATTICE_OFFSET).astype(_U64)
        h = _mix(x * _S1 ^ _mix(y * _S1 ^ _mix(z * _S1 ^ _U64(seed & 0xFFFFFFFF))))
    return h


def _unit(h, salt):
    """Uniform float64 in [0, 1) from a uint64 hash."""
    return (_mix(h ^ _U64(salt & 0xFFFFFFFF)) >> _U64(11)).astype(np.float64) * _TWO_NEG53


def _gradient(h, salt):
    """Pseudo-random 3D gradient of length ~1 from a uint64 hash (two uniforms + sign)."""
    az = _unit(h, salt) * (2.0 * np.pi)
    z = _unit(h, salt + 101) * 2.0 - 1.0
    r = np.sqrt(np.maximum(0.0, 1.0 - z * z))
    return np.stack([r * np.cos(az), r * np.sin(az), z], axis=1)


def gradient_noise(p, seed):
    """Improved Perlin 3D gradient noise, output roughly in [-0.75, 0.75]."""
    p = np.asarray(p, dtype=np.float64)
    i = np.floor(p).astype(np.int64)
    f = p - i
    u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0)
    out = np.zeros(len(p), dtype=np.float64)
    for dx in (0, 1):
        wx = u[:, 0] if dx else 1.0 - u[:, 0]
        for dy in (0, 1):
            wy = u[:, 1] if dy else 1.0 - u[:, 1]
            for dz in (0, 1):
                wz = u[:, 2] if dz else 1.0 - u[:, 2]
                h = _cell_hash(i[:, 0] + dx, i[:, 1] + dy, i[:, 2] + dz, seed)
                g = _gradient(h, seed)
                d = np.stack([f[:, 0] - dx, f[:, 1] - dy, f[:, 2] - dz], axis=1)
                out += wx * wy * wz * np.einsum("ij,ij->i", g, d)
    return out


def fbm(p, seed, octaves=4, lacunarity=2.03, gain=0.5):
    """Fractal Brownian motion of gradient noise; each octave gets its own seed and shift."""
    p = np.asarray(p, dtype=np.float64)
    total = np.zeros(len(p), dtype=np.float64)
    amp, norm, freq = 1.0, 0.0, 1.0
    for k in range(octaves):
        shift = np.array([17.31, -9.77, 23.41]) * (k + 1) + 3.7 * k * k
        total += amp * gradient_noise(p * freq + shift, seed + 7919 * (k + 1))
        norm += amp
        amp *= gain
        freq *= lacunarity
    return total / norm


def ridged(p, seed, octaves=3, lacunarity=2.07, gain=0.5, sharpness=1.0):
    """Ridged multifractal built from |gradient noise| creases, normalised to roughly [-0.5, 1]."""
    p = np.asarray(p, dtype=np.float64)
    total = np.zeros(len(p), dtype=np.float64)
    amp, norm, freq = 1.0, 0.0, 1.0
    for k in range(octaves):
        shift = np.array([-11.13, 7.71, 5.29]) * (k + 1) - 2.3 * k
        n = gradient_noise(p * freq + shift, seed + 6151 * (k + 1))
        r = (1.0 - np.abs(n) * 2.0).clip(0.0, 1.0) ** sharpness  # creases where n crosses 0
        total += amp * (r - 0.5)
        norm += amp
        amp *= gain
        freq *= lacunarity
    return total / norm


def vector_noise(p, seed):
    """Three decorrelated gradient noises as an (N, 3) vector field, each component in ~[-0.75, 0.75]."""
    p = np.asarray(p, dtype=np.float64)
    return np.stack([gradient_noise(p, seed), gradient_noise(p, seed + 104729), gradient_noise(p, seed + 224737)], axis=1)


def voronoi(p, seed, jitter=1.0):
    """3D Worley/Voronoi on a jittered lattice.

    Returns (F1, F2, cell_hash, to_feature) where distances are in input units
    and to_feature = p - nearest feature point.
    """
    p = np.asarray(p, dtype=np.float64)
    c = np.floor(p).astype(np.int64)
    n = len(p)
    f1 = np.full(n, np.inf)
    f2 = np.full(n, np.inf)
    cell = np.zeros(n, dtype=_U64)
    to_feature = np.zeros((n, 3), dtype=np.float64)
    for ox in (-1, 0, 1):
        for oy in (-1, 0, 1):
            for oz in (-1, 0, 1):
                cx, cy, cz = c[:, 0] + ox, c[:, 1] + oy, c[:, 2] + oz
                h = _cell_hash(cx, cy, cz, seed)
                fx = cx + 0.5 + (_unit(h, 11) - 0.5) * jitter
                fy = cy + 0.5 + (_unit(h, 23) - 0.5) * jitter
                fz = cz + 0.5 + (_unit(h, 37) - 0.5) * jitter
                dx, dy, dz = p[:, 0] - fx, p[:, 1] - fy, p[:, 2] - fz
                d2 = dx * dx + dy * dy + dz * dz
                closer = d2 < f1
                f2 = np.where(closer, f1, np.minimum(f2, d2))
                f1 = np.where(closer, d2, f1)
                cell = np.where(closer, h, cell)
                to_feature[:, 0] = np.where(closer, dx, to_feature[:, 0])
                to_feature[:, 1] = np.where(closer, dy, to_feature[:, 1])
                to_feature[:, 2] = np.where(closer, dz, to_feature[:, 2])
    return np.sqrt(f1), np.sqrt(f2), cell, to_feature


def cell_uniform(cell_hash, salt):
    """Uniform float in [0, 1) for each Voronoi cell hash."""
    return _unit(cell_hash, salt)


def smoothstep(edge0, edge1, x):
    """Hermite smoothstep that also accepts descending edges (edge0 > edge1)."""
    t = ((x - edge0) / (edge1 - edge0)).clip(0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)
