"""Build the disposable hit-decal reproduction. Never opens a game or a save."""
import argparse
import json
from hashlib import sha256
from pathlib import Path

from player_scene import PLAYER, call, geometry, scenario, step

REALM = 'Realm of Lorkhan - Custom Alternate Start - Choose your own adventure.esp'
REALM_SHA256 = 'ac81c719e5dda0258292f97f43a7bf4aae7e241f5f2a8f46d8b849b9c56389df'
# Local reference, expected base, starting offset from the player. Full slot 0A.
ACTORS = [('sha', 0x2A49E, '0x0A0345BD', 92.), ('far', 0xEBA30, '0x0A0EBA2F', -92.)]
SAMPLES = 34


def opponent(name, local, base, ref):
    yield step(name + ' verify reference', 'papyrus',
               dict(action='call', script='Game', function='GetFormFromFile', args=[local, REALM], timeoutMs=6000),
               {'called': True, 'returned.formId': ref['form']}, timeout=20)
    yield step(name + ' verify base', 'papyrus',
               dict(action='call', script='Actor', function='GetActorBase', self=ref, args=[], timeoutMs=6000),
               {'called': True, 'returned.formId': base}, timeout=20)
    yield call(name + ' alive', 'Actor', 'IsDead', target=ref, expected=False)
    yield call(name + ' loaded', 'ObjectReference', 'Is3DLoaded', target=ref, expected=True)
    yield call(name + ' courage', 'Actor', 'SetActorValue', 'Confidence', 4., target=ref)
    yield call(name + ' courage verified', 'Actor', 'GetActorValue', 'Confidence', target=ref, expected=4.)
    yield call(name + ' adversary', 'Actor', 'SetRelationshipRank', PLAYER, -4, target=ref)
    yield call(name + ' relation', 'Actor', 'GetRelationshipRank', PLAYER, target=ref, expected=-4)
    yield call(name + ' aggressor', 'Actor', 'SetActorValue', 'Aggression', 1., target=ref)
    yield call(name + ' aggression verified', 'Actor', 'GetActorValue', 'Aggression', target=ref, expected=1.)


def health(name, minimum):
    check = call(name, 'Actor', 'GetActorValue', 'Health', target=PLAYER)
    check['assert'].append(dict(path='returned', min=minimum))
    return check


def sparring():
    actors = []
    for name, local, base, offset in ACTORS:
        ref = {'form': f'0x0A{local:06X}'}
        yield from opponent(name, local, base, ref)
        actors.append((name, ref, offset))
    yield call('baseline health', 'Actor', 'GetActorValue', 'Health', target=PLAYER)
    for name, op in [('temporary', 'ModActorValue'), ('restore', 'RestoreActorValue')]:
        yield call(name + ' extra health', 'Actor', op, 'Health', 5000., target=PLAYER)
    yield health('verified combat health', 4900)
    for name, ref, offset in actors:
        yield call(name + ' place in test', 'ObjectReference', 'MoveTo', PLAYER, offset, -16., 0., False, target=ref)
        near = call(name + ' proximity', 'ObjectReference', 'GetDistance', PLAYER, target=ref)
        near['assert'].extend([dict(path='returned', min=0), dict(path='returned', max=175)])
        yield near
    for name, ref, _ in actors:
        yield call(name + ' start sparring', 'Actor', 'StartCombat', PLAYER, target=ref)
    for i in range(SAMPLES):
        prefix = f'effects {i} '
        yield call(prefix + 'contacts', 'CLAWContactReadback', 'Read', 0, 1.6)
        yield geometry(prefix + 'geometry')
        yield call(prefix + 'alive', 'Actor', 'IsDead', target=PLAYER, expected=False)
        yield call(prefix + 'combat', 'Actor', 'IsInCombat', target=PLAYER)
        yield health(prefix + 'health', 100)
        if i % 6 == 0:
            for name, ref, _ in actors:
                yield call(prefix + name + ' distance', 'ObjectReference', 'GetDistance', PLAYER, target=ref)
                yield call(prefix + name + ' target', 'Actor', 'GetCombatTarget', target=ref)
            yield step(prefix + 'cell', 'inspect', {'kind': 'scene'},
                       {'playerLoaded': True, 'cell.editorId': 'RealmLorkhan'}, timeout=8, poll=True, guardWorld=True)
    for name, ref, _ in actors:
        yield call(name + ' clear foe', 'Actor', 'SetRelationshipRank', PLAYER, 0, target=ref)
        yield call(name + ' end fight', 'Actor', 'SetActorValue', 'Aggression', 0., target=ref)
    for name, ref, _ in actors:
        yield call(name + ' finish sparring', 'Actor', 'StopCombat', target=ref)
    yield call('finish player combat', 'Actor', 'StopCombat', target=PLAYER)
    yield call('contacts after sparring', 'CLAWContactReadback', 'Read', 0, 1.)


