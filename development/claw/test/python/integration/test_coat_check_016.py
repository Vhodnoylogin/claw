"""Guard the live coat checks against stale or incomplete materials."""
import json
import unittest

import coat_check_016 as coat


def fixture():
    root = "textures/diverseelegantwerewolves/"
    rows, pins = [], {}
    for key, texture in coat.TEXTURES.items():
        path = root + ("timber/" if key == "body" else "valleybrown/") + texture + ".dds"
        pins[path] = {"status": "verified"}
        rows.append(dict(name=key, managed=True, diffusePath=path, diffuseResource=path,
                         tracked=True, ownProperty=True, ownMaterial=True, ownGuard=True,
                         ownTextureSet=True, ownDiffuse=True, healthyLease=True))
    pattern = "elegant-2k-2.1/timber"
    return dict(schema=1, leaseRootCurrent=True, ageMs=18, sample=1, modelGeneration=2, surfaces=rows,
                coatDecision=dict(pattern=pattern, variation=.12)), pins


def observe(audit, pins, early=False, fallback=False):
    values = {"GetStatus": 2, "RequestCoatSurfaceAudit": True,
              "GetAppliedCoatPattern": "" if fallback else "elegant-2k-2.1/timber",
              "GetCoatPatternStatus": "coat unavailable: DDS missing" if fallback else "applied private coat",
              "GetCoatSurfaceAuditChunks": [json.dumps(audit)]}
    data = {"material before " + key: {"returned": value} for key, value in values.items()}
    return coat.verify_material(data, "before", pins, fallback=fallback, auburn=True, early=early)


class CoatChecks(unittest.TestCase):
    def test_regional_materials(self):
        result = observe(*fixture())
        self.assertEqual(result["privateSurfaces"], 13)
        self.assertIn("/timber/", result["resources"]["body"])
        self.assertIn("/valleybrown/", result["resources"]["head"])

    def test_late_identity_is_a_separate_diagnostic(self):
        audit, pins = fixture()
        audit.pop("coatDecision")
        for row in audit["surfaces"]:
            row["healthyLease"] = False
        with self.assertRaises(ValueError):
            observe(audit, pins)
        self.assertEqual(observe(audit, pins, early=True)["privateSurfaces"], 0)

    def test_resource_or_provider_disagreement(self):
        for mod in ("leaseRootCurrent", "ageMs", "identity", "duplicate", "stale", "provider", "fallback"):
            audit, pins = fixture()
            body = audit["surfaces"][0]
            if mod == "leaseRootCurrent":
                audit[mod] = False
            elif mod == "ageMs":
                audit[mod] = 2000
            elif mod == "identity":
                body["diffuseResource"] = audit["surfaces"][1]["diffusePath"]
            elif mod == "duplicate":
                audit["surfaces"][-1] = body
            elif mod == "stale":
                body["healthyLease"] = False
            elif mod == "provider":
                pins[body["diffusePath"]]["status"] = "not-found"
            else:
                audit.pop("coatDecision")
            with self.subTest(mod=mod), self.assertRaises(ValueError):
                observe(audit, pins, fallback=mod == "fallback")

    def test_both_sexes_and_reload_boundaries(self):
        for male in (False, True):
            rows = coat.scenario("se", male=male, settled=not male)["steps"]
            names = [r["name"] for r in rows]
            self.assertEqual(len(names), len(set(names)))
            self.assertLess(names.index("after turn 3 sample 9"), names.index("material before GetStatus"))
            self.assertLess(names.index("material before GetCoatSurfaceAuditChunks"), names.index("save_game"))
            self.assertLess(names.index("load_game"), names.index("material after GetStatus"))
            self.assertEqual("auburn" in names, male)
