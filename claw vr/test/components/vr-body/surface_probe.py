"""Oriented sightline diagnostics in game units, independent of a renderer.

A near-plane crossing, an exit through a back face and an unobserved
triangle are different outcomes. Never certify a whole body from one ray.
"""
import numpy as np


def complete_faces(faces, weights, available):
    """Every corner must have all of its positive influences observed."""
    weights = np.asarray(weights, dtype=float)
    available = np.asarray(available)
    faces = np.asarray(faces)
    if (weights.ndim != 2 or not np.isfinite(weights).all() or np.any(weights < 0)
            or available.shape != (weights.shape[1],) or available.dtype.kind != 'b'
            or faces.ndim != 2 or faces.shape[1] != 3 or faces.dtype.kind not in 'iu'
            or np.any(faces < 0) or np.any(faces >= len(weights))):
        raise ValueError('Invalid skin weight, availability or face table')
    supported = np.any(weights > 0, axis=1) & ~np.any(weights[:, ~available] > 0, axis=1)
    return supported[faces].all(axis=1)


def sightline(surface, origin, forward, near):
    """Return all signed line hits through a camera center in a single space.

    The direction is the normal to the near plane. Relative side assumes the
    source triangle winding points outwards. No assumption of a closed volume,
    transparency, frustum visibility or a synchronized eye image is made.
    """
    tri = np.asarray(surface, dtype=float)
    o, d = np.asarray(origin, dtype=float), np.asarray(forward, dtype=float)
    if (tri.ndim != 3 or tri.shape[1:] != (3, 3) or not np.isfinite(tri).all()
            or o.shape != (3,) or d.shape != (3,) or not np.isfinite([o, d]).all()
            or type(near) not in (int, float) or not 0 < near < np.inf):
        raise ValueError('Invalid camera or triangle data')
    length = np.linalg.norm(d)
    if not 0 < length < np.inf:
        raise ValueError('Invalid sight direction')
    d = d / length
    a, b, c = (tri - o).transpose(1, 0, 2)
    e, f = b - a, c - a
    normal = np.cross(e, f)
    area = np.linalg.norm(normal, axis=1)
    det = -(normal @ d)
    # Reject degenerate triangles and nearly parallel sightlines.
    idx = np.flatnonzero(np.abs(det) > 1e-9 * area)
    q = np.cross(-a[idx], e[idx])
    u = np.einsum('ij,ij->i', -a[idx], np.cross(d, f[idx])) / det[idx]
    v = (q @ d) / det[idx]
    ids = idx[(u >= 0) & (v >= 0) & (u + v <= 1)]
    hits = []
    for i in ids:
        signed = float(-a[i] @ normal[i] / area[i])
        depth = float(signed * area[i] / det[i])
        hits.append(dict(triangle=int(i), depthGu=depth, signedPlaneDistanceGu=signed,
                         side='back' if det[i] < 0 else 'front',
                         zone='behind' if depth < 0 else 'before-near' if depth < near else 'beyond-near'))
    return dict(triangleCount=len(tri), hits=sorted(hits, key=lambda item: item['depthGu']),
                renderedPixelsVerified=False, insideClosedBodyVerified=False)