def build():
    spec = scenario('female', True, sweep=True, view=[16., 23.])
    steps = spec['steps']
    names = [s['name'] for s in steps]
    steps[names.index('contacts forward') + 1:names.index('timer confirmed')] = sparring()
    spec['name'] = 'CLAW hit decal control | disposable world only'
    if (spec['startMode'] != 'new-game' or spec['cell'] != 'RealmLorkhan' or not spec['requireSaveCustody']
            or any(s['tool'] in ('platform', 'console') for s in steps)):
        raise ValueError('Disposable new game required')
    return spec


def score(sample, returned):
    """Use player_run.player_records from the same managed session and its Papyrus results."""
    from player_run import contact_sample, inventory, require, verify_contacts

    base = sample('forward-0')
    inventory(base)
    body = base['geometry']['matches']
    require(len(body) == 21 and all(row['path'].startswith('0.3.') for row in body), 'Wrong player model')
    contacts, marks = [], []
    for i in range(SAMPLES):
        prefix = f'effects {i} '
        data = sample(prefix + 'geometry')
        inventory(data)
        require(data['actor'] == base['actor'] and data['actor']['cell'] == 0x0A01A5C6, 'Changed player or cell')
        shapes = data['geometry']['matches']
        require([s for s in shapes if s['path'].startswith('0.3.')] == body, 'Changed body')
        count = sum(s['name'] == 'SkinnedDecal' and s['path'].startswith('0.4.') for s in shapes)
        require(len(shapes) == len(body) + count, 'Unexpected attachment')
        contacts.append(returned(prefix + 'contacts'))
        marks.append(count)
        require(returned(prefix + 'alive') is False, 'Dead player')
    peak = marks.index(max(marks))
    prefix = f'effects {peak} '
    require(len(body) + marks[peak] > 64 and returned(prefix + 'combat') is True
            and returned(prefix + 'health') < returned('verified combat health'), 'No live high-load sample')
    bank = verify_contacts('female', 108, [returned('contacts forward'), contacts[peak],
                                           returned('contacts after sparring'), returned('contacts restored')])
    generation = bank['beast'][0]['generation']
    require(bank['beast'][1]['status'] == 4, 'No acknowledged bank at peak load')
    for value in contacts:
        row = contact_sample('female', value)
        require(row['generation'] == generation and row['status'] in (4, 8) and row['ledger'] == 108,
                'Contact bank lost or replaced during combat')
    return dict(maxDecals=marks[peak], above64=sum(n + len(body) > 64 for n in marks),
                generation=generation, samples=SAMPLES, returnStatus=bank['human']['status'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--realm', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.realm.name != REALM or sha256(args.realm.read_bytes()).hexdigest() != REALM_SHA256:
        parser.error('Expected the pinned female test fixture')
    data = json.dumps(build(), ensure_ascii=False, sort_keys=True, indent=2)
    with args.output.open('x', encoding='utf8', newline='\n') as dest:
        dest.write(data + '\n')
