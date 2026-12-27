"""Check stationary, single-hand NPC probes independently of pose fitting."""
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Observation:
    time: int
    delay: int
    identity: tuple
    hands: np.ndarray
    names: dict
    gaps: np.ndarray


def observe(wands, fields, ack, bank):
    """Use the current receiver transforms, not the earlier pose used for fitting."""
    moment, actor, token = map(int, fields[:3])
    delay = moment - wands[0]
    if (actor != ack['actor'] or token != ack['token'] or moment < ack['acknowledgedUs']
            or not 0 <= delay < 10_000 or (len(fields) - 3) % 14):
        raise ValueError('Unpaired wand, receiver or acknowledgment')
    frames = {}
    for i in range(3, len(fields), 14):
        name = fields[i]
        values = np.asarray(fields[i+1:i+14], dtype=float)
        if name in frames or not np.isfinite(values).all() or values[12] <= 0:
            raise ValueError('Invalid receiver frame')
        frames[name] = values[:9].reshape(3, 3), values[9:12], values[12]
    slots = sorted(bank)
    names = {i: bank[i]['node'] for i in slots}
    g = np.array([bank[i]['geometry'] for i in slots])
    m, t, scale = map(np.stack, zip(*(frames[name] for name in names.values())))
    start = np.einsum('ijk,ik->ij', m, g[:, :3]) + t
    axis = np.einsum('ijk,ik->ij', m, g[:, 3:6] - g[:, :3])
    hands = np.asarray(wands[1:9], dtype=float).reshape(2, 4)
    if not np.isfinite(hands).all() or np.any(hands[:, 3] <= 0):
        raise ValueError('Invalid wand pose')
    offset = hands[:, None, :3] - start
    distance = np.einsum('hnk,nk->hn', offset, axis)
    fraction = np.clip(distance / np.maximum((axis * axis).sum(axis=1), 1.e-20), 0, 1)
    # Stock CBPC wand sphere has radius 3 GU before applying its own scale.
    gaps = np.linalg.norm(offset - fraction[:, :, None] * axis, axis=2)
    gaps -= scale * g[:, 6] + hands[:, 3, None] * 3
    identity = tuple(ack[k] for k in ('world', 'actor', 'registration', 'generation', 'female'))
    return Observation(wands[0], delay, identity, hands, names, gaps)


class ContactWindows:
    """A callback identifies a receiver. Attribute a hand only by isolation."""

    def __init__(self, last_hold):
        self.last_hold = last_hold
        self.ignored_tail = False
        self.wands = None
        self.current = {}
        self.samples = []
        self.events = []

    def acknowledged(self, entry, bank):
        self.current[entry['actor']] = entry, bank

    def consume(self, line):
        if 'CLAW wands ' in line:
            stamp, *values = line.split('CLAW wands ', 1)[1].split()
            if len(values) != 11:
                raise ValueError('Incomplete wand sample')
            self.wands = [int(stamp), *map(float, values)]
        elif 'CLAW CBPC event ' in line:
            stamp, actor, kind, node, _ = line.split('CLAW CBPC event ', 1)[1].split()
            self.events.append((int(stamp), int(actor), kind, node))
        elif 'CLAW receivers ' in line:
            fields = line.split('CLAW receivers ', 1)[1].split()
            if not line.endswith('\n'):
                # Older builds could stop while writing the final receiver list.
                if self.wands and self.wands[0] > self.last_hold and int(fields[0]) > self.last_hold:
                    self.ignored_tail = True
                    return
                raise ValueError('Incomplete receiver record in probe interval')
            entry, bank = self.current[int(fields[1])]
            if self.wands is None:
                raise ValueError('Missing wand sample')
            self.samples.append(observe(self.wands, fields, entry, bank))

    def check(self, probe):
        actor, slot = probe['actor'], probe['slot']
        hand = ('left', 'right').index(probe['hand'])
        a, b = probe['far']
        c, d = probe['hold']
        if actor == 0x14 or not (0 < a < b < c < d):
            raise ValueError('Expected an NPC and disjoint ordered intervals')
        samples = [s for s in self.samples if s.identity[1] == actor and a <= s.time <= d]
        if len({s.identity for s in samples}) != 1:
            raise ValueError('Unobserved actor or changed registration during probe')
        far = [s for s in samples if s.time <= b]
        held = [s for s in samples if s.time >= c]
        for group, start, end in ((far, a, b), (held, c, d)):
            if len(group) < 2 or group[0].time != start or group[-1].time != end:
                raise ValueError('Probe must specify measured wand timestamps')
            if any(np.max(np.abs(s.hands - group[0].hands)) > .06 for s in group):
                raise ValueError('Wands moved during a stationary interval')
        world, _, registration, generation, female = samples[0].identity
        receiver = held[0].names[slot]
        if receiver != probe['node'] or any(s.names != held[0].names for s in samples):
            raise ValueError('Target receiver changed')
        kind = 'CBPCPlayerCollisionWith' + ('Female' if female else 'Male') + 'Event'
        events = [(t, k, n) for t, who, k, n in self.events if who == actor]
        negative = sum(a < t <= b for t, _, _ in events)
        matches = [t for t, k, n in events if c < t <= d and k == kind and n == receiver]
        index = list(held[0].names).index(slot)
        overlap = [s.time for s in held if s.gaps[hand, index] <= 0]
        isolated = all(s.gaps[1-hand].min() > 0 for s in held)
        control = not negative and all(s.gaps.min() > 0 for s in far)
        return dict(probe, world=world, registration=registration, generation=generation,
                    female=female, negativeEvents=negative, control=bool(control),
                    samples=len(held), overlappingSamples=len(overlap), isolated=bool(isolated),
                    events=len(matches), maxPairDelayUs=max(s.delay for s in far + held),
                    closestEventUs=min((abs(t-u) for t in matches for u in overlap), default=None),
                    confirmed=bool(control and isolated and overlap and matches))
