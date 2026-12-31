"""Check held contact windows independently of pose fitting."""
from dataclasses import dataclass

import numpy as np


WINDOW_CAPACITY = 128  # autotest.cbpc 1.0.0 and 1.1.1, Window.h


def callback_batches(samples):
    """Yield only new callbacks from consecutive Autotest CBPC snapshots.

    Use validated extension_samples so process, actor and epoch stay fixed.
    One observer sequence is cumulative within a window. An empty interval
    says only that there were no retained callbacks for this actor.
    """
    previous, start, end, subject, seen = [], None, None, None, 0
    for label, request, data in samples:
        cb = data['cbpc']
        if (not cb['moduleLoaded'] or not cb['sinkReady']
                or cb['unattributed'] or cb['contentionDropsSinceLoad']):
            raise ValueError('Incomplete CBPC listener coverage')
        events = cb['events']
        serial = cb['sequence']
        if type(serial) is not int or serial < seen:
            raise ValueError('Invalid CBPC sequence')
        # The observer counts both overwrites and rejected payloads as drops.
        # Only an already witnessed prefix may roll off a player's window.
        offset = max(0, serial - WINDOW_CAPACITY)
        overlap = seen - offset
        if (cb['dropped'] != offset or len(events) != cb['count'] or len(events) != serial - offset
                or (offset and (subject != 20 or overlap <= 0))):
            raise ValueError('Unaccounted CBPC events')
        if start is None:
            if cb['status'] != 'armed' or events:
                raise ValueError('Missing initial CBPC arm')
            start = end = cb['windowStartNs']
            subject = request['targetFormId']
        elif cb['status'] != ('partial' if offset else 'observed' if events else 'no_matching_events'):
            raise ValueError('Interrupted CBPC observation')
        if (subject != request['targetFormId'] or cb['windowStartNs'] != start or cb['windowEndNs'] < end
                or events[:overlap] != previous[len(previous) - overlap:]):
            raise ValueError('Stale or inconsistent CBPC window')
        fresh = events[overlap:]
        last_seen = end
        for seq, event in enumerate(fresh, seen + 1):
            if (event['senderForm'] != request['targetFormId'] or seq != event['sequence']
                    or not last_seen <= event['observedNs'] <= cb['windowEndNs']):
                raise ValueError('Foreign or reordered callback')
            last_seen = event['observedNs']
        yield label, fresh
        previous, end, seen = events, cb['windowEndNs'], serial


def held_batches(samples, labels, duration_ns, *, transitions=(), checkpoints=()):
    """Test a fixed suffix after each commanded far / held move, including final release.

    A cumulative sample also contains transitions since the previous read.
    Retain those events in the total but never credit them as held contacts.
    """
    rows = list(samples)
    expected = ([name for pair in zip(transitions, labels, strict=True) for name in pair]
                if transitions else list(labels))
    # Inter-cycle checks preserve coverage over a long wait. Validate them
    # just like holds, but exclude them from the scored poses.
    names = [row[0] for row in rows[1:]]
    if (len(rows) < 2 or duration_ns <= 0 or (transitions and checkpoints)
            or set(checkpoints).intersection(expected)
            or [label for label in names if label in checkpoints] != list(checkpoints)
            or [label for label in names if label not in checkpoints] != expected):
        raise ValueError('Missing or reordered controls')
    batches = list(callback_batches(rows))
    _, subject, _ = rows[0]
    # A transition read preserves the overlap but never counts as a hold.
    # Demand a full observation interval after it, even if the move was slow.
    stride = 2 if transitions else 1
    for i in range(stride, len(rows), stride):
        label, request, data = rows[i]
        if label in checkpoints:
            continue
        previous = rows[i - 1][2]['cbpc']['windowEndNs']
        end = data['cbpc']['windowEndNs']
        if request['targetFormId'] != subject['targetFormId'] or end - previous < duration_ns:
            raise ValueError('Changed actor or too little observation time')
        events = batches[i][1]
        count = len(events) + (len(batches[i - 1][1]) if transitions else 0)
        yield label, count, [e for e in events if e['observedNs'] > end - duration_ns]


