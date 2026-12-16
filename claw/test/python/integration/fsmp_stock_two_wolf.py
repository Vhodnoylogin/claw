"""Two-wolf diagnostic for the owned CLAW TEST SE capture. No standalone launch."""

from contextlib import contextmanager
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import time
from unittest.mock import patch

FIXTURE = "test_CLAW - Physics Probe.esp"
FIXTURE_SHA = "e0225fa32d6e36df519719e9d7a7a952d2e2ec178537e3f64e7aaef6cad61ebe"
PLAYER = "0x00000014"
CELL = "0x00032AE7"
WOLF_RACE = "0x000CDD84"
ADDON = "0x000CDD87"
ANATOMY_XML = "SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWAnatomyFemale.xml"
TAIL_XML = "SKSE/Plugins/hdtSkinnedMeshConfigs/CLAW/CLAWMotionFemale.xml"
ANATOMY_SHA = "cbd9d4f4d9922db86ee6a2756fb0c17185b8e2eefe32c902899ef81d7a9a145e"
TAIL_SHA = "cee93b254b7cc4d894339da4f13459b49a3d99fdd64abda326f4a9a446776610"
MESH = "meshes/actors/werewolfbeast/character assets/"
NIF_SHA = "289fe7317e1404612ea5ffcc21fcb0c4167f438d68466a1447d86c57ad2e812c"
TRI_SHA = "cc6c2b4cce31a2de46d3899d734f4bffeba295aa381a172f0147eb450347ed06"
ROLES = (
    "CLAW Belly Motion", "CLAW Belly Lower Motion", "NPC L Breast P1", "NPC R Breast P1",
)
SPINE = "NPC Spine [Spn0]"
OVERLAP_DISTANCE = 12.
SEPARATION = 95.
OWNERS = re.compile(
    r"\bOWNERS actor=([0-9a-f]{8}) step=(\d+) accepted=([01]) owned=(\d+) foreign=(\d+)",
    re.I,
)
WRITE = re.compile(r"\bWRITE callback=(\d+) .*?\bnode=(.*?) +world-relative-rest=")
ACTOR = re.compile(r"\bactor=([0-9a-f]{8})\b", re.I)
GUARD_SECONDS = 85


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def stage_fixture(configuration, targets, fixture_path):
    """Extend the parent's exact staged VFS inputs before its receipt/configuration save."""
    check = {
        **{MESH + f"{prefix}_{i}.nif": NIF_SHA for prefix in
           ("femalebodywerewolf", "femaleplayerwerewolf") for i in (0, 1)},
        MESH + "femalebodywerewolf.tri": TRI_SHA,
        ANATOMY_XML.casefold(): ANATOMY_SHA,
        TAIL_XML.casefold(): TAIL_SHA,
    }
    for name, expected in check.items():
        require(targets.get(name, {}).get("sha256") == expected,
                f"Missing required female NPC/player input pin: {name}")
    require(configuration.get("game_edition") == "se", "Require the stock 4.1.1 anatomy route in SE")
    path = Path(fixture_path).resolve()
    require(path.is_file() and digest(path) == FIXTURE_SHA, "Two-wolf fixture ESP hash differs")
    row = {"source": str(path), "destination": FIXTURE, "sha256": FIXTURE_SHA}
    require(FIXTURE.casefold() not in targets, "Two-wolf fixture already in the staged target list")
    configuration["staged_plugins"].append(row)
    targets[FIXTURE.casefold()] = row
    return row


