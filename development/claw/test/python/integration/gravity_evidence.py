"""Match an SE reference to the mounted files, solver and player lifecycle."""
import json
from math import isfinite
from pathlib import Path
import re
from statistics import median

from autotest_geometry import PREFIX, extension_samples, read, require
from gravity_reference import BELLY, BREAST, GRAVITY, MESH, PLUGIN, gravity_options
from gravity_scene import ROUNDS

STOCK = Path(__file__).resolve().parents[3] / "src/cpp/stock-fsmp"


def check_route(ref):
    """Disallow accidental comparisons of differently selected or mislabeled XML."""
    require(ref["sex"] in ("male", "female") and type(ref["zero"]) is bool, "Invalid model")
    fallback = ref.get("fallback", False)
    installed = ref.get("installed", ref["enabled"])
    names = set(installed)
    require(type(fallback) is bool and (not fallback or names)
            and ref["enabled"] == ([] if fallback else installed), "Inconsistent provider selection")
    if not ref["enabled"]:
        require(ref["physics"] is None and not ref["zero"] and not any(f.endswith(".xml") for f in ref["files"]),
                "Static model declares physics")
    if not names:
        require(not ref.get("supportFiles"), "Unexpected static support files")
        return
    abdomen, breast = not names.isdisjoint(BELLY), not names.isdisjoint(BREAST)
    require(list(gravity_options(ref["sex"], abdomen, breast)) == installed,
            "Invalid motion selection")
    variant = "fsmp" + ("-abdomen" if abdomen else "") + ("-breast" if breast else "") + ("-zero" if ref["zero"] else "")
    pins = read(STOCK / "ROUTE-PINS.json")
    pin, = (p for p in pins if p["male"] == (ref["sex"] == "male") and variant in p["variants"])
    damping = ref.get("jointDampingZ", .65)
    require(damping in (.65, .8), "Unknown damping")
    xml_hash = pin["dampedXml" if damping == .8 else "xml"]
    if not fallback:
        xml = ref["physics"]
        require(xml["sha256"] == xml_hash == ref["files"][xml["file"]]
                and xml["gravity"] == dict.fromkeys(names, 0 if ref["zero"] else 1), "Wrong gravity factors or XML")
    if "installed" in ref:
        ordinary, dynamic = (ref["files"], ref["supportFiles"]) if fallback else (ref["supportFiles"], ref["files"])
        aliases = [(MESH / f"{ref['sex']}{kind}_{i}.nif").as_posix()
                   for kind in ("bodywerewolf", "PlayerWerewolf") for i in (0, 1)]
        baseline = {ordinary[p] for p in aliases}
        config = PLUGIN / ("CLAWAnatomyFemale.xml" if ref["sex"] == "female" else "CLAWAbdomenTrial.xml")
        require(len(baseline) == 1 and pin["nif0"] not in baseline and dynamic[config.as_posix()] == xml_hash
                and not ordinary.keys() & dynamic.keys(), "Ambiguous model or XML selection")
        for weight in (0, 1):
            model = GRAVITY / f"{ref['sex']}bodywerewolf_{weight}.nif"
            require(dynamic[model.as_posix()] == pin[f"nif{weight}"], "Unreviewed private model")
        return
    # Historical reports measured the pre-gating layout.
    for weight in (0, 1):
        for alias in ("bodywerewolf", "PlayerWerewolf"):
            mesh = MESH / f"{ref['sex']}{alias}_{weight}.nif"
            require(ref["files"][mesh.as_posix()] == pin[f"nif{weight}"], "Unreviewed gravity model")