def check_holds(samples, targets, duration_ns=1_000_000_000):
    """Distant NPC controls require silence at every node."""
    report = {}
    for label, count, held in held_batches(samples, targets, duration_ns):
        target = targets[label]
        if target is None:
            if held:
                raise ValueError('Unexpected contact during ' + label)
        elif not any((e['name'], e['stringArg']) == target for e in held):
            raise ValueError('Missing receiver during ' + label)
        report[label] = dict(total=count, held=[e['stringArg'] for e in held])
    return report


def player_holds(samples, sex, plan):
    """A moving player's hands can touch nearby leaves. Score the declared receiver only."""
    from contact_scene import wand_positions
    labels = [f'touch {i} report' for i in range(len(wand_positions(plan)))]
    transitions = [f'touch {i} transition' for i in range(len(labels))] if plan.get('sampleAfterMove') else []
    target = plan.get('receiver')
    if (not samples or samples[0][0] != 'arm player' or samples[0][1]['targetFormId'] != 20
            or sex not in ('female', 'male')):
        raise ValueError('Expected an armed player listener')
    kind = 'CBPCPlayerCollisionWith' + sex.title() + 'Event'
    report = []
    for i, (label, count, held) in enumerate(held_batches(samples, labels, 1_000_000_000, transitions=transitions)):
        hits = [e['name'] for e in held if e['stringArg'] == target]
        if target and (bool(hits) != bool(i % 2) or any(name != kind for name in hits)):
            raise ValueError('Wrong target response during ' + label)
        report.append(dict(total=count, targetHits=len(hits) if target else None,
                           held=[e['stringArg'] for e in held]))
    return report


def compare_callbacks(samples, trace):
    """Compare CLAW diagnostic events to the second listener over its actual window."""
    rows = list(samples)
    if len(rows) < 2:
        raise ValueError('No complete observation interval')
    actor = rows[0][1]['targetFormId']
    if any(request['targetFormId'] != actor for _, request, _ in rows):
        raise ValueError('CBPC subject changed')
    events = [e for _, batch in callback_batches(rows) for e in batch
              if e['stringArg'].startswith('CLAWContact')]
    start = rows[0][2]['cbpc']['windowStartNs']
    end = rows[-1][2]['cbpc']['windowEndNs']
    recorded = [(t, kind, node, value) for t, who, kind, node, value in trace
                if who == actor and start <= t * 1000 <= end]
    if len(recorded) != len(events):
        raise ValueError('Different callback counts')
    offsets = []
    for (stamp, kind, node, value), event in zip(recorded, events, strict=True):
        # SKSE carries numArg as a float. The trace prints its shortest
        # round-trip decimal, while the observer exports a widened double.
        if (not np.isfinite(value) or (kind, node, float(np.float32(value))) !=
                (event['name'], event['stringArg'], event['numberArg'])):
            raise ValueError('Different callback order, receiver or argument')
        offsets.append(abs(stamp * 1000 - event['observedNs']))
    return dict(callbacks=len(events), maxDeliveryOffsetNs=max(offsets, default=None))


@dataclass(frozen=True)
class Observation:
    time: int
    delay: int
    identity: tuple
    hands: np.ndarray
    names: dict
    gaps: np.ndarray
    midpoints: np.ndarray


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
    return Observation(wands[0], delay, identity, hands, names, gaps, start + .5 * axis)