@contextmanager
def temporary_profile_fixture():
    """Append the staged fixture to the owned copy only, before MO2 opens."""
    from skyrim_autotest import copied_profile

    apply = copied_profile.apply

    def apply_with_fixture(session, configuration, *, source_order=None):
        result = apply(session, configuration, source_order=source_order)
        state = session.state
        require(result is not None and state.get("preflight", {}).get("profile") == "CLAW TEST SE"
                and not state.get("game") and not state.get("borrowedMO2"),
                "Two-wolf fixture needs fresh copied TEST SE profile preparation")
        profile = Path(state["testProfile"])
        source = Path(configuration["profiles"])
        require(profile.parent.resolve() == source.resolve()
                and profile.name == "Autotest-" + state["id"] and not profile.is_symlink(),
                "Fixture target is not the owned profile")
        require(any(Path(row["destination"]).name == FIXTURE and row["sha256"] == FIXTURE_SHA
                    for row in state.get("stagedPlugins", ())),
                "Two-wolf fixture lack of owned staging receipt")
        before = {name: (profile / name).read_bytes() for name in copied_profile.FILES}
        preimages = {name: sha256(data).hexdigest() for name, data in before.items()}
        after = copied_profile.project_additive(before, source_sha256=preimages, mods=[], plugins=[FIXTURE])
        proof = state["twoWolfOwnedFixture"] = {
            "profile": str(profile), "plugin": FIXTURE, "sha256": FIXTURE_SHA,
            "preimages": preimages, "readback": {},
        }
        session.save()
        for name in ("plugins.txt", "loadorder.txt"):
            path = profile / name
            copied_profile._atomic(path, after[name])
            actual = digest(path)
            require(actual == sha256(after[name]).hexdigest(), f"Fixture profile readback differs: {name}")
            proof["readback"][name] = actual
        require(digest(profile / "modlist.txt") == preimages["modlist.txt"], "Copied modlist changed")
        session.save()
        return result

    with patch.object(copied_profile, "apply", apply_with_fixture):
        yield


def form(value):
    if isinstance(value, dict):
        value = value.get("form", value.get("formId"))
    if type(value) is int:
        return f"0x{value:08X}"
    try:
        return f"0x{int(str(value), 16):08X}"
    except ValueError:
        return None


def log_cursor(path):
    require(path.is_file(), f"Missing process log: {path.name}")
    return path.stat().st_size


def log_tail(path, offset):
    with path.open("rb") as source:
        require(path.stat().st_size >= offset, f"Process log truncated: {path.name}")
        source.seek(offset)
        payload = source.read(2 * 1024 * 1024 + 1)
    require(len(payload) <= 2 * 1024 * 1024, f"Process log window is too large: {path.name}")
    return payload.decode("utf-8", errors="replace")


def aliases_from_log(lines, role):
    alias = re.compile(r"(?:hdtSSEPhysics_AutoRename_Armor_[0-9A-F]{8} )?" + re.escape(role) + r"$", re.I)
    edges = [line.split("OK: constraint between object ", 1)[1].split(" /", 1)[0]
             for line in lines.splitlines() if "OK: constraint between object " in line]
    return sorted({endpoint.strip() for edge in edges for endpoint in edge.split(" <-> ")
                   if alias.fullmatch(endpoint.strip())})


def parse_events(data):
    owners, writes = [], []
    for line in data.splitlines():
        owner, write = OWNERS.search(line), WRITE.search(line)
        if owner:
            actor, step, accepted, count, foreign = owner.groups()
            owners.append({"actor": form(actor), "step": int(step), "accepted": accepted == "1",
                           "owned": int(count), "foreign": int(foreign)})
        if write:
            actor_match = ACTOR.search(line)
            writes.append({"actor": form(actor_match[1]) if actor_match else None,
                           "step": int(write[1]), "role": write[2].strip(), "line": line})
    return owners, writes


def role_events(data, player, *, positive):
    owners, writes = parse_events(data)
    valid = all(item["actor"] == player for item in owners + writes)
    qualifying = [row for row in owners if row["accepted"] == positive
                  and row["foreign"] >= len(ROLES)
                  and (row["owned"] >= len(ROLES) if positive else row["owned"] == 0)]
    steps = {row["step"] for row in qualifying}
    roles = {row["role"] for row in writes if row["step"] in steps}
    return (valid and (set(ROLES) <= roles if positive else len(steps) >= 2 and not writes),
            {"owners": owners, "writes": writes})


