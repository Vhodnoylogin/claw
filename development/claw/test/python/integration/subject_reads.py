"""Offline consumer check against a supplied Autotest source or unpacked package."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('autotest', type=Path, help='Trusted Autotest checkout or extracted ZIP')
    args = parser.parse_args()
    package = args.autotest.resolve()
    source_root = package / 'development/src/main'
    sys.path.insert(0, str(source_root if source_root.is_dir() else package))
    from skyrim_autotest import config, scenarios
    from skyrim_autotest.restart_budget import digest

    root = Path(__file__).resolve().parents[3]
    source = root / 'test/resources/autotest/subject-reads.json'
    doc = json.loads(source.read_bytes())
    actor = '0x00000014'
    policy = {'document': doc, 'sha256': digest(doc), 'actors': [actor]}
    readings = {'int': 5, 'string': 'sample', 'string[]': []}
    steps = [{'name': name, 'tool': 'papyrus', 'poll': True, 'guardWorld': True,
              'args': {'action': 'call', 'script': doc['script'], 'function': name, 'args': [{'form': actor}]},
              'assert': [{'path': 'called', 'equals': True}]}
             for name in doc['reads']]
    scenario = {'schemaVersion': 1, 'cell': 'QASmoke', 'steps': steps}
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        def check(edition, declaration, sample, expected):
            profile = config.template(edition)
            if declaration:
                profile['subject_reads'] = declaration
            (work / 'config.json').write_text(json.dumps(profile), encoding='utf8')
            (work / 'scenario.json').write_text(json.dumps(sample), encoding='utf8')
            reply = subprocess.run([sys.executable, '-B', str(package / 'run.py'), '--config',
                                    str(work / 'config.json'), 'config-check', '--scenario', str(work / 'scenario.json')],
                                   cwd=work, capture_output=True, timeout=25)
            if (reply.returncode == 0) != expected:
                raise RuntimeError((reply.stdout + reply.stderr).decode('utf8', errors='replace')[:550])
            result = json.loads(reply.stdout)
            if not expected:
                reason = 'SHA-256 pin' if declaration and declaration['sha256'] == '0'*64 else 'read-only'
                if result.get('result') != 'blocked' or reason not in result.get('reason', ''):
                    raise RuntimeError('Unexpected refusal: ' + str(result))
            if expected and not result['configurationValid']:
                raise RuntimeError('Autotest rejected the offline configuration')

        for edition in ('se', 'vr'):
            check(edition, policy, scenario, True)
            check(edition, None, scenario, False)
            check(edition, dict(policy, actors=['0x15']), scenario, False)
            check(edition, dict(policy, sha256='0'*64), scenario, False)
            mutation = copy.deepcopy(scenario)
            mutation['steps'][0]['args']['function'] = 'RequestCoatSurfaceAudit'
            check(edition, policy, mutation, False)
            for step in steps:
                kind = doc['reads'][step['name']]
                reply = {'called': True, 'returnedType': kind, 'returned': readings[kind]}
                cfg = {'game_edition': edition, 'subject_reads': policy}
                if scenarios.first_step_failure(reply, step, cfg) is not None:
                    raise RuntimeError('Valid synthetic read failed')
                if scenarios.first_step_failure(dict(reply, returned=True), step, cfg) is None:
                    raise RuntimeError('Invalid synthetic read passed')
    print(json.dumps({'editions': ['se', 'vr'], 'contractSha256': hashlib.sha256(source.read_bytes()).hexdigest(),
                      'configChecks': 10, 'syntheticReplies': len(steps)*4, 'gameStarted': False}))


if __name__ == '__main__':
    main()
