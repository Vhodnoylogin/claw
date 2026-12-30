"""Verify one disposable pre-install save before using it with CLAW."""
import argparse
import json
from pathlib import Path, PureWindowsPath
import re

from active_view import verify_providers
from check_view import require
import autotest_geometry as ag
from player_scene import NORD, before_install

ABSENT = ('CLAW.esp', 'CLAW - VR Body.esp', 'CLAW - Physics.esp', 'SKSE/Plugins/CLAWDistribution.dll',
          'Scripts/CLAWDistributionNative.pex', 'Scripts/CLAWContactReadback.pex')


def verify_source(proof):
    verify_providers({PureWindowsPath(name): {'absent': True} for name in ABSENT}, proof)
    require(not any(p['active'] and p['plugin'].casefold().startswith('claw') for p in proof['pluginOrder']),
            'CLAW active in the source save')


def verify_pair(folder, record, save):
    stem = record['stem']
    require(re.fullmatch('[a-zA-Z0-9_-]+', stem) and save['stem'] == stem and record['completed']
            and record['ownedByAttempt'] and save['completed'] and save['ownedByAttempt']
            and record['saveEvent']['topic'] == 'lifecycle' and record['saveEvent']['data']['event'] == 'saveGame',
            'Unverified source save')
    pin = dict(saveStem=stem)
    for ext in ('ess', 'skse'):
        path = folder / (stem + '.' + ext)
        file = record['files'][ext]
        name = ext + 'Sha256'
        require(path.resolve().parent == folder.resolve() and path.stat().st_size == file['bytes'] > 0
                and ag.digest(path) == file['sha256'] == save[name], 'Changed source ' + ext)
        pin[name] = file['sha256']
    return pin


def verify(managed, sex):
    attempt = ag.read(managed)
    run = Path(attempt['run'])
    state = ag.read(run / 'state.json')
    close = ag.read(run / 'result.json')['gameTermination']
    start = state['gameplayBootstrap']
    scene = before_install(sex)
    require(attempt['result'] == 'passed' and attempt['restored'] and attempt['launchNoticeClosed']
            and state['id'] == run.name and state['admissionId'] == attempt['admissionId']
            and state['done'] and state['restored'] and not state['restoreErrors']
            and ag.read(run / 'original-saves-final.json')['status'] == 'unchanged'
            and start['completed'] and start['startMode'] == 'new-game' and not start['loadedFixture']
            and close['game'] == state['game'] and close['identityVerified'] and not close['forcedGameStop']
            and close['kind'] == 'normal_close' and close['exitCode'] == 0, 'Unverified new game or restoration')
    verify_source(state['vrSkseDispatch']['prelaunchVfs'])
    require(scene == ag.read(run / 'scenario.json') and len(state['checks']) == len(scene['steps']) + 1
            and all(c['result'] == 'passed' for c in state['checks']), 'Incomplete source scenario')
    records = {s['name']: ag.read(run / f'step-{i:03}.json') for i, s in enumerate(scene['steps'])}
    require(records['before save race']['returned']['formId'] == NORD
            and records['before save sex']['returned'] == int(sex == 'female')
            and records['before save alive']['returned'] is False
            and records['before save peaceful']['returned'] is False, 'Unexpected Nord')
    record = state['ownedSaves']['claw-nord']
    require(record['sourceGame'] == state['game'] and record['sourceWorldGeneration'] == state['ownedWorldGeneration']
            and Path(state['profileArchive']).resolve() == (run / 'test-profile').resolve(), 'Wrong save source')
    return verify_pair(run / 'test-profile/saves', record, records['save_game']['save'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('managed', type=Path)
    parser.add_argument('sex', choices=['male', 'female'])
    args = parser.parse_args()
    print(json.dumps(verify(args.managed, args.sex), indent=2))