class Probe:
    def __init__(self, capture, reader_log):
        self.capture = capture
        self.papyrus = capture.papyrus
        self.reader = Path(reader_log)
        self.fsmp = self.reader.with_name("hdtsmp64.log")
        self.player = form(getattr(capture, "player", PLAYER))
        require(self.player == PLAYER, "Player scope must resolve to reference 0x14")
        self.case = {"status": "started", "player": self.player, "observations": [],
                     "toggleReceipts": [], "windows": {}}
        self.target = capture.session.dir / "claw-two-wolf-ownership.json"
        require(not self.target.exists(), "Duplicate two-wolf phase in one game")
        self.end = time.monotonic() + GUARD_SECONDS - 12
        self.baseline = {}
        self.last_sample = -1
        self.npc = None
        self.npc_enabled = False
        self.npc_frozen = False
        self.npc_ghost = None
        self.player_position = None
        self.player_xml_dirty = False
        self.names = {}
        self.disabled = {}
        self.save()

    def save(self):
        self.capture.atomic_json(self.target, self.case)

    def poll(self, read, accept, seconds, message):
        until = min(self.end, time.monotonic() + seconds)
        while time.monotonic() < until:
            result = read()
            if accept(result):
                return result
            time.sleep(.15)
        raise RuntimeError(message)

    def resolve(self, local):
        record = self.papyrus("Game", "GetFormFromFile", [local, FIXTURE], "form")
        value = form(record.get("formId")) if isinstance(record, dict) else None
        require(value and int(value, 16) & 0xFFFFFF == local,
                f"Missing or incompatible regular fixture plugin form {local:06X}")
        return value

    def observe(self, label, actors, names=(), *, save=True):
        raw = self.capture.tool("inspect", {
            "kind": "world_observer", "actors": True, "refs": actors,
            "nodes": [{"ref": actor, "name": name, "firstPerson": False}
                      for actor, name in names],
        })
        if save:
            self.case["observations"].append({"label": label, "raw": raw})
            self.save()
        return raw

    def rows(self, value, actors):
        rows = {form(row.get("identity", {}).get("form", row.get("form"))): row
                for row in value.get("refs", ())}
        require(value.get("ok") is True and set(rows) == set(actors)
                and len(value["refs"]) == len(actors), "Actor query did not return the exact requested references")
        return rows

    def identity(self, raw, actor, *, loaded=True):
        row = self.rows(raw, [self.player, self.npc])[actor]
        meta = row.get("actor", {})
        key = row.get("identity", {})
        root = row.get("rootIdentity", {})
        require(row.get("status") == "available" and row.get("deleted") is False
                and row.get("disabled") is (not loaded) and row.get("loaded3D") is loaded
                and form(row.get("cellForm")) == CELL, f"Unexpected lifecycle state: {actor}")
        if actor == self.npc:
            require(key.get("sourcePlugin", "").casefold() == FIXTURE.casefold()
                    and key.get("localFormId", "").casefold() == "0x00000900"
                    and form(row.get("baseForm")) == self.case["npcBase"],
                    "NPC is not the exact owned fixture")
        if loaded:
            require(form(meta.get("race")) == WOLF_RACE and meta.get("sex") == 1
                    and type(key.get("runtimeHandle")) is int and key["runtimeHandle"] > 0
                    and key.get("loadGeneration") == raw.get("loadGeneration")
                    and root.get("firstPerson") is False and root.get("sampledRootToken", 0) > 0,
                    f"Missing female wolf root identity: {actor}")
            identity = (key, root)
            previous = self.baseline.setdefault(actor, identity)
            require(previous == identity, f"Actor/root generation changed: {actor}")
        return row

    def actors(self, label, *, names=True, npc_loaded=True):
        actors = [self.player, self.npc]
        queries = [(actor, SPINE) for actor in actors] if npc_loaded else []
        if names:
            queries.extend((actor, name) for actor in actors for name in self.names.get(actor, {}).values())
        raw = self.observe(label, actors, queries)
        self.identity(raw, self.player)
        self.identity(raw, self.npc, loaded=npc_loaded)
        sample = raw.get("sampleId")
        require(type(sample) is int and sample > self.last_sample, "Replayed/nonadvancing actor sample")
        self.last_sample = sample
        return raw

    def get_names(self):
        actors = [self.player, self.npc]
        log = log_tail(self.fsmp, 0)
        choices = {role: aliases_from_log(log, role) for role in ROLES}
        if not all(0 < len(items) <= 8 for items in choices.values()):
            return None
        names = {}
        for actor in actors:
            raw = self.observe("resolve-live-fsmp-aliases", actors,
                               [(actor, name) for items in choices.values() for name in items], save=False)
            self.identity(raw, actor)
            present = {row["name"] for row in raw.get("nodes", ()) if row.get("status") == "available"}
            discovered = {role: present.intersection(choices[role]) for role in ROLES}
            if not all(len(items) == 1 for items in discovered.values()):
                return None
            names[actor] = {role: next(iter(items)) for role, items in discovered.items()}
        return names

    def toggle(self, actor, on, label, names=None):
        self.actors(label + "-before")
        names = names or list(self.names[actor].values())
        bits = self.papyrus("DynamicHDT", "TogglePhysics", [{"form": actor}, names, on], "bool[]", write=True)
        require(type(bits) is list and len(bits) == len(names) and all(type(bit) is bool for bit in bits),
                "FSMP returned no complete typed toggle state")
        if on:
            self.disabled.pop(actor, None)
        else:
            self.disabled[actor] = [name for name, bit in zip(names, bits) if bit]
        self.case["toggleReceipts"].append({"actor": actor, "on": on, "label": label,
                                             "names": names, "previous": bits})
        self.save()
        self.actors(label + "-after")
        return bits

    def query_xml(self, actor):
        path = self.papyrus("DynamicHDT", "QueryCurrentPhysicsFile",
                            [{"form": actor}, {"form": ADDON}, False], "string")
        require(isinstance(path, str) and bool(path), f"No physics XML readback for {actor}/{ADDON}")
        return path

    def require_xml(self, actual, expected, actor):
        require(actual.replace("\\", "/").casefold() == expected.replace("\\", "/").casefold(),
                f"Unexpected physics XML for {actor}/{ADDON}: {actual!r}, expected {expected!r}")

    def reload_player_xml(self, expected, label):
        self.actors(label + "-before")
        original = self.case["actorXml"]
        npc_before = self.query_xml(self.npc)
        self.require_xml(npc_before, original[self.npc], self.npc)
        self.player_xml_dirty = True
        completed = self.papyrus("DynamicHDT", "ReloadPhysicsFile",
                                 [{"form": self.player}, {"form": ADDON}, expected, False, False],
                                 "bool", write=True)
        receipt = {"label": label, "actor": self.player, "armorAddon": ADDON, "requested": expected,
                   "persist": False, "returned": completed, "npcBefore": npc_before}
        self.case.setdefault("reloadReceipts", []).append(receipt)
        self.save()
        require(completed is True, "Stock FSMP declined the player-only XML replacement")
        receipt["playerAfter"] = self.query_xml(self.player)
        receipt["npcAfter"] = self.query_xml(self.npc)
        self.require_xml(receipt["playerAfter"], expected, self.player)
        self.require_xml(receipt["npcAfter"], original[self.npc], self.npc)
        self.player_xml_dirty = expected != original[self.player]
        self.actors(label + "-after")
        self.save()

    def window(self, label, *, positive):
        offset = log_cursor(self.reader)
        distances = []

        def sample():
            distances.append(self.spine_distance(self.actors(label)))
            data = log_tail(self.reader, offset)
            okay, records = role_events(data, self.player, positive=positive)
            self.case["windows"][label] = {"offset": offset, "raw": data,
                                            "spineDistancesGU": distances, **records}
            self.save()
            return okay

        self.poll(sample, bool, 9, f"No actor-attributed reader evidence for {label}")

    def spines(self, raw):
        spines = {form(row["form"]): row["world"]["translation"] for row in raw.get("nodes", ())
                  if row.get("name") == SPINE and row.get("status") == "available"}
        require(set(spines) == {self.player, self.npc}, "Missing two live spine anchors")
        return spines

    def spine_distance(self, raw):
        spines = self.spines(raw)
        return math.dist(spines[self.player], spines[self.npc])

    def close_marks(self):
        placement = self.case["placement"] = {"overlapThresholdGU": OVERLAP_DISTANCE, "attempts": []}
        raw = self.actors("overlap-position-baseline")
        best = math.inf
        for _ in range(3):
            rows = self.rows(raw, [self.player, self.npc])
            spines = self.spines(raw)
            difference = [a - b for a, b in zip(spines[self.player], spines[self.npc], strict=True)]
            x, y, _ = rows[self.npc]["position"]
            self.capture.pose(self.npc, [x + difference[0], y + difference[1], rows[self.player]["position"][2]],
                              self.case["heading"])
            distances = []
            for _ in range(3):
                raw = self.actors("overlap-position-confirmation")
                distances.append(self.spine_distance(raw))
                time.sleep(.08)
            placement["attempts"].append(distances)
            self.save()
            if max(distances) <= OVERLAP_DISTANCE:
                placement["initialScope"] = "spine-overlap"
                return
            if min(distances) >= best:
                break
            best = min(distances)

        x, y, z = self.player_position
        self.capture.pose(self.npc, [x, y + SEPARATION, z], self.case["heading"])
        self.capture.pose(self.player, self.player_position, self.case["heading"])
        raw = self.actors("fallback-same-heading-separation")
        distance = self.spine_distance(raw)
        require(40. <= distance <= 160., "Fallback wolves did not reach controlled separation")
        placement.update(initialScope="same-heading-separated", fallbackDistanceGU=distance)
        self.save()

    def ghost_fixture(self):
        try:
            original = self.papyrus("Actor", "IsGhost", [], "bool", self.npc)
        except RuntimeError as error:
            self.case["ghost"] = {"status": "unavailable", "reason": str(error)}
            self.save()
            return
        require(type(original) is bool, "Unreadable original fixture ghost state")
        self.npc_ghost = original
        if not original:
            self.papyrus("Actor", "SetGhost", [True], "none", self.npc, write=True)
        require(self.papyrus("Actor", "IsGhost", [], "bool", self.npc) is True,
                "Fixture ghost state did not read back")
        self.case["ghost"] = {"original": original, "verified": True}
        self.save()

    def restore(self):
        if self.capture.data.get("unknownMutation") or not self.npc_enabled:
            return
        self.end = time.monotonic() + 12
        if self.player_xml_dirty:
            self.reload_player_xml(self.case["actorXml"][self.player], "cleanup-restore-player-xml")
        for actor, names in tuple(self.disabled.items()):
            if names:
                self.toggle(actor, True, "cleanup-restore", names)
        self.actors("cleanup-before-npc-disable")
        self.papyrus("ObjectReference", "Disable", [False], "none", self.npc, write=True)
        self.npc_enabled = False
        self.poll(lambda: self.observe("cleanup-npc-disabled", [self.player, self.npc]),
                  lambda raw: self.rows(raw, [self.player, self.npc])[self.npc].get("disabled") is True,
                  4, "Fixture NPC disable was not confirmed")
        if self.npc_frozen:
            self.papyrus("Actor", "SetDontMove", [False], "none", self.npc, write=True)
        if self.npc_ghost is False:
            self.papyrus("Actor", "SetGhost", [False], "none", self.npc, write=True)
            require(self.papyrus("Actor", "IsGhost", [], "bool", self.npc) is False,
                    "Fixture original ghost state did not restore")
        if self.player_position is not None:
            self.capture.pose(self.player, self.player_position, self.case["heading"])
        self.case["cleanup"] = "exact fixture disabled"
        self.save()

    def execute(self):
        self.npc, self.case["npcBase"] = self.resolve(0x900), self.resolve(0x800)
        self.case["npc"] = self.npc
        initial = self.actors("initially-disabled-npc", names=False, npc_loaded=False)
        player = self.rows(initial, [self.player, self.npc])[self.player]
        self.player_position = player["position"]
        x, y, z = self.player_position
        self.case["heading"] = math.degrees(player["anglesRadians"][2]) % 360
        self.capture.pose(self.npc, [x, y + SEPARATION, z], self.case["heading"])
        self.papyrus("ObjectReference", "Enable", [False], "none", self.npc, write=True)
        self.npc_enabled = True
        self.poll(lambda: self.observe("load-npc", [self.player, self.npc]),
                  lambda raw: self.rows(raw, [self.player, self.npc])[self.npc].get("loaded3D") is True,
                  7, "Fixture NPC model did not load")
        self.actors("npc-loaded", names=False)
        self.papyrus("Actor", "SetRestrained", [True], "none", self.npc, write=True)
        self.papyrus("Actor", "SetDontMove", [True], "none", self.npc, write=True)
        self.npc_frozen = True
        self.ghost_fixture()
        for actor in (self.player, self.npc):
            path = self.query_xml(actor)
            self.require_xml(path, ANATOMY_XML, actor)
            self.case.setdefault("actorXml", {})[actor] = path

        self.names = self.case["roleAliases"] = self.poll(
            self.get_names, bool, 8, "Player/NPC exact FSMP aliases not present under both roots")
        self.save()
        require(self.toggle(self.npc, False, "verify-npc-registration") == [True] * len(ROLES),
                "NPC did not own four originally dynamic FSMP roles")
        require(self.toggle(self.npc, True, "restore-npc-registration") == [False] * len(ROLES),
                "NPC four-role re-enable could not be proved")

        self.close_marks()
        self.window("both-dynamic", positive=True)
        self.reload_player_xml(TAIL_XML, "isolate-npc-only")
        time.sleep(.55)
        self.window("npc-only-player-disabled", positive=False)
        self.reload_player_xml(self.case["actorXml"][self.player], "restore-player-roles")
        self.names = self.case["restoredRoleAliases"] = self.poll(
            self.get_names, bool, 8, "Player/NPC exact FSMP aliases unavailable after restoring XML")
        self.window("both-dynamic-again", positive=True)
        placement = self.case["placement"]
        placement["overlapThroughoutProof"] = placement["initialScope"] == "spine-overlap" and all(
            max(row["spineDistancesGU"]) <= OVERLAP_DISTANCE for row in self.case["windows"].values())
        self.save()


