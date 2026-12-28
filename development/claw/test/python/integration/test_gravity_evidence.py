"""Small, asset-free controls for the SE physics measurements and preview inputs."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from gravity_evidence import (check_route, check_springs, compare_motion, compare_static, compare_zero,
                              inactive_error, solver_steps)
from gravity_readback import measure, morph_values, preview_inputs
from gravity_reference import BELLY, BREAST, GRAVITY, MESH, PLUGIN, gravity_options, joint_damping, model_files
from gravity_scene import observation_steps, solver_watch, trait_steps
from spring_response import compare, measured


def report(zero):
    driver = BELLY[0]
    delta = 0.0 if zero else -1.5
    return {
        "run": "control" if zero else "active", "sex": "male", "enabled": [driver], "zero": zero,
        "skeleton": "s", "morphs": {"belly": .25}, "probe": {"body": {"indices": [3]}},
        "files": {"player.nif": "p", "motion.xml": "z" if zero else "g"},
        "preview": {"humanValues": {"BellyPot": .5}, "profileId": "himbo", "actorWeight": .75},
        "evidence": {"modules": {"hdtsmp64": "stock"}, "solverSteps": [2, 3, 4], "tuning": {"springs": [7]}},
        "samples": {surface: [{"frame": i, "drivers": {driver: {"nodeZ": delta, "surfaceZ": delta / 2}}}
                              for i in range(12)] for surface in ("body", "fur_belly")},
    }


def solver_packet():
    a = dict(bodyIndex=0, actor=20, node="Spine", runtimeHandle=9, perspective="third-person")
    b = dict(a, bodyIndex=1, node=BELLY[0])
    joint = dict(a=a, b=b, type=12, enabled=True, springEnabled=[True] * 6, damping=[.65] * 6,
                 lower=[-1.] * 6, upper=[1.] * 6, stiffness=[7.] * 6, stopERP=[.2] * 6)
    return {"constraints": [joint], "bodies": [
        dict(end, inverseMass=i, mass=i or None, linearDamping=.5, angularDamping=.4) for i, end in enumerate((a, b))]}


REFERENCE = {"enabled": BELLY[:1], "physics": {"joints": [["Spine", BELLY[0]]]}}


class ControlTests(unittest.TestCase):
    def test_live_damping_requires_the_original_joint_and_all_six_axes(self):
        packet = solver_packet()
        baseline = check_springs(packet, REFERENCE, 9)
        current = dict(REFERENCE, jointDampingZ=.8)
        row = packet["constraints"][0]
        with self.assertRaisesRegex(ValueError, "damping"):
            check_springs(packet, current, 9)
        row["damping"][2] = .800000012
        self.assertEqual(baseline, check_springs(packet, current, 9))
        for change in (dict(a=dict(row["a"], bodyIndex=1)), dict(b=dict(row["b"], runtimeHandle=8)),
                       dict(damping=[.8] * 6), dict(damping=[.65, .65, .8]), dict(enabled=False),
                       dict(springEnabled=[False] * 6), dict(lower=[]), dict(a=row["b"], b=row["a"])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_springs(dict(packet, constraints=[row | change]), current, 9)
        for links in ([], [row, row]):
            with self.assertRaisesRegex(ValueError, "links"):
                check_springs(dict(packet, constraints=links), current, 9)
        anchor = dict(packet["bodies"][0], node="Unused anchor", bodyIndex=2)
        packet["bodies"].append(anchor)
        self.assertEqual(len(check_springs(packet, current, 9)["bodies"]), 3)
        for wrong in (dict(anchor, actor=27), dict(anchor, node="Spine"), dict(anchor, bodyIndex=0)):
            packet["bodies"][-1] = wrong
            with self.assertRaisesRegex(ValueError, "ownership"):
                check_springs(packet, current, 9)

    def test_replay_uses_observed_axes_and_body_names(self):
        packet = solver_packet()
        moving = packet["bodies"][1]
        moving.update(mass=.231, linearDamping=.48)
        joint = packet["constraints"][0]
        joint["lower"][2], joint["upper"][2], joint["stiffness"][2] = -8.36, 1.24, 2.89
        tuning = check_springs(packet, REFERENCE, 9)
        observed = {"evidence": {"tuning": tuning}, "jointDampingZ": .65}
        bodies, links = measured(observed)
        self.assertEqual(bodies, {"Spine": (0., .5), BELLY[0]: (.231, .48)})
        self.assertEqual(links, [(list(bodies).index("Spine"), list(bodies).index(BELLY[0]), -8.36, 1.24, 2.89, .65)])
        tuning["bodies"].append(tuning["bodies"][0])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            measured(observed)

    def test_damping_is_uniform_per_axis_and_independent_of_body_damping(self):
        def joint(z, x=".65"):
            return ('<generic-constraint><linearDamping x="0' + x + '" y="0.65" z="' + z
                    + '"/></generic-constraint>')

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "motion.xml"
            def read_value(rows):
                path.write_text("<system><bone><linearDamping>0.4</linearDamping></bone>" +
                                rows + "</system>", encoding="utf-8")
                return joint_damping(path)

            for z in ("0.65", "0.8"):
                self.assertEqual(read_value(2 * joint(z)), float(z))
            for bad in ("", joint("0.8") + joint("0.65"), joint("0.8", ".8"), joint("0.81")):
                with self.assertRaisesRegex(ValueError, "joint damping"):
                    read_value(bad)

    def test_unchanged_gravity_control_must_have_same_damping(self):
        active, zero = report(False), report(True)
        active["jointDampingZ"] = .8
        with self.assertRaisesRegex(ValueError, "Unmatched gravity"):
            compare_zero(active, zero)
        zero["jointDampingZ"] = .8
        self.assertTrue(compare_zero(active, zero))

    def test_damping_control_needs_gravity_and_the_same_build(self):
        active = dict(report(False), jointDampingZ=.8)
        old = dict(report(False), run="old", files={"player.nif": "p", "motion.xml": "old"})
        result = compare_motion(active, old, damping=True)
        self.assertEqual(result["differenceGU"][BELLY[0]]["body"]["surfaceZ"], 0)
        for bad in (report(True), dict(old, jointDampingZ=.8), dict(old, morphs={"belly": .1}),
                    dict(old, evidence=dict(old["evidence"], tuning={"springs": [8]})),
                    dict(old, evidence={"modules": {"hdtsmp64": "another"}})):
            with self.assertRaisesRegex(ValueError, "Unmatched"):
                compare_motion(active, bad, damping=True)

    def test_spring_comparison_rejects_swaps_drift_and_unchanged_motion(self):
        bodies = {"anchor": (0, 0), "belly": (.2, .5)}
        prior = bodies, [(0, 1, -3, 2, 7, .65)]
        current = bodies, [(0, 1, -3, 2, 7, .8)]
        for changed in (prior, (dict(reversed(list(bodies.items()))), current[1]),
                        (bodies, [(0, 1, -4, 2, 7, .8)])):
            with self.assertRaisesRegex(ValueError, "damping change"):
                list(compare(None, 60, prior, changed))
        raw = {"belly": np.array([0., -1., -1.2, -1.])}
        for bad in (raw["belly"], [0., -.8, -1.1, -.9], [0., -.25, -.5, -.75, -1.]):
            with patch("spring_response.response", side_effect=[raw, {"belly": np.asarray(bad)}]):
                with self.assertRaises(ValueError):
                    list(compare(None, 60, prior, current))
        with patch("spring_response.response", side_effect=[raw, {"belly": np.array([0., -.9, -1.1, -1.])}]):
            self.assertEqual(list(compare(None, 60, prior, current))[0]["drift"], 0)

    def test_owned_player_scenario_matches_the_route_and_reverts_before_exit(self):
        from gravity_player import OPTIONS, scenario
        surface = dict(indices=[3], groups={}, deltas={"Belly": [[0, 0, 1]]})
        for sex, family in (("female", "CLAW.3BA.2.48.Geometry1"), ("male", "CLAW.HIMBO.5.8.Geometry1")):
            catalog = dict(profiles=[dict(id=family, rules=[dict(source="$human.height")])])
            for case, switches in OPTIONS.items():
                installed = gravity_options(sex, *switches)
                ref = dict(sex=sex, installed=installed, enabled=() if case == "offline" else installed,
                           zero=case.endswith("zero"), fallback=case == "offline", drivers={}, surfaces={"body": surface},
                           jointDampingZ=.65 if case == "baseline" else .8)
                if case == "breastzero" and sex == "male":
                    with self.assertRaisesRegex(ValueError, "No driver"):
                        scenario(case, ref, catalog)
                    continue
                if installed:
                    with self.assertRaisesRegex(ValueError, "Wrong damping profile"):
                        scenario(case, dict(ref, jointDampingZ=.7), catalog)
                spec = scenario(case, ref, catalog)
                self.assertTrue(spec["requireSaveCustody"])
                self.assertEqual(spec["cell"], "QASmoke")
                steps = spec["steps"]
                names = [s["name"] for s in steps]
                self.assertEqual(len(names), len(set(names)))
                self.assertEqual("choose-disposable-female-3ba" in names, sex == "female")
                self.assertEqual(sum(k.startswith("CLAW solver ") for k in names), 12 if ref["enabled"] else 0)
                self.assertLess(names.index("CLAW effective after"), names.index("advance-only-disposable-wolf-expiry"))
                self.assertLess(names.index("wait-normal-return-to-original-human"), names.index("back"))
                self.assertTrue(all(s["guardWorld"] for s in steps if s.get("poll")))
                with self.assertRaisesRegex(ValueError, "Wrong reference"):
                    scenario(case, dict(ref, zero=not ref["zero"]), catalog)

    def test_default_scene_has_enough_samples_and_only_observes_an_active_solver(self):
        surface = {"indices": [3], "groups": {}, "deltas": {"Belly": [[0, 0, 1]]}}
        ref = dict(surfaces={"body": surface}, sex="male", drivers={}, enabled=[])
        for enabled in ([], [BELLY[0]]):
            block = list(observation_steps({**ref, "enabled": enabled}, names={"body": "BODY"}))
            steps = [s for s in block if s["name"].startswith("CLAW surface")]
            self.assertEqual(len(steps), 12)
            self.assertEqual(steps[0]["args"]["request"]["selection"]["name"], "BODY")
            self.assertEqual(sum(s["name"].startswith("CLAW solver") for s in block), 12 if enabled else 0)
        with self.assertRaisesRegex(ValueError, "Inventory name"):
            list(observation_steps(ref, names={"body": "tail"}))

    def test_clock_checks_keep_fsmp_live_without_modifying_the_timer(self):
        ref = dict(enabled=[BELLY[0]], sex="male", drivers={},
                   surfaces={"body": {"indices": [3], "groups": {}, "deltas": {"Belly": [[0, 0, 1]]}}})
        days = [.352, .3526, .3532]
        block = list(observation_steps(ref, checkpoints=days))
        names = [s["name"] for s in block]
        wait = block[names.index("CLAW surface body 5") + 1:names.index("CLAW solver 6")]
        self.assertEqual(wait, list(solver_watch(days)))
        self.assertEqual(len(set(names)), len(names))
        self.assertEqual([s["assert"][-1]["min"] for s in wait[::2]], days)
        for s in wait[::2]:
            self.assertTrue(s["poll"] and s["guardWorld"])
            self.assertEqual(s["args"]["function"], "GetValue")
            self.assertEqual(s["args"]["self"], {"form": "0x00000039"})
        self.assertTrue(all(s["args"] == block[names.index("CLAW solver 6")]["args"] for s in wait[1::2]))
        for invalid in ([.4, .4], [.6, .5], [True], [-1], [float("nan")], [float("inf")]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                list(solver_watch(invalid))
        for kw in (dict(solver=False), dict(rounds=1)):
            with self.assertRaises(ValueError):
                list(observation_steps(ref, checkpoints=days, **kw))

    def test_only_the_first_solver_read_may_arm(self):
        def packet(i):
            physics = solver_packet() if i else {"bodies": []}
            return ("read", {}, {"actor": {"runtimeHandle": 9}, "fsmp": {
                "status": "observed" if i else "armed", "step": i, "ready": True, "bodyCount": len(physics["bodies"]),
                **physics, "truncated": False, "droppedCallbacks": 0, "unresolvedBodies": 0}})

        with tempfile.TemporaryDirectory() as tmp, patch("gravity_evidence.extension_samples") as samples:
            folder = Path(tmp) / "test-extensions"
            folder.mkdir()
            (folder / "observer.json").write_text('{"id":"autotest.fsmp","version":"1.0.0"}')
            def observe(*steps):
                samples.return_value = [packet(i) for i in steps]
                return solver_steps(None, Path(tmp), REFERENCE, 9)[0]
            self.assertEqual(observe(0, 53, 366, 776), [53, 366, 776])
            with self.assertRaisesRegex(ValueError, "rearmed"):
                observe(0, 53, 366, 0, 776)
            with self.assertRaisesRegex(ValueError, "Stale"):
                observe(0, 53, 366, 366, 776)

    def test_missing_provider_matches_independent_static_appearance(self):
        def baseline(name):
            return {**report(False), "run": name, "enabled": [], "files": {"body.nif": "static"},
                    "probe": {"body": {"indices": [3], "cpu": [[1, 2, 3]]}},
                    "samples": {"body": [{"frame": i} for i in range(12)]},
                    "evidence": {"route": "static", "solverSteps": [], "modules": {
                        "CLAWDistribution": "dll", "CLAWStockFsmpMatrixReader": None, "hdtsmp64": None}}}
        plain, fallback = baseline("plain"), baseline("no-fsmp")
        fallback["evidence"]["route"] = "missing-provider"
        fallback["evidence"]["modules"]["CLAWStockFsmpMatrixReader"] = "reader"
        fallback["supportFiles"] = {"motion.xml": "unused"}
        self.assertEqual(compare_static(fallback, plain)["matchingCpuVertices"], 1)
        for path, value in [
            (("evidence", "writes"), 1), (("evidence", "solverSteps"), [1]),
            (("files", "body.nif"), "other"), (("samples", "body", 8, "frame"), 7),
            (("probe", "body", "cpu"), [[1, 2, 2]]), (("preview", "actorWeight"), .25),
        ]:
            with self.subTest(field=path), self.assertRaises(ValueError):
                candidate = target = baseline("plain")
                for k in path[:-1]:
                    target = target[k]
                target[path[-1]] = value
                compare_static(fallback, candidate)

    def test_private_body_never_overwrites_default_or_one_weight(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for folder in (MESH, GRAVITY, PLUGIN):
                (root / folder).mkdir(parents=True)
            for weight in (0, 1):
                for alias in ("bodywerewolf", "PlayerWerewolf"):
                    (root / MESH / f"male{alias}_{weight}.nif").write_bytes(b"ordinary")
                (root / GRAVITY / f"malebodywerewolf_{weight}.nif").write_bytes(b"motion")
            (root / PLUGIN / "CLAWAbdomenTrial.xml").write_bytes(b"motion settings")
            active, models, standard = model_files(root, "male", BELLY[:1], False)
            fallback, base, unused = model_files(root, "male", BELLY[:1], True)
            self.assertEqual((active.parent, fallback.parent), (GRAVITY, MESH))
            self.assertEqual(standard, base)
            self.assertEqual(len(standard), 4)
            self.assertEqual(len(models), 2)
            self.assertEqual(models, {k: h for k, h in unused.items() if k.endswith(".nif")})
            with self.assertRaises(ValueError):
                model_files(root, "male", (), False)
            for name in (active, fallback):
                original = (root / name).read_bytes()
                (root / name).write_bytes(b"different")
                with self.assertRaisesRegex(ValueError, "endpoints"):
                    model_files(root, "male", BELLY[:1], True)
                (root / name).write_bytes(original)
            for name in standard:
                (root / name).write_bytes(b"motion")
            with self.assertRaisesRegex(ValueError, "replaced"):
                model_files(root, "male", BELLY[:1], False)

    def test_morph_snapshot_rejects_unrelated_actor_and_view(self):
        identity = {"form": "0x00000014", "runtimeHandle": 123}
        actor = dict(identity=identity, rootIdentity={"firstPerson": False},
                     loaded3D=True, actor={"race": "0x000CDD84", "sex": 0})
        snapshot = dict(actor, status="available", provider={"status": "available"}, morphs=[])
        packet = {"refs": [actor], "skee": [snapshot]}
        self.assertEqual(morph_values(packet, "male", [])[2], identity)
        snapshot["identity"] = dict(identity, runtimeHandle=321)
        with self.assertRaises(ValueError):
            morph_values(packet, "male", [])
        snapshot["identity"] = identity
        actor["rootIdentity"]["firstPerson"] = True
        with self.assertRaises(ValueError):
            morph_values(packet, "male", [])

    def test_static_sparse_skin_never_uses_cached_pose_or_discards_an_influence(self):
        transform = dict(rotation=np.eye(3).tolist(), scale=1, translation=[0, 0, 0])
        ref = dict(name="body", vertices=3, indices=[0, 1], triangles=1, topology="nif",
                   bones=["parent", "missing"], binds=dict.fromkeys(("parent", "missing"), np.eye(4)),
                   rest=[[1, 2, 3], [2, 3, 4]], deltas={}, groups={"control": [0, 1]},
                   weights=[{0: 1.}, {0: .5, 1: .5}])
        mesh = dict(name="BODY", path="0.1", skinned=True, dynamic=False, vertexCount=3, triangleCount=1)
        observed = dict(status="available", matchCount=1, matches=[mesh], skinStatus="partial",
                        vertexStatus="available", topologyStatus="available", stream={"indexSpace": "runtime_global"},
                        topology=dict(triangleCount=1, directFNV64="nif", mappedFNV64=None),
                        boneCount=2, missingBoneNodes=[1], transformCount=1, vertexSamples=2,
                        cache={"rawFloat12": [[999] * 12] * 2, "matchesSampleFrame": False},
                        bones=[dict(index=0, name="parent", world=transform, skinToBone=transform),
                               dict(index=1, name=None, world=None, skinToBone=transform, skinToWorldRows=None)],
                        vertices=[dict(index=0, boneIndices=[0, 1, 0, 0], weights=[1, 0, 0, 0],
                                       halfBits=[15360, 0, 0, 0], cpuPosition=[1, 2, 3], predictedWorld=[1, 2, 3]),
                                  dict(index=1, boneIndices=[0, 1, 0, 0], weights=[.5, .5, 0, 0],
                                       halfBits=[14336, 14336, 0, 0], cpuPosition=[2, 3, 4], predictedWorld=None)])
        with self.assertRaisesRegex(ValueError, "Unresolved skin"):
            measure(observed, ref, {}, {})
        result = measure(observed, ref, {}, {}, allow_sparse=True)
        self.assertEqual(result["unresolvedVertices"], [1])
        self.assertEqual(result["worldError"], 0.)
        observed["vertices"][1]["predictedWorld"] = [2, 3, 4]
        with self.assertRaisesRegex(ValueError, "unresolved influence"):
            measure(observed, ref, {}, {}, allow_sparse=True)
        observed["vertices"][1].update(predictedWorld=None, cpuPosition=[1, 2, 3])
        with self.assertRaisesRegex(ValueError, "CPU stream"):
            measure(observed, ref, {}, {}, allow_sparse=True)

    def test_unselected_bones_stay_at_rest(self):
        self.assertEqual(inactive_error(report(True)["samples"], []), {BELLY[0]: 0.})
        self.assertEqual(inactive_error(report(False)["samples"], BELLY), {})
        with self.assertRaises(ValueError):
            inactive_error(report(False)["samples"], BREAST)

    def test_fomod(self):
        for sex, abdomen, breast in (("male", BELLY[:1], ()), ("female", BELLY, BREAST)):
            self.assertEqual(gravity_options(sex, False, False), ())
            self.assertEqual(gravity_options(sex, True, False), abdomen)
            self.assertEqual(gravity_options(sex, False, True), breast)
            self.assertEqual(gravity_options(sex, True, True), abdomen + breast)
        static = dict(sex="male", enabled=[], zero=False, physics=None, files={})
        check_route(static)
        for invalid in (dict(zero=True), dict(files={"motion.xml": "x"}), dict(enabled=list(BREAST))):
            with self.assertRaises(ValueError):
                check_route({**static, **invalid})

    def test_read_medians_from_frames(self):
        active = report(False)
        active["samples"]["body"][0]["drivers"][BELLY[0]]["surfaceZ"] = 8.0
        result = compare_zero(active, report(True))
        self.assertEqual(result["differenceGU"][BELLY[0]]["body"]["surfaceZ"], -.75)

    def test_reject_mismatched_controls(self):
        cases = [
            (("run",), "active"), (("files", "motion.xml"), "g"), (("files", "player.nif"), "changed"),
            (("preview", "actorWeight"), .5), (("probe", "body", "indices"), [4]),
            (("evidence", "solverSteps"), [1, 1, 3]), (("evidence", "modules", "hdtsmp64"), "other"),
            (("samples", "body", 6, "frame"), 5), (("samples", "fur_belly"), []),
            (("samples", "body", 1, "drivers", BELLY[0], "surfaceZ"), float("nan")),
        ]
        for path, replacement in cases:
            with self.subTest(field=path), self.assertRaises(ValueError):
                control = target = report(True)
                for key in path[:-1]:
                    target = target[key]
                target[path[-1]] = replacement
                compare_zero(report(False), control)

    def test_require_both_fur_and_body(self):
        for surface in ("fur_belly", "body"):
            for field in ("nodeZ", "surfaceZ"):
                active = report(False)
                for row in active["samples"][surface]:
                    row["drivers"][BELLY[0]][field] = 0.
                with self.assertRaises(ValueError):
                    compare_zero(active, report(True))

    def test_unknown_trait_is_not_zero(self):
        names = ["$human.face.chinWidth", "$human.height"]
        steps = list(trait_steps({"rules": [{"source": n} for n in [*names, *names, "BellyPot"]]}))
        self.assertEqual(len(steps), 4)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            for i, value in enumerate((True, 0., False, 0.)):
                (path / f"step-{i:03d}.json").write_text(json.dumps({"called": True, "returned": value}))
            inputs = preview_inputs(path, steps)
            self.assertEqual(inputs["humanTraits"], {names[0]: 0.})
            self.assertEqual(inputs["availability"], dict(zip(names, [True, False])))
            with self.assertRaises(ValueError):
                preview_inputs(path, steps[:-1])
