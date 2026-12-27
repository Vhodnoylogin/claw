"""Small, asset-free controls for the SE physics measurements and preview inputs."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from gravity_evidence import check_route, compare_static, compare_zero, inactive_error, solver_steps
from gravity_readback import measure, morph_values, preview_inputs
from gravity_reference import BELLY, BREAST, GRAVITY, MESH, PLUGIN, gravity_options, model_files
from gravity_scene import observation_steps, solver_watch, trait_steps


def report(zero):
    driver = BELLY[0]
    delta = 0.0 if zero else -1.5
    return {
        "run": "control" if zero else "active", "sex": "male", "enabled": [driver], "zero": zero,
        "skeleton": "s", "morphs": {"belly": .25}, "probe": {"body": {"indices": [3]}},
        "files": {"player.nif": "p", "motion.xml": "z" if zero else "g"},
        "preview": {"humanValues": {"BellyPot": .5}, "profileId": "himbo", "actorWeight": .75},
        "evidence": {"modules": {"hdtsmp64": "stock"}, "solverSteps": [2, 3, 4]},
        "samples": {surface: [{"frame": i, "drivers": {driver: {"nodeZ": delta, "surfaceZ": delta / 2}}}
                              for i in range(12)] for surface in ("body", "fur_belly")},
    }


class ControlTests(unittest.TestCase):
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
            bodies = [{"inverseMass": 1, "actor": 20, "runtimeHandle": 9, "node": BELLY[0],
                       "perspective": "third-person"}] if i else []
            return ("read", {}, {"actor": {"runtimeHandle": 9}, "fsmp": {
                "status": "observed" if i else "armed", "step": i, "ready": True, "bodyCount": len(bodies),
                "bodies": bodies, "truncated": False, "droppedCallbacks": 0, "unresolvedBodies": 0}})

        with tempfile.TemporaryDirectory() as tmp, patch("gravity_evidence.extension_samples") as samples:
            folder = Path(tmp) / "test-extensions"
            folder.mkdir()
            (folder / "observer.json").write_text('{"id":"autotest.fsmp","version":"1.0.0"}')
            def observe(*steps):
                samples.return_value = [packet(i) for i in steps]
                return solver_steps(None, Path(tmp), {"enabled": BELLY[:1]}, 9)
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