def calibrate_right(positions, groups, column):
    """Fit on four commands, check unused poses and predict one capsule centre."""
    if len(groups) < 5 or len(groups) != len(positions):
        raise ValueError('Expected four calibration poses and independent controls')
    x = np.column_stack([positions, np.ones(len(groups))])
    y = np.array([np.median([s.hands[1, :3] for s in group], axis=0) for group in groups])
    centre = np.median([s.midpoints[column] for g in groups for s in g], axis=0)
    if not all(np.isfinite(a).all() for a in (x, y, centre)) or np.linalg.matrix_rank(x[:4]) != 4:
        raise ValueError('Missing or dependent calibration inputs')
    transform = np.linalg.solve(x[:4], y[:4])
    if np.linalg.matrix_rank(transform[:3]) != 3:
        raise ValueError('Degenerate measured controller frame')
    target = np.linalg.solve(transform[:3].T, centre - transform[3])
    error = np.linalg.norm(x[4:] @ transform - y[4:], axis=1)
    return dict(rightMetres=target.tolist(), controlErrorsGU=error.tolist())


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

    def stationary(self, actor, minimum_us=1_000_000):
        """Select holds from paired wand poses only, before checking events or overlaps."""
        groups = []
        for sample in self.samples:
            if sample.identity[1] != actor:
                continue
            if (not groups or groups[-1][0].identity != sample.identity
                    or np.max(np.abs(groups[-1][0].hands - sample.hands)) > .06):
                groups.append([])
            groups[-1].append(sample)
        return [(g[0].time, g[-1].time) for g in groups
                if len(g) >= 2 and g[-1].time - g[0].time >= minimum_us]

    def consume(self, line):
        if 'CLAW wands ' in line:
            stamp, *values = line.split('CLAW wands ', 1)[1].split()
            if len(values) != 11:
                raise ValueError('Incomplete wand sample')
            self.wands = [int(stamp), *map(float, values)]
        elif 'CLAW CBPC event ' in line:
            stamp, actor, kind, node, value = line.split('CLAW CBPC event ', 1)[1].split()
            self.events.append((int(stamp), int(actor), kind, node, float(value)))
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

    def check_player(self, slot, rows, sex, bank, plan):
        """Compare the measured player wand gaps with two independent listeners."""
        start = rows[0][2]['cbpc']['windowStartNs']
        stride = 2 if plan.get('sampleAfterMove') else 1
        ends = [row['cbpc']['windowEndNs'] for _, _, row in rows[stride::stride]]
        samples = [s for s in self.samples if s.identity[1] == 20 and start <= 1000*s.time <= ends[-1]]
        if len({s.identity for s in samples}) != 1 or any(a.time >= b.time for a, b in zip(samples, samples[1:])):
            raise ValueError('Missing or reordered player poses or changed receiver registration')
        _, _, registration, generation, female = samples[0].identity
        names = samples[0].names
        if (generation != bank['generation'] or female != (sex == 'female') or len(names) != bank['ledger']
                or any(s.names != names for s in samples) or slot not in names):
            raise ValueError('Player pose bank differs from the live alias')
        node = names[slot]
        if plan.get('receiver', node) != node:
            raise ValueError('Diagnostic slot belongs to a different receiver')
        column = list(names).index(slot)
        columns = [i for i, name in enumerate(names.values()) if name == node]
        groups = [[s for s in samples if stop - 1_000_000_000 < 1000*s.time <= stop] for stop in ends]
        holds = []
        for i, group in enumerate(groups):
            if len(group) < 2 or any(np.max(np.abs(s.hands - group[0].hands)) > .06 for s in group):
                raise ValueError('Missing or moving player wands during a hold')
            gaps = np.stack([s.gaps for s in group])
            if not np.isfinite(gaps).all():
                raise ValueError('Invalid player gap')
            right = gaps[:, 1, column]
            left_node = float(gaps[:, 0, columns].min())
            right_node = float(gaps[:, 1, columns].min())
            if 'receiver' in plan:
                # A callback can identify only the node. Test the chosen slot
                # on approach and every slot on that node during release.
                if left_node < .75 or (right.max() > -.75 if i % 2 else right_node < .75):
                    raise ValueError(f'Ambiguous wand or failed clearance in player hold {i}')
            holds.append(dict(samples=len(group), spanUs=group[-1].time - group[0].time,
                              slotGapGU=[float(right.min()), float(right.max())],
                              minLeftGU=left_node, minRightGU=right_node))
        result = dict(slot=slot, node=node, registration=registration, paired=len(samples),
                      maxPairDelayUs=max(s.delay for s in samples), holds=holds,
                      listeners=compare_callbacks(rows, self.events))
        if 'receiver' not in plan:
            result['calibration'] = calibrate_right(plan['positions'], groups, column)
        return result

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
        events = [(t, k, n) for t, who, k, n, _ in self.events if who == actor]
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
