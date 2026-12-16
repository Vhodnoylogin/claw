"""Certify the live private child uses the same Head-local coordinates."""

from math import isfinite


def exact_identity_frame(raw, form, receiver, head):
    entries = {row['name']: row for row in raw['nodes']}
    if len(raw['nodes']) != len(entries) or set(entries) != {receiver, head, 'NPC Root [Root]'}:
        raise ValueError('Missing or duplicate exact private nose or Head observation')
    leaf, parent = entries[receiver], entries[head]
    if leaf['identity'] != parent['identity'] or any(row['status'] != 'available' or row['form'] != form or
                                                    row['firstPerson'] is not False for row in (leaf, parent)):
        raise ValueError('Private receiver does not belong to the exact third-person Head actor')

    def vector(pose):
        if not isinstance(pose, dict):
            raise ValueError('Missing Head or private receiver transform')
        translation = pose.get('translation')
        rotation = pose.get('rotationRowMajor')
        if (not isinstance(translation, (list, tuple)) or len(translation) != 3 or
                not isinstance(rotation, (list, tuple)) or len(rotation) != 9):
            raise ValueError('Expected translation XYZ and a 3x3 rotation')
        values = (*translation, *rotation, pose.get('scale'))
        try:
            valid = all(type(value) in (int, float) and isfinite(value) for value in values)
        except OverflowError:
            valid = False
        if not valid or values[-1] <= 0:
            raise ValueError('Malformed Head or private receiver transform')
        return values

    identity = (0,0,0,1,0,0,0,1,0,0,0,1,1)
    pairs = ((vector(leaf.get('local')), identity), (vector(leaf.get('world')), vector(parent.get('world'))))
    if any(abs(a-b) > 1e-4 for first, second in pairs for a,b in zip(first,second,strict=True)):
        raise ValueError('Private receiver is not a live identity transform of Head')
    return {**raw, 'nodes':[row for row in raw['nodes'] if row['name'] != head]}