def deployed_files(run, ref):
    check_route(ref)
    with (run / "steps.jsonl").open(encoding="utf8") as log:
        receipt, = (row for row in map(json.loads, log) if row["kind"] == "skse-predispatch-vfs-verified")
    observed = receipt["observation"]
    files = {row["path"].casefold(): row for row in observed["files"]}
    require(receipt["runId"] == run.name and observed["complete"] and len(files) == observed["count"]
            and observed["snapshot"]["state"] == "no-observed-divergence", "Incomplete prelaunch VFS receipt")

    def bound(name):
        row = files[name.casefold()]
        if row["status"] == "not-found":
            return None
        require(row["status"] == "verified" and re.fullmatch("[0-9a-f]{64}", row["sha256"]), "Invalid VFS file")
        return row["sha256"]

    require(all(bound(k) == v for k, v in (ref["files"] | ref.get("supportFiles", {})).items())
            and bound((MESH / "skeleton.nif").as_posix()) == ref["skeleton"], "Wrong installed reference")
    for name in ("CLAWMotionFemale.xml", "CLAWMotionMale.xml"):
        require(bound((PLUGIN / name).as_posix()) is None, "Unexpected tail movement")
    if not ref["enabled"] and not ref.get("fallback"):
        name = "CLAWAnatomyFemale.xml" if ref["sex"] == "female" else "CLAWAbdomenTrial.xml"
        require(bound((PLUGIN / name).as_posix()) is None, "Unexpected motion XML on a static model")
    require(bound("SKSE/Plugins/cbp.dll") is None, "Unexpected CBPC installation")
    return {name: bound("SKSE/Plugins/" + name + ".dll")
            for name in ("CLAWDistribution", "CLAWStockFsmpMatrixReader", "hdtsmp64")}


def check_springs(packet, reference, handle):
    """Match both ends to the live player. Return the terms that must stay fixed across controls."""
    bodies = {b["bodyIndex"]: b for b in packet["bodies"]}
    names = {PREFIX.sub("", b["node"]) for b in bodies.values()}
    pairs = sorted(map(list, reference["physics"]["joints"]))
    # Single-option XMLs keep the other anatomy's kinematic anchors without springs.
    require(len(bodies) == len(packet["bodies"]) == len(names) and all(
        b["actor"] == 20 and b["runtimeHandle"] == handle and b["perspective"] == "third-person"
        for b in bodies.values()), "Ambiguous solver ownership")

    def endpoint(end):
        body = bodies.get(end["bodyIndex"])
        require(body and all(end[k] == body[k] for k in ("actor", "runtimeHandle", "perspective", "node")),
                "Unbound spring endpoint")
        return PREFIX.sub("", body["node"])

    expected = [.65, .65, reference.get("jointDampingZ", .65), .65, .65, .65]
    springs = []
    for row in packet["constraints"]:
        require(row["type"] == 12 and row["enabled"] and row["springEnabled"] == [True] * 6
                and len(row["damping"]) == 6 and all(abs(x - y) < 1e-6 for x, y in zip(row["damping"], expected)),
                "Wrong live spring or damping")
        terms = [row[k] for k in ("lower", "upper", "stiffness", "stopERP")]
        require(all(len(axis) == 6 and all(map(isfinite, axis)) for axis in terms), "Incomplete spring terms")
        springs.append([endpoint(row["a"]), endpoint(row["b"]), *terms])
    require(springs and sorted(s[:2] for s in springs) == pairs, "Spring links differ from MorphBench")
    return {"springs": sorted(springs), "bodies": sorted(
        [PREFIX.sub("", b["node"]), b["mass"], b["linearDamping"], b["angularDamping"]] for b in bodies.values())}


def observed_steps(managed, run, runtime_handle, versions=("1.0.0", "1.0.1")):
    """Skip only the initial empty arm. Expiry or rebinding breaks continuity."""
    manifest, = (p for p in (run / "test-extensions").glob("*.json") if read(p)["id"] == "autotest.fsmp")
    version = read(manifest)["version"]
    require(version in versions, "Unsupported FSMP observer")
    last = 0
    observations = extension_samples(managed, manifest, "autotest.fsmp", version, runtime_handle=runtime_handle)
    for number, (_, _, data) in enumerate(observations):
        packet = data["fsmp"]
        require(packet["ready"] and not packet["truncated"] and not packet["droppedCallbacks"], "Incomplete solver read")
        if packet["status"] == "armed":
            require(number == 0 and packet["step"] == 0 and packet["bodyCount"] == 0 and not packet.get("bodies"),
                    "FSMP observer rearmed or invalid initial sample. Check binding and the five-second polling window")
            continue
        require(packet["status"] == "observed" and packet["step"] > last
                and packet["bodyCount"] == len(packet["bodies"]) and packet["unresolvedBodies"] == 0,
                "Stale or unresolved solver sample")
        last = packet["step"]
        yield data


