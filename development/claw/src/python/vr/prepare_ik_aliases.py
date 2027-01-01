"""Build an external, names-only XP32 werewolf alias compatibility candidate."""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
from pathlib import Path

from body_resource import dependencies, safe_output, sha256
from rig_lookup import (LEFT_ARM, LEFT_FINGERS, alias_plan, arm_report, body_influences, choose, finger_report,
                        graph, patch_alias_strings, renamed_graph, trace_left_arm)


ARM_SOURCE = 'b64b614d06eb854512ef4a9d6b08777fe0f9580f47d495d20db16dabb9fc2dd0'
ARM_RESULT = 'db42fe38c578f32828153f5f461c87e1676bfec99e28d4b645ba93c3bdd79d89'
ARM_OFFSETS = (9188, 9272, 9359, 9428)


def _complete_path(parents):
    arm = [row['selected'] for row in trace_left_arm(parents)]
    return bool(all(arm)
                and choose(parents, arm[1], 'NPC L UpperarmTwist1 [LUt1]', 'NPC L UpperarmTwist1 [RUt1]')
                and choose(parents, arm[3], 'NPC L MagicNode [LMag]', 'NPC R MagicNode [RMag]'))


def check_arm_patch(original, candidate, parents, plan):
    """The pinned input includes four verified unweighted, childless NiNode aliases."""
    if hashlib.sha256(original).hexdigest() != ARM_SOURCE:
        raise ValueError('Arm-only mode requires the reviewed XP32 skeleton')
    expected = bytearray(original)
    for offset in ARM_OFFSETS:
        if expected[offset] != ord('L'):
            raise ValueError('Unexpected alias byte')
        expected[offset] = ord('X')
    if expected != candidate or hashlib.sha256(candidate).hexdigest() != ARM_RESULT:
        raise ValueError('Unexpected arm-only skeleton edit')
    if len(parents) != 345 or [(x['before'], x['fallback']) for x in plan] != list(LEFT_ARM):
        raise ValueError('Expected the four reviewed left arm aliases')
    for size in range(5):
        for subset in itertools.combinations(plan, size):
            if _complete_path(renamed_graph(parents, subset)) != (size == 4):
                raise ValueError('Unexpected arm lookup outcome')


