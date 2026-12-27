"""Read the installed master/matrix/TRI to qualify the avatar fixture inputs."""

from argparse import ArgumentParser
from contextlib import closing
from hashlib import file_digest
from importlib.util import module_from_spec, spec_from_file_location
import json
import math
from pathlib import Path
import sys

from run import HERE, ROSTER, require


REPO = HERE.parents[5] / "claw"
sys.path.insert(0, str(REPO / 'src/python/vr'))
sys.path.insert(0, str(REPO / 'src/python/build-tools'))
import matrix_parts
import record_reader as records


def hash_file(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def colors(master):
    def color_entry(plugin, form):
        row = plugin.records[records.FormKey(plugin.name, int(form, 16))]
        data = row.one('CNAM')
        require(row.signature == 'CLFM' and len(data) == 4, 'Expected actual Skyrim color form')
        return {'editorId': records.zstring(row.one('EDID')), 'rgb': list(data[:3])}

    require(master.name.casefold() == 'skyrim.esm', 'Read the installed Skyrim.esm')
    originals = records.INDEX_TYPES
    records.INDEX_TYPES = originals | {'CLFM'}
    try:
        with closing(records.PluginFile(master)) as plugin:
            race = plugin.records[records.FormKey(plugin.name, int(ROSTER['race'], 16))]
            require(records.zstring(race.one('EDID')) == 'NordRace', 'The selected source race is not Nord')
            mask, reading = None, False
            nord_male_colors = []
            for tag, payload in race.fields():
                if tag == 'TINP':
                    mask = int.from_bytes(payload, 'little')
                    if reading:
                        break
                    reading = mask == 6
                elif tag == 'TINC' and reading:
                    nord_male_colors.append('0x%08X' % int.from_bytes(payload, 'little'))
            checks = {}
            for name, slot in ROSTER['slots'].items():
                checks[name] = {part: color_entry(plugin, slot[part]['form']) for part in ('skin', 'hair')}
                require(slot['skin']['form'] in nord_male_colors and
                        all(checks[name][part]['rgb'] == slot[part]['rgb'] for part in ('skin', 'hair')),
                        'The stock color records no longer match avatar ' + name)
            return checks
    finally:
        records.INDEX_TYPES = originals


def coefficients(matrix):
    profile, = [row for row in matrix_parts.load(matrix).findall('Profile')
                if row.get('id') == ROSTER['family'] and row.get('sex') == 'male']
    result = {}
    for name, slot in ROSTER['slots'].items():
        result[name] = {}
        for target, expected in slot['expectedWolf'].items():
            rules = [rule for rule in profile.findall('Rule') if rule.get('target') == target]
            caps = {float(rule.get('cap')) for rule in rules}
            require(len(caps) == 1 and all(rule.get('source', '') and not rule.get('source').startswith('$') and
                    rule.get('function', 'identity') in ('identity', 'positive', 'negative') for rule in rules),
                    'A selected wolf output no longer uses the supported simple rule set')
            value = 0.
            for rule in rules:
                source = slot['morphs'].get(rule.get('source'), 0.)
                op = rule.get('function', 'identity')
                if op == 'positive':
                    source = max(0., source)
                elif op == 'negative':
                    source = max(0., -source)
                value += source * float(rule.get('gain'))
            converted = max(0., min(value, 1.)) * caps.pop()
            require(math.isclose(converted, expected, abs_tol=2e-6),
                    'The installed matrix differs for ' + name + '/' + target)
            result[name][target] = converted
    return result


def source_tri(donor, pynifly):
    path = pynifly / 'tri/tripfile.py'
    spec = spec_from_file_location('claw_avatar_tripfile', path)
    trip = module_from_spec(spec)
    spec.loader.exec_module(trip)
    shapes = trip.TripFile.from_filepath(str(donor)).shapes
    inputs = set().union(*(slot['morphs'] for slot in ROSTER['slots'].values()))
    result = {name: {} for name in sorted(inputs)}
    for name in result:
        for shape, morphs in shapes.items():
            deltas = morphs.get(name, ())
            if deltas:
                result[name][shape] = len(deltas)
        require(result[name], 'The installed HIMBO TRI cannot display source channel ' + name)
    return result


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--master', type=Path, required=True)
    parser.add_argument('--matrix', type=Path, required=True)
    parser.add_argument('--human-tri', type=Path, required=True)
    parser.add_argument('--pynifly', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps({'colours': colors(args.master), 'wolfCoefficients': coefficients(args.matrix),
                      'sourceDeltas': source_tri(args.human_tri, args.pynifly),
                      'sha256': {k: matrix_parts.fingerprint(v) if k == 'matrix' else hash_file(v)
                                 for k, v in vars(args).items() if v.is_file()}},
                     indent=2, allow_nan=False))