def solver_steps(managed, run, reference, runtime_handle):
    enabled = set(reference["enabled"])
    steps = []
    tuning = None
    for data in observed_steps(managed, run, runtime_handle):
        packet = data["fsmp"]
        moving = [b for b in packet["bodies"] if b["inverseMass"] > 0]
        require(len(moving) == len(enabled) and {PREFIX.sub("", b["node"]) for b in moving} == enabled,
                "Unexpected FSMP bodies")
        current = check_springs(packet, reference, data["actor"]["runtimeHandle"])
        if not steps:
            tuning = current
        require(current == tuning, "Solver settings changed during measurement")
        steps.append(packet["step"])
    require(len(steps) >= 3, "Missing independent solver steps")
    return steps, tuning


def evidence(managed, run, reference, *, runtime_handle=None):
    outcome = read(run / "result.json")["gameTermination"]
    require(outcome["kind"] == "normal_close" and outcome["identityVerified"] and outcome["exitCode"] == 0
            and not outcome["forcedGameStop"], "Unclean game exit")
    modules = deployed_files(run, reference)
    sample = {"modules": modules, "solverSteps": []}
    enabled = set(reference["enabled"])
    reader = run / "evidence/CLAWStockFsmpMatrixReader.log"
    text = reader.read_text(encoding="utf8") if reader.exists() else ""
    require(modules["CLAWDistribution"] and (not enabled or modules["CLAWStockFsmpMatrixReader"]),
            "Missing CLAW components")
    if modules["hdtsmp64"]:
        variants = read(STOCK / "FSMP-4.1.1-ABI.json")["variants"]
        sample["isa"], = (v["variant"] for v in variants if v["dllSha256"] == modules["hdtsmp64"])
    if reference.get("fallback"):
        require(modules["CLAWStockFsmpMatrixReader"] and not modules["hdtsmp64"]
                and "REGISTER FSMP sender=0" in text.splitlines() and "MODEL " not in text,
                "No proof of a missing provider and an unchanged base model")
    if not enabled or not modules["hdtsmp64"]:
        require(not enabled or "installed" not in reference, "A private model needs the stock provider")
        sample["route"] = "missing-provider" if reference.get("fallback") or enabled else "static"
        require("WRITE callback=" not in text and not any(
            line.startswith("MODEL ") and line.endswith("\\" + reference["sex"] + "bodywerewolf_1.nif")
            for line in text.splitlines()), "Unexpected solver transfer on the inactive route")
        return sample
    sample["route"] = "solver"
    sample["solverSteps"], sample["tuning"] = solver_steps(managed, run, reference, runtime_handle)
    if "installed" in reference:
        expected = "MODEL " + str((GRAVITY / f"{reference['sex']}bodywerewolf_1.nif").relative_to("Meshes")).replace("/", "\\")
        require(text.splitlines().count(expected) == 1, "Missing or repeated private model selection")
    require("PROVIDER stock-4.1.1 isa=" + sample["isa"] in text.splitlines()
            and not re.search(r"^OWNERS .* foreign=[1-9]", text, re.M), "Wrong FSMP provider or ownership")
    owners = set(re.findall(r"^WRITE callback=\d+ node=(.*?) world-relative-rest=", text, re.M))
    releases = re.findall(r"^CLEAR reason=not werewolf restored=(\d+) otherOwner=0 neutral=(\d+) writes=(\d+)", text, re.M)
    require(owners == enabled and releases and text.rfind("CLEAR reason=not werewolf") > text.rfind("WRITE callback=")
            and int(releases[-1][0]) + int(releases[-1][1]) == len(enabled)
            and int(releases[-1][2]) > 0, "Incomplete solver transfer or cleanup")
    sample["writes"] = int(releases[-1][2])
    return sample


def inactive_error(traces, enabled):
    """Bound unselected driver motion in the controlled SE pose, including the no-FSMP case."""
    errors = {}
    for series in traces.values():
        for row in series:
            for driver, reading in row["drivers"].items():
                if driver in enabled:
                    continue
                for key in ("nodeZ", "surfaceZ"):
                    shift = abs(reading[key])
                    require(shift < .002, f"Unexpected motion on {driver}/{key}")
                    errors[driver] = max(errors.get(driver, 0.), shift)
    return errors


