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
        values = (*pose['translation'], *pose['rotationRowMajor'], pose['scale'])
        if len(values) != 13 or not all(isfinite(value) for value in values) or values[-1] <= 0:
            raise ValueError('Malformed Head or private receiver transform')
        return values

    identity = (0,0,0,1,0,0,0,1,0,0,0,1,1)
    pairs = ((vector(leaf['local']), identity), (vector(leaf['world']), vector(parent['world'])))
    if any(abs(a-b) > 1e-4 for first, second in pairs for a,b in zip(first,second,strict=True)):
        raise ValueError('Private receiver is not a live identity transform of Head')
    return {**raw, 'nodes':[row for row in raw['nodes'] if row['name'] != head]}