def run(capture, current_log_path, *, player_mark=None):
    """Execute before return to human, optionally without first doing solo photography."""
    require(capture.session.state.get("twoWolfOwnedFixture", {}).get("sha256") == FIXTURE_SHA,
            "No proved temporary two-wolf fixture profile")
    old_scene_end = capture.end
    capture.session.phase("CLAW two-wolf FSMP actor ownership", GUARD_SECONDS)
    capture.end = max(capture.end, time.monotonic() + GUARD_SECONDS)
    probe = Probe(capture, current_log_path)
    try:
        if player_mark is not None:
            position, heading = player_mark
            capture.pose(PLAYER, position, heading)
            probe.case["pairOnlyMark"] = {"position": list(position), "headingDegrees": heading}
            probe.save()
        probe.execute()
        probe.case["status"] = "actor-isolation-observed"
    except Exception as error:
        probe.case.update(status="not-accepted", error=str(error))
        raise
    finally:
        try:
            probe.restore()
        except Exception as error:
            probe.case["cleanup"] = {"status": "uncertain", "reason": str(error)}
            if probe.case["status"] == "actor-isolation-observed":
                probe.case["status"] = "not-accepted"
                raise
        finally:
            probe.save()
            capture.end = max(old_scene_end, time.monotonic() + 45.)
    return probe.case
