"""Extract a public, path-free receipt from a restored Autotest run.

Keep individual runtime checks (motion, saves, contacts) separate. No launch
or replay operations. Read the queue client's last JSON line after release.
"""
import hashlib
import json
from pathlib import Path


def require(test, message):
    if not test:
        raise ValueError(message)


def normalize(path):
    return path.replace("\\", "/").casefold()


def source_order(profile, expected):
    """Read only the three order files while the source profile is still installed."""
    root = Path(profile["sourceProfile"])

    def lines(key):
        raw = (root / key).read_bytes()
        require(hashlib.sha256(raw).hexdigest() == profile["files"][key], "Changed source " + key)
        return raw.decode("utf-8-sig").splitlines()

    mods = [v[1:] for v in lines("modlist.txt") if v.startswith("+")]
    active = [v[1:] for v in lines("plugins.txt") if v.startswith("*")]
    order = [v for v in lines("loadorder.txt") if v in active]
    require(mods == expected and len(set(mods)) == len(mods), "Changed active mods")
    require(order == active and len(set(active)) == len(active), "Plugin order")
    return dict(modsHighestPriorityFirst=mods, enabledPlugins=active)


def inspect_products(files, packages, installations, mods):
    """Match pinned VFS winners to the archive members of the installed candidate."""
    expected = {}
    require(set(installations) == set(packages) <= set(mods), "Missing product installation")
    for name in reversed(mods):
        if name not in packages:
            continue
        archive = packages[name]
        members = {v["sha256"] for v in archive["members"].values()}
        for path, identity in installations[name].items():
            require(identity in members, "Unshipped installation file " + path)
            expected[normalize(path)] = (name, identity)
    selected = {}
    for row in files:
        key = row.get("winner")
        if key in packages:
            require(row["status"] == "verified", "Unverified product input " + row["path"])
            selected[normalize(row["path"])] = (key, row["sha256"])
    require(expected == selected, "Product installation differs from VFS")
    need = {"claw.esp", "skse/plugins/clawdistribution.dll"}
    if any(archive["edition"].lower() == "vr" for archive in packages.values()):
        need.add("claw - vr body.esp")
    require(need.issubset(selected) and set(packages) == {p for p, _ in selected.values()},
            "Missing product archive")
    return selected


def observation(snapshot):
    """Autotest 0.9 can split a byte-limited response and independently reread each batch."""
    if snapshot.get("schemaVersion") != 3:
        return snapshot["observation"]
    origin, batches = snapshot["byteLimitedObservation"], snapshot["batches"]
    require(not origin["complete"] and len(batches) >= 2, "Unexpected split proof")
    files = []
    for batch in batches:
        row = batch["observation"]
        require(row == batch["recheck"] and row["profile"] == origin["profile"]
                and row["snapshot"] == origin["snapshot"] and row["complete"]
                and row["count"] == len(row["files"]) > 0, "Unstable VFS batch")
        files.extend(row["files"])
    require(len(files) == origin["count"] == len(origin["files"]), "Missing VFS batch")
    for first, last in zip(origin["files"], files, strict=True):
        require(all(first[k] == last[k] for k in ("path", "winner", "real", "archive", "origins")),
                "VFS mapping changed between reads")
    return dict(profile=origin["profile"], count=len(files), files=files, complete=True)


def providers(snapshot, pins):
    expected = {normalize(f["path"]): f for f in snapshot["entries"]}
    rows = observation(snapshot)
    actual = {normalize(f["path"]): f for f in rows["files"]}
    require(rows["complete"] and rows["count"] == len(rows["files"]) == len(actual)
            == len(snapshot["entries"]) and expected.keys() == actual.keys(), "Incomplete VFS audit")
    for request in [*pins, *expected.values()]:
        key = normalize(request["path"])
        require(key in actual, "Missing pin " + key)
        item = actual[key]
        if request.get("absent"):
            require(item["status"] == "not-found" and not item.get("winner"), "Unexpected file " + key)
        else:
            require(item["status"] == "verified" and item.get("winner")
                    and item["sha256"] == request["sha256"]
                    and normalize(item["real"]) == normalize(request["real"]), "Wrong supplier " + key)
    for key in ("claw - obody integration.esp", "claw - physics.esp"):
        require(expected[key].get("absent"), "Retired quest " + key)
    for key in ("claw.esp", "skse/plugins/clawdistribution.dll"):
        require(actual[key]["status"] == "verified", "Missing product file " + key)
    return actual


def receipt(result, scenario):
    client = json.loads(Path(result).read_text(encoding="utf-8-sig").splitlines()[-1])
    root = Path(client["run"])
    state = json.loads((root / "state.json").read_bytes())
    spec = json.loads((root / "scenario.json").read_bytes())
    require(spec == scenario and client["result"] == state["result"] == "passed", "Scenario or outcome")
    require(client["restored"] and state["restored"] and not state["restoreErrors"]
            and state["saveCustody"]["status"] == "unchanged", "Restoration failed")
    require(client["launchMode"] == "queue" and client["launchNoticeClosed"]
            and len(client["launchAttempts"]) == 1, "Missing queue confirmation")
    game = state["gameTermination"]
    require(game["identityVerified"] and game["kind"] == "normal_close" and game["exitCode"] == 0,
            "Unverified or abnormal exit")
    ed = state["gameEdition"]
    if ed == "vr":
        rb = state["rootBuilder"]
        require(rb["phase"] == "restored" and rb["postBootProfileProof"]["verification"] == "accepted",
                "VR profile or Root Builder")
    vfs = state[ed + "SkseDispatch"]["prelaunchVfs"]
    require(vfs["runId"] == root.name and observation(vfs)["profile"] == state["testProfileName"]
            and state["launchLineage"]["status"] == "admitted", "Session identity")
    actual = providers(vfs, state["configuration"]["vfs_pins"])
    require((actual["claw - vr body.esp"]["status"] == "verified") == (ed == "vr"), "Wrong edition")
    for i in range(len(spec["steps"])):
        require((root / f"step-{i:03}.json").is_file(), f"Missing step {i}")
    profile = state["profileOrderInputs"]
    return dict(run=root.name, steps=len(spec["steps"]), edition=ed,
                game=state["launchNotice"]["target"]["gameVersion"],
                profile=Path(profile["sourceProfile"]).name,
                pluginsSha256=profile["files"]["plugins.txt"], vfs=len(actual),
                absent=sum(row["status"] == "not-found" for row in actual.values()),
                distributionSha256=actual["skse/plugins/clawdistribution.dll"]["sha256"],
                restoredPaths=len(state["snapshots"]), scenarioSha256=hashlib.sha256(
                    json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()).hexdigest())
