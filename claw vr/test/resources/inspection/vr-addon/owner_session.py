"""Run a bounded local operator session with a fixed set of CLAW avatar commands."""

from argparse import ArgumentParser
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import time
from uuid import uuid4


def serve(scene, validate, *, seconds=1800):
    if type(seconds) is not int or not 30 <= seconds <= 3600:
        raise ValueError('Expected a bounded avatar review duration')
    base = scene.session.dir / 'claw-avatar-operator'
    requests, replies = base / 'requests', base / 'replies'
    requests.mkdir(parents=True)
    replies.mkdir()
    deadline = time.monotonic() + seconds
    scene.session.phase('claw-vr-avatar-owner-review', seconds + 300)
    scene.save_json(base / 'session.json', {'status': 'ready', 'game': scene.game,
                    'run': scene.record['run'], 'activeSlot': scene.record['activeSlot']})
    try:
        while time.monotonic() < deadline:
            if scene.native.identity(scene.game['pid']) != scene.game:
                raise RuntimeError('Owned Skyrim VR exited during avatar review')
            for path in sorted(requests.glob('*.json')):
                receipt = replies / path.name
                if receipt.exists():
                    continue
                try:
                    if path.is_symlink() or path.stat().st_size > 1024:
                        raise ValueError('Expected one small local avatar request')
                    request = validate(json.loads(path.read_bytes()))
                    if path.stem != request['requestId']:
                        raise ValueError('Avatar request filename and identity differ')
                except (OSError, ValueError, RuntimeError) as error:
                    scene.save_json(receipt, {'status': 'refused', 'reason': str(error)})
                    continue
                scene.save_json(receipt, {'status': 'started', 'request': request})
                try:
                    result = scene.execute(request)
                except Exception as error:
                    scene.save_json(receipt, {'status': 'failed', 'request': request, 'reason': str(error)})
                    raise
                scene.save_json(receipt, {'status': 'complete', 'request': request,
                                'activeSlot': scene.record['activeSlot'], 'resultStatus': result.get('status'),
                                'wolf': result.get('wolf')})
                if request['action'] == 'finish':
                    return
                scene.session.phase('claw-vr-avatar-owner-review', max(1, int(deadline - time.monotonic())) + 300)
            time.sleep(.25)
    finally:
        scene.save_json(base / 'session.json', {'status': 'closed', 'game': scene.game,
                        'run': scene.record['run'], 'activeSlot': scene.record['activeSlot']})


def enqueue(base, validate, action, slot=None):
    """Queue one explicitly chosen command for an existing owned review."""
    base = Path(base).resolve(strict=True)
    if json.loads((base / 'session.json').read_bytes()).get('status') != 'ready':
        raise ValueError('No active review session')
    request = {'schemaVersion': 1, 'action': action, 'requestId': f'{time.time_ns():019d}-{uuid4().hex}'}
    if slot is not None:
        request['slot'] = slot
    validate(request)
    folder = base / 'requests'
    target = folder / (request['requestId'] + '.json')
    temp = target.with_suffix('.tmp')
    with temp.open('x', encoding='utf-8') as stream:
        json.dump(request, stream, ensure_ascii=False)
    temp.replace(target)
    return base / 'replies' / target.name


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('session', type=Path, help='The existing run’s claw-avatar-operator directory.')
    parser.add_argument('action', choices=('select', 'status', 'finish'))
    parser.add_argument('--slot', choices=('light', 'athletic', 'dark'))
    args = parser.parse_args()
    module_path = Path(__file__).with_name('player-avatars') / 'run.py'
    spec = spec_from_file_location('claw_avatar_command_contract', module_path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    print(enqueue(args.session, module.command, args.action, args.slot))
