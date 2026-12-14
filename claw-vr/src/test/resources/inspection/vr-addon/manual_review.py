"""Attach the CLAW scene to the owner's dedicated physical-headset TEST VR profile."""

from argparse import ArgumentParser
from hashlib import file_digest
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys
import time
from urllib.parse import quote
from uuid import uuid4

import owner_session
import test_room


HERE = Path(__file__).resolve().parent


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def sha(path):
    with Path(path).open('rb') as file:
        return file_digest(file, 'sha256').hexdigest()


class ManualReview:
    """Verify a manually started game without taking responsibility for its shutdown."""

    def __init__(self, manifest, evidence, owner_ref):
        from skyrim_autotest import actor_domain, editions, native
        from skyrim_autotest.platform import Backend
        from skyrim_autotest.runner import request

        self.native, self.request = native, request
        self.manifest = manifest
        self.cfg = manifest['configuration']
        self.token = Path(self.cfg['bridge_token']).read_text(encoding='utf-8-sig').strip()
        require(owner_ref.strip() and len(owner_ref) <= 240, 'Missing direct owner start reference')
        require(manifest.get('schemaVersion') == 1 and manifest.get('savesCopied') == 0
                and manifest.get('driversStaged') is False,
                'Expected a dedicated physical review manifest without copied saves or virtual drivers')
        require(self.cfg['game_edition'] == 'vr' and (Path(self.cfg['profiles']) / manifest['profile']).resolve() ==
                Path(manifest['profilePath']).resolve() and 'Avatar Review' in manifest['profile'],
                'Select the dedicated CLAW Avatar Review TEST VR profile')
        settings = json.loads(Path(manifest['steamvrSettings']).read_bytes())
        require(settings.get('steamvr', {}).get('forcedDriver') != 'null',
                'SteamVR is still configured for the virtual driver')
        self.bridge = self.bridge_identity()
        target = Path(self.cfg['game']).resolve() / 'SkyrimVR.exe'
        running = [row for row in native.processes() if row['name'].casefold() == 'skyrimvr.exe']
        require(len(running) == 1, 'Expected one manually started Skyrim VR process')
        self.game = native.identity(running[0]['pid'])
        require(self.game and Path(self.game['path']).resolve() == target == Path(manifest['expectedGame']['path']).resolve()
                and sha(target) == manifest['expectedGame']['sha256'], 'Wrong Skyrim VR executable')
        self.checked_at = 0.
        self.world = None
        ports = []
        for path in editions.runtime_candidates(self.cfg):
            if not path.is_file():
                continue
            try:
                port = json.loads(path.read_bytes())['port']
                if type(port) is int and 1 <= port <= 65535:
                    health = self.request(port, 'api/health', timeout=2)
                    if health.get('pid') == self.game['pid'] and type(health.get('frame')) is int:
                        ports.append(port)
            except (OSError, KeyError, ValueError, RuntimeError):
                continue
        require(len(set(ports)) == 1, 'Expected one DevBench listener for the manually started game')
        self.port = ports[0]
        self.verify_vfs()
        modules = self.verify_loaded_modules()
        first = self.request(self.port, 'api/health', timeout=3)
        time.sleep(.3)
        following = self.request(self.port, 'api/health', timeout=3)
        require(following.get('pid') == self.game['pid'] and following.get('frame', -1) > first['frame'],
                'Skyrim VR is not advancing')
        menus = self.tool('menu', {'action': 'list'}, timeout=4)
        require(menus.get('openMenus') == ['HUD Menu'] and menus.get('messageBoxOpen') is False
                and not menus.get('blockedBy'), 'Close menus and wait for the gameplay HUD before attaching')
        raw = self.tool('inspect', {'kind': 'world_observer', 'refs': ['0x00000014']}, timeout=8)
        actor, = raw.get('refs', [])
        require(raw.get('ok') is True and actor.get('loaded3D') is True and actor.get('baseForm') == '0x00000007'
                and type(raw.get('loadGeneration')) is int and raw['loadGeneration'] > 0 and raw.get('sessionId'),
                'Load a fresh Nord player in the dedicated review profile before attaching')
        self.world = (raw['sessionId'], raw['loadGeneration'])
        facts = actor_domain.observe_actor(Backend(self, time.monotonic() + 12), {
            'reference': '0x00000014', 'base': '0x00000007'})['actor']
        require(facts['loaded3D'] and facts['sex'] == 'male' and facts['race'] == '0x00013746'
                and abs(facts['weight'] - 75) <= 1e-4, 'Load the male Nord at weight 75 before attaching')
        ident = f'manual-{int(time.time())}-{uuid4().hex[:8]}'
        self.dir = evidence.resolve() / ident
        self.dir.mkdir(parents=True)
        self.state = {'game': self.game, 'id': ident, 'ownedWorldGeneration': raw['loadGeneration'],
                      'configuration': self.cfg}
        self.log('owner-start-admitted', game=self.game, profile=manifest['profile'], ownerRef=owner_ref)
        self.log('loaded-review-modules', modules=modules)

    def bridge_call(self, route):
        return self.request(self.cfg['bridge_port'], route, token=self.token, timeout=4)

    def bridge_identity(self):
        ping = self.bridge_call('ping')
        bridge = self.bridge_call('session')
        require(ping.get('game') == 'SkyrimVR' and ping.get('profile') == self.manifest['profile']
                and Path(ping.get('modsPath', '')).resolve() == Path(self.cfg['mods']).resolve()
                and Path(bridge.get('profilesPath', '')).resolve() == Path(self.cfg['profiles']).resolve()
                and bridge.get('mo2Pid') and bridge.get('serverBootId') and bridge.get('instanceId'),
                'The active MO2 instance/profile is outside the dedicated TEST VR review')
        return {key: bridge[key] for key in ('mo2Pid', 'serverBootId', 'instanceId')}

    def verify_manual(self):
        require(self.native.identity(self.game['pid']) == self.game, 'The manually started Skyrim VR process changed')
        if time.monotonic() - self.checked_at >= .5:
            require(self.bridge_identity() == self.bridge, 'The manually selected MO2 profile or instance changed')
            self.checked_at = time.monotonic()

    def verify_vfs(self):
        rows = self.manifest['stagedFiles'] + self.manifest['providerWinners']
        require(rows and len({row['destination'].casefold() for row in rows}) == len(rows),
                'Invalid pinned review file list')
        for row in rows:
            virtual, expected = row['destination'], row['sha256']
            winner = self.bridge_call('resolve?path=' + quote(virtual)).get('real')
            require(winner and sha(winner) == expected, 'Different live VFS winner for ' + virtual)
        active = {row['plugin'].casefold() for row in self.bridge_call('plugins')['plugins'] if row.get('active')}
        require({'claw.esp', 'claw - vr body.esp', 'vrik.esp'} <= active, 'The reviewed VR add-on or a master is inactive')

    def verify_loaded_modules(self):
        pins = self.manifest['moduleWitness']
        paths = {name: Path(pins[name]['path']).resolve(strict=True) for name in ('module_backing', 'win32_backing')}
        folder = paths['module_backing'].parent
        require(all(path == folder / (name + '.py') and sha(path) == pins[name]['sha256']
                    for name, path in paths.items()), 'Mapped module witness does not match the tested inputs')
        sys.path.insert(0, str(folder))
        try:
            witness, backend = (import_module(name) for name in paths)
            require(Path(witness.__file__).resolve() == paths['module_backing']
                    and Path(backend.__file__).resolve() == paths['win32_backing'], 'Wrong mapped module witness imported')
            sources = self.manifest['expectedModules']
            expected = {name: {key: row[key] for key in ('bytes', 'sha256')} for name, row in sources.items()}
            proof = witness.observe(self.game, expected, backend=backend.Win32Backend(), checkpoint=self.verify_manual)
        finally:
            sys.path.remove(str(folder))
        require(proof['qualified'] is True and proof['status'] == 'observed', 'Could not verify loaded review modules')
        for entry in proof['selected']:
            actual = Path(entry['openedBacking']['physicalPath'])
            require(actual.samefile(sources[entry['name']]['source']), 'Different module supplied ' + entry['name'])
        return proof['selected']

    def phase(self, name, seconds):
        self.log('phase', name=name, seconds=seconds)

    def log(self, kind, **data):
        if hasattr(self, 'dir'):
            with (self.dir / 'steps.jsonl').open('a', encoding='utf-8') as file:
                file.write(json.dumps({'kind': kind, 'at': time.time(), **data}, ensure_ascii=False) + '\n')

    def tool(self, name, args, timeout=12, deadline=None):
        self.verify_manual()
        require(name in ('inspect', 'papyrus') or (name == 'menu' and args == {'action': 'list'}),
                'Manual review exposes only the avatar fixture tools')
        health = self.request(self.port, 'api/health', timeout=min(timeout, 3))
        require(health.get('pid') == self.game['pid'], 'DevBench no longer serves the admitted game')
        if deadline is not None:
            timeout = min(timeout, deadline - time.monotonic())
            require(timeout > 0, 'Avatar command timed out')
        result = self.request(self.port, 'api/tool/' + name, args, timeout=timeout)
        self.log('tool', tool=name, args=args, result=result)
        require(not (result.get('error') or result.get('isError')), 'DevBench reported a scene error')
        if self.world and args.get('kind') == 'world_observer':
            require((result.get('sessionId'), result.get('loadGeneration')) == self.world,
                    'The observed world changed after manual admission')
        return result


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--executor', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--owner-ref', required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.executor.resolve(strict=True)))
    manifest = json.loads(args.manifest.read_bytes())
    session = ManualReview(manifest, args.evidence, args.owner_ref)
    test_room.position_player(session, 'mirror', manual=True)
    spec = spec_from_file_location('claw_manual_avatars', HERE / 'player-avatars/run.py')
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    scene = module.AvatarScene(session, manual=True)
    scene.execute({'schemaVersion': 1, 'action': 'select', 'requestId': 'manual-initial', 'slot': 'light'})
    print('Avatar prepared. Local controls:', session.dir / 'claw-avatar-operator', flush=True)
    owner_session.serve(scene, module.command)


if __name__ == '__main__':
    main()
