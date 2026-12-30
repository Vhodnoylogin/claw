"""Reduce stationary headset windows to actor-relative camera measurements, in game units."""
from math import cos, degrees, dist, isfinite, radians, remainder, sin, tau
from statistics import median

BONES = {'chest': 'NPC Spine2 [Spn2]', 'neck': 'NPC Neck [Neck]', 'head': 'NPC Head [Head]'}


def measurement(row):
    """DevBench camera and NetImmerse XYZ are sequential. Never treat them as rendered eye positions."""
    first, origin, then, cam = row['start']
    last, final, now, end_cam = row['end']
    if (row['race'] != row['endRace'] or not first < last or not then < now or
            not dist(origin, final) <= .1 or not row['health']['current'] > 0):
        return None
    angle = radians(row['rot'])
    cameras = [cam, end_cam]
    previous = first
    values = {}
    for key, name in BONES.items():
        a, before, xyz, after, b = row['views']['third'][name]
        if not previous <= a < b <= last or len(xyz) != 3 or not all(map(isfinite, xyz)) or not any(xyz):
            return None
        previous = b
        cameras.extend((before, after))
        x, y, z = ((before[i] + after[i]) / 2 - xyz[i] for i in range(3))
        values[key + 'Forward'] = x * sin(angle) + y * cos(angle)
        values[key + 'Up'] = z
    if not all(len(c) == 5 and all(map(isfinite, c)) for c in cameras):
        return None
    if any(dist(c[:3], cam[:3]) > 1.25 for c in cameras):
        return None
    for axis, limit in ((3, 3.), (4, 2.)):
        delta = [degrees(remainder(c[axis] - cam[axis], tau)) for c in cameras]
        if max(delta) - min(delta) > limit:
            return None
    values.update(pitch=median(degrees(remainder(c[4], tau)) for c in cameras),
                  cameraHeight=median(c[2] for c in cameras) - origin[2], scale=row['scale'])
    return values if all(map(isfinite, values.values())) else None


def summarize(rows):
    """One run, one intended pose. Keep source frame IDs for independent review."""
    frames, samples, race = [], [], None
    for row in rows:
        values = measurement(row)
        if values is None:
            continue
        if frames and (race != row['race'] or row['start'][0] <= frames[-1][1]):
            raise ValueError('Mixed races or overlapping windows')
        race = row['race']
        frames.append((row['start'][0], row['end'][0]))
        samples.append(values)
    if not samples:
        raise ValueError('No stable windows')
    return dict(race=race, frames=frames, medians={key: round(median(r[key] for r in samples), 3)
                                                 for key in samples[0]})
