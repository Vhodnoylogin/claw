"""Reduce stationary headset windows to actor-relative camera measurements, in game units."""
from math import cos, degrees, dist, isfinite, radians, remainder, sin, tau
from statistics import median

BONES = {'chest': 'NPC Spine2 [Spn2]', 'neck': 'NPC Neck [Neck]', 'head': 'NPC Head [Head]'}


def floor_reach(controller, paw, floor):
    """Compare a calibrated hand target and lowest sampled paw vertex on level ground.

    Each input is (session, frame, side, worldZ) in engine units. Supply a
    measured floor under the paw, never the actor origin or raw tracking space.
    Positive clearance means a gap. Preserve penetration as negative clearance.
    """
    session, frame, side, target = controller
    if (not session or type(frame) is not int or frame < 0 or side not in ('left', 'right')
            or tuple(paw[:-1]) != (session, frame, side)
            or tuple(floor[:-1]) != (session, frame, side)):
        raise ValueError('Expected one session, frame and hand')
    tip, ground = paw[-1], floor[-1]
    if not all(type(v) in (int, float) and isfinite(v) for v in (target, tip, ground)):
        raise ValueError('Invalid world height')
    return dict(targetClearance=target - ground, pawClearance=tip - ground,
                pawAboveTarget=tip - target)


def offset(key, before, xyz, after, angle):
    x, y, z = ((before[i] + after[i]) / 2 - xyz[i] for i in range(3))
    return {key + 'Forward': x * sin(angle) + y * cos(angle), key + 'Up': z}


def stable(cameras):
    cam = cameras[0]
    if not all(len(c) == 5 and all(map(isfinite, c)) for c in cameras):
        return False
    if any(dist(c[:3], cam[:3]) > 1.25 for c in cameras):
        return False
    for axis, limit in ((3, 3.), (4, 2.)):
        delta = [degrees(remainder(c[axis] - cam[axis], tau)) for c in cameras]
        if max(delta) - min(delta) > limit:
            return False
    return True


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
        values.update(offset(key, before, xyz, after, angle))
    if not stable(cameras):
        return None
    values.update(pitch=median(degrees(remainder(c[4], tau)) for c in cameras),
                  cameraHeight=median(c[2] for c in cameras) - origin[2], scale=row['scale'])
    return values if all(map(isfinite, values.values())) else None


def geometry_window(heading, before, geometry, after):
    """One Geometry inventory bracketed by camera.get. Returns no values for a moving bracket."""
    cameras = []
    for row in (before, after):
        if (row['freeCam'] is not False or row['orbit']['on'] is not False or row['stateId'] != 9
                or row['camAngles'] != 'worldEuler' or row['showMenus'] is not False):
            raise ValueError('Unexpected VR camera state')
        cameras.append([row['cam' + field] for field in ('X', 'Y', 'Z', 'Yaw', 'Pitch')])
    if (geometry['origin'] != 'engine_world' or geometry['units'] != 'skyrim_engine_units'
            or geometry['perspective'] != 'third-person' or geometry['status'] != 'inventory'):
        raise ValueError('Wrong camera reference frame')
    origin = geometry['rootWorld']['translation']
    if len(origin) != 3 or not all(map(isfinite, origin)) or not isfinite(heading):
        raise ValueError('Invalid actor reference')
    first, last = cameras
    pitch = first[4] + remainder(last[4] - first[4], tau) / 2
    values = {'cameraHeight': (first[2] + last[2]) / 2 - origin[2],
              'worldPitchDegrees': degrees(remainder(pitch, tau))}
    for key, name in BONES.items():
        node, = [n['world'] for n in geometry['nodes'] if n['name'] == name]
        point = node['translation']
        if len(point) != 3 or not all(map(isfinite, point)) or not any(point) or not node['scale'] > 0:
            raise ValueError('Missing or invalid body anchor')
        values.update(offset(key, first, point, last, radians(heading)))
        values[key + 'Scale'] = node['scale']
    if not all(map(isfinite, values.values())):
        raise ValueError('Invalid camera measurement')
    return values if stable(cameras) else None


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