def matched_player(left, right):
    require(left["run"] != right["run"]
            and all(left[k] == right[k] for k in ("sex", "enabled", "morphs", "skeleton", "probe"))
            and all(left["preview"][k] == right["preview"][k] for k in ("humanValues", "profileId", "actorWeight")),
            "Unmatched gravity runs")
    if left["preview"].get("availability") or right["preview"].get("availability"):
        require(all(left["preview"][k] == right["preview"][k] for k in ("availability", "humanTraits")),
                "Different measured actor traits")


def compare_static(sample, baseline):
    """Compare an inactive selection with an independent plain installation, before skinning."""
    matched_player(sample, baseline)
    actual, plain = sample["evidence"], baseline["evidence"]
    require(not sample["enabled"] and not sample["zero"] and not baseline["zero"]
            and actual["route"] in ("static", "missing-provider") and plain["route"] == "static"
            and not baseline.get("supportFiles") and not plain["modules"]["CLAWStockFsmpMatrixReader"]
            and actual["modules"]["CLAWDistribution"] == plain["modules"]["CLAWDistribution"]
            and sample["files"] == baseline["files"], "Expected the same ordinary body and a static baseline")
    for report in (sample, baseline):
        evidence = report["evidence"]
        require(not evidence["solverSteps"] and not evidence.get("writes")
                and report["samples"].keys() == report["probe"].keys() and report["probe"],
                "Unexpected solver activity or missing surface")
        for name, rows in report["samples"].items():
            probe = report["probe"][name]
            require(probe["indices"] and len(probe["cpu"]) == len(probe["indices"]), "Missing pre-skin positions")
            frames = [row["frame"] for row in rows]
            require(len(frames) >= ROUNDS and frames == sorted(set(frames)), "Insufficient static observations")
    return {"sample": sample["run"], "baseline": baseline["run"],
            "matchingCpuVertices": sum(len(p["indices"]) for p in sample["probe"].values())}


def compare_zero(active, zero):
    return compare_motion(active, zero, damping=False)


def compare_motion(active, control, *, damping):
    """Compare medians relative to the same live parent. Sparse frames cannot prove peak speed."""
    matched_player(active, control)
    pair = (active.get("jointDampingZ", .65), control.get("jointDampingZ", .65))
    tuning = active["evidence"].get("tuning")
    if damping:
        require(pair == (.8, .65) and tuning, "Unmatched vertical damping profiles")
    else:
        require(pair[0] == pair[1], "Unmatched gravity controls")
    require(not active["zero"] and control["zero"] is (not damping) and active["enabled"]
            and active.get("supportFiles") == control.get("supportFiles")
            and tuning == control["evidence"].get("tuning")
            and active["evidence"]["modules"] == control["evidence"]["modules"], "Unmatched gravity runs")
    require(sum(name.endswith(".xml") for name in active["files"]) == 1
            and active["files"].keys() == control["files"].keys()
            and all((digest != control["files"][file]) == file.endswith(".xml")
                    for file, digest in active["files"].items()), "Only the motion XML may differ")
    for report in (active, control):
        steps = report["evidence"]["solverSteps"]
        require(len(steps) >= 3 and steps == sorted(set(steps)) and steps[0] > 0,
                "Missing independent solver steps")
    result = {}
    for driver in active["enabled"]:
        surfaces = ("body", "fur_belly") if driver in BELLY else ("body_CLAWChest", "fur_chest", "fur_belly")
        result[driver] = {}
        for surface in surfaces:
            rows = [report["samples"][surface] for report in (active, control)]
            require(len(rows[0]) == len(rows[1]) >= ROUNDS, "Unmatched observation counts")
            for series in rows:
                frames = [row["frame"] for row in series]
                require(frames == sorted(set(frames)), "Repeated or unordered geometry frames")
            delta = {}
            for key in ("nodeZ", "surfaceZ"):
                readings = [[row["drivers"][driver][key] for row in series] for series in rows]
                require(all(isfinite(v) for series in readings for v in series), "Invalid pose")
                current, prior = map(median, readings)
                delta[key] = current - prior
                if damping:
                    require(max(current, prior) < -.02, f"Missing loaded pose on {surface}/{driver}")
                else:
                    require(delta[key] < -.02, f"No distinct downward shift on {surface}/{driver}")
            result[driver][surface] = delta
    return {"active": active["run"], "baseline" if damping else "zero": control["run"], "differenceGU": result}