def finger_plan(parents, weights):
    plan = [row for row in alias_plan(parents, weights)
            if (row['before'], row['fallback']) in LEFT_FINGERS]
    if len(plan) != len(LEFT_FINGERS):
        raise ValueError('Expected all fifteen empty left finger aliases')
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--skeleton', required=True, type=Path)
    parser.add_argument('--skeleton-sha256', required=True)
    parser.add_argument('--body', required=True, action='append', type=Path)
    parser.add_argument('--reference', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--fingers-only', action='store_true',
                      help='Preserve the working arm and isolate the fifteen left finger aliases')
    mode.add_argument('--arm-only', action='store_true',
                        help='Isolate the four reviewed XP32 arm aliases and preserve finger lookup')
    parser.add_argument('--pynifly')
    parser.add_argument('--morphbench')
    parser.add_argument('--out-dir', required=True, type=Path)
    args = parser.parse_args()
    sources = [args.skeleton, *args.body] + ([args.reference] if args.reference else [])
    pins = {str(p.resolve(strict=True)): sha256(p) for p in sources}
    if sha256(args.skeleton) != args.skeleton_sha256:
        raise ValueError('Skeleton differs from explicit reviewed input pin')
    if args.arm_only and args.skeleton_sha256 != ARM_SOURCE:
        raise ValueError('Unsupported arm-only input')
    output = safe_output(args.out_dir, sources)
    api, NifPatch, _, dep_pins = dependencies(args.pynifly, args.morphbench)
    skeleton = api.NifFile(str(args.skeleton))
    bodies = [api.NifFile(str(p)) for p in args.body]
    parents, weights = graph(skeleton), body_influences(bodies)
    plan = finger_plan(parents, weights) if args.fingers_only else alias_plan(parents, weights)
    if args.arm_only:
        plan = [row for row in plan if (row['before'], row['fallback']) in LEFT_ARM]
    planned_graph = renamed_graph(parents, plan)
    before, planned = arm_report(parents, weights), arm_report(planned_graph, weights)
    if args.fingers_only:
        if before != planned:
            raise ValueError('Finger edit changed arm lookup')
    elif any(row['selected'] != row['fallback'] or not row['selectedSubtreeInfluences'] for row in planned):
        raise ValueError('Planned arm still misses a weighted beast branch')
    if args.arm_only:
        if finger_report(parents, weights) != finger_report(planned_graph, weights):
            raise ValueError('Arm-only operation changed finger selection')
    elif any(row['selected'] != row['fallback'] or not row['selectedSubtreeInfluences']
             for row in finger_report(planned_graph, weights)):
        raise ValueError('Planned fingers still miss a weighted beast branch')
    patch = NifPatch(args.skeleton)
    raw, ledger = patch_alias_strings(bytes(patch.raw), patch, skeleton.nodes, plan)
    if args.arm_only:
        check_arm_patch(patch.raw, raw, parents, plan)
    output.mkdir(parents=True)
    path = output / 'skeleton.nif'
    path.write_bytes(raw)
    readback = api.NifFile(str(path))
    if args.arm_only and (sha256(path) != ARM_RESULT or
                          finger_report(parents, weights) != finger_report(graph(readback), weights)):
        raise ValueError('Arm-only output or finger selection changed on disk')
    if graph(readback) != planned_graph or len(readback.nodes) != len(skeleton.nodes):
        raise ValueError('Serialized names or ancestry differ from the plan')
    for name, node in skeleton.nodes.items():
        new_name = next((row['after'] for row in plan if row['before'] == name), name)
        actual = readback.nodes[new_name]
        if node.id != actual.id or tuple(node.transform.translation) != tuple(actual.transform.translation):
            raise ValueError('Node id/transform changed')
    if {p: sha256(p) for p in pins} != pins:
        raise ValueError('Inputs changed while building')
    if {p: sha256(p) for p in dep_pins} != dep_pins:
        raise ValueError('Dependencies changed while building')
    report = {'schemaVersion': 1, 'status': 'offline-names-only-candidate',
              'inputs': pins, 'dependencies': dep_pins, 'source': str(Path(__file__).resolve()),
              'sourceSha256': sha256(__file__), 'helperSha256': sha256(Path(__file__).with_name('rig_lookup.py')),
              'output': {'path': str(path), 'sha256': sha256(path)},
              'nodeCount': len(readback.nodes), 'aliasEdits': ledger,
              'bodyInfluencesAtRenamedAliases': 0, 'allBlockAndFooterBytesExact': True,
              'changedBytes': sum(a != b for a, b in zip(bytes(patch.raw), raw)),
              'armBefore': before, 'armAfter': arm_report(graph(readback), weights),
              'fingersBefore': finger_report(parents, weights),
              'fingersAfter': finger_report(graph(readback), weights),
              'attachmentNodes': {name: parents[name] for name in parents if name in
                                  ('SHIELD', 'WEAPON', 'NPC L MagicNode [LMag]', 'NPC R MagicNode [RMag]')},
              'runtimeIK': 'not tested', 'engineModelDispatch': 'not qualified',
              'animationAndOtherSkeletonConsumers': 'not qualified; alias name consumers may be affected',
              'installableMod': False}
    if args.arm_only:
        report.update(status='offline-arm-only-diagnostic', checkedSubsets=16,
                      unchangedFingerSelection=True, byteOffsets=ARM_OFFSETS)
    if args.fingers_only:
        report.update(status='offline-fingers-only-diagnostic', unchangedArmSelection=True)
    if args.reference:
        ref = api.NifFile(str(args.reference))
        report['referenceArm'] = arm_report(graph(ref), weights)
        report['referenceFingers'] = finger_report(graph(ref), weights)
    (output / 'ik-alias-report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'report': str(output / 'ik-alias-report.json'), 'aliases': len(ledger),
                      'status': report['status']}))


if __name__ == '__main__':
    main()
