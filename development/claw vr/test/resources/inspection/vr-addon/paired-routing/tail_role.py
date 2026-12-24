"""Observe stock FSMP ownership without changing its actor or provider settings."""
from math import dist, isfinite
from xml.etree import ElementTree
import re
import time

from prepare import HERE, NPC, key, read, require, sha

PLAYER, PLAYER_BASE, WOLF, ARMOR, ADDON = 0x14, 7, 0xCDD84, 0xCDD86, 0xCDD87
WATCH = ("NPC Root [Root]", "NPC Pelvis [Pelv]", "TailBone02")
OWNER = re.compile(r"^\[HDT-SMP\] (active|inactive) skeleton\b.*"
                   r"\(refr formid ([0-9A-F]{8}), base formid ([0-9A-F]{8})\)", re.I)
ITEM = re.compile(r"^\[HDT-SMP\] -- tracked armor addon .*\(000CDD87\)\[([01])\]/"
                  r".*\(000CDD86\).*?, (has (?:no|active|inactive) physics system)$", re.I)
SKELETON = re.compile(r"^\[HDT-SMP\] \S+ skeleton\b", re.I)
PLAYER_SEX, NPC_SEX = 0, 0
TAIL_BONES = ["Tails", *[f"TailBone{i:02}" for i in range(1, 6)]]
TAIL_XML_SHA256 = "cee93b254b7cc4d894339da4f13459b49a3d99fdd64abda326f4a9a446776610"
TAIL_DIRECTORY = "skse/plugins/hdtskinnedmeshconfigs/claw/"
TAIL_ALIASES = {TAIL_DIRECTORY + name for name in (
    "clawabdomentrial.xml", "clawanatomyfemale.xml", "clawmotionfemale.xml", "clawmotionmale.xml",
)}


def verified_tail_configs(receipt):
    """Read exact installed input sources and corroborate the observed NPC program."""
    prior = receipt["priorRuntimeTailProgram"]
    require(key(prior["path"]) == TAIL_DIRECTORY + "clawabdomentrial.xml"
            and prior["sha256"] == TAIL_XML_SHA256 and prior["bones"] == TAIL_BONES,
            "Historical active alias or tail program changed")
    aliases = {}
    for row in receipt["worldTailFiles"]:
        name = key(row["destination"])
        if not name.endswith(".xml"):
            continue
        require(name in TAIL_ALIASES and name not in aliases, "Unexpected installed tail-program alias")
        require(row["sha256"] == sha(row["source"]) == TAIL_XML_SHA256, "Tail-program bytes changed")
        aliases[name] = row["sha256"]
    require(aliases.keys() == TAIL_ALIASES, "One or more installed tail-program aliases are missing")
    source = next(row["source"] for row in receipt["worldTailFiles"] if key(row["destination"]) == key(prior["path"]))
    rig = ElementTree.parse(source).getroot()
    bones = rig.findall("./bone")
    chain = [(row.get("bodyA"), row.get("bodyB")) for row in rig.findall("./generic-constraint")]
    masses = [float(row.findtext("mass")) for row in bones]
    require(rig.tag == "system" and {row.tag for row in rig} == {"bone", "generic-constraint"}
            and [row.get("name") for row in bones] == TAIL_BONES
            and chain == list(zip(TAIL_BONES, TAIL_BONES[1:]))
            and masses[0] == 0. and all(isfinite(mass) and mass > 0. for mass in masses[1:]),
            "Expected exactly the five linked dynamic tail bones and no other regions")
    return aliases


def number(value):
    return int(value, 16) if isinstance(value, str) else value


def form(value):
    return {"form": f"0x{value:08X}"}


def detail_rows(raw, wanted):
    require(raw.get("completed") is True and raw.get("lossPossible") is False
            and isinstance(raw.get("lines"), list), "Incomplete FSMP diagnostic stream")
    owner = None
    by_owner = {key: [] for key in wanted}
    for index, line in enumerate(raw["lines"], 1):
        require(isinstance(line, str), "Non-text FSMP diagnostic record")
        if SKELETON.match(line):
            header = OWNER.match(line)
            owner = None if header is None else (int(header[2], 16), int(header[3], 16), header[1], index)
            continue
        if owner is None or owner[:2] not in wanted or "(000CDD87)" not in line.upper():
            continue
        item = ITEM.match(line)
        require(item is not None and int(item[1]) == wanted[owner[:2]], "Ambiguous/wrong-sex Body32 provider report")
        by_owner[owner[:2]].append({"actorForm": form(owner[0])["form"], "baseForm": form(owner[1])["form"],
                                   "skeletonState": owner[2].casefold(), "armorState": item[2].casefold(),
                                   "ownerLine": owner[3], "line": index, "original": line})
    return by_owner


def outcome(state, aliases):
    player = state["player"]
    npc = state["npc"]
    has_system = {"has active physics system", "has inactive physics system"}
    if any(row["armorState"] in has_system for row in player["items"]):
        return "player-has-fsmp-system"
    if player["path"]:
        return "player-path-cached-without-proven-system"
    if len(player["items"]) != 1 or player["items"][0]["armorState"] != "has no physics system":
        return "player-registration-not-observed"
    if (len(npc["items"]) == 1
            and npc["items"][0]["armorState"] == "has active physics system"
            and npc["items"][0]["skeletonState"] == "active"
            and aliases.get(key(npc["path"])) == TAIL_XML_SHA256):
        return "player-excluded-npc-active"
    return "npc-active-tail-not-established"


def pair_snapshot(d, actors):
    ids = [form(actor)["form"] for actor in actors]
    data = d.tool("inspect", {"kind": "world_observer", "action": "snapshot", "timeoutMs": 1200,
                               "refs": ids, "actorState": True,
                               "nodes": [{"ref": actor, "name": name, "firstPerson": False}
                                         for actor in ids for name in WATCH]})
    require(data.get("ok") is True and data.get("observerVersion") == "0.2.6"
            and data.get("phase") == "skse_main_thread_task" and data.get("sessionId") == d.anchor["sessionId"]
            and data.get("loadGeneration") == d.anchor["loadGeneration"], "Foreign or unavailable World Observer")
    found = {number(row["identity"]["form"]): row for row in data["refs"]}
    require(set(found) == set(actors) and len(found) == len(data["refs"])
            and found[PLAYER]["identity"]["runtimeHandle"] == d.anchor["runtimeHandle"],
            "Wrong owner observation")
    for actor, base in actors.items():
        require(number(found[actor]["baseForm"]) == base, "Reference changed base")
    return data, found


def optical_routing(d):
    sample = d.results["measurements"]["wolf-topology-raw"]["sample"]
    world, = [entry for entry in sample["views"]["thirdPerson"]["active"] if entry["slot"] == 2]
    require((sample["actor"], sample["base"], sample["race"], sample["sex"]) == (PLAYER, PLAYER_BASE, WOLF, PLAYER_SEX)
            and (world["item"], world["addon"]) == (ARMOR, ADDON)
            and world["modelPath"].casefold().endswith("\\malebodywerewolf_1.nif"),
            "Selected world Body32 model differed")
    provider = next(row for row in read(HERE / "STAGED-INPUTS.json")["tailExactInputs"]["provider"]
                    if row["destination"].casefold() == "skse/plugins/hdtsmp64.dll")
    from skyrim_autotest.mapped_images import observe
    mapped = observe(d.game, {"hdtsmp64.dll": provider["sha256"]}, min(d.end, time.monotonic() + 8),
                     absent_modules=("cbp.dll", "higgs_vr.dll"))
    return {"worldBody32": world, "loadedImages": mapped, "firstPerson": sample["views"]["firstPerson"]}


def scope(d, actors):
    paths = {actor: d.pap("DynamicHDT", "QueryCurrentPhysicsFile", "string", [form(actor), form(ADDON), False])
             for actor in actors}
    raw = d.tool("console", {"action": "exec", "command": "smp detail", "capture": True})
    expected_sexes = {(actor, base): PLAYER_SEX if actor == PLAYER else NPC_SEX
                      for actor, base in actors.items()}
    rows = detail_rows(raw, expected_sexes)
    result = {"raw": raw, "player": {"path": paths[PLAYER], "items": rows[PLAYER, PLAYER_BASE]}}
    for actor, base in actors.items():
        if actor != PLAYER:
            result["npc"] = {"path": paths[actor], "items": rows[actor, base]}
    return result


import json
MORPHS = ("CLAWTorsoBellyRound","CLAWTorsoShoulderGirth","CLAWTorsoGirth","CLAWTorsoLean",
          "CLAWTorsoChestSize","CLAWLegThighGirth","CLAWArmBiceps","CLAWTailLength","CLAWTailFluff")
CLAW_SCRIPT="CLAWDistributionNative"

def actor_read(d,npc,identity,actors,full,save,report):
    who=form(npc)
    target=who['form']
    before,refs=pair_snapshot(d,actors)
    entry=dict(target=target,base=form(actors[npc])["form"],expectedIdentity=identity,
               before=before,phase="second" if full else "first",sameOwnedPair=False)
    report.setdefault("npcClawReadback",[]).append(entry)
    save()
    require(refs[npc]['identity']==identity and all(r['loaded3D'] and not r['disabled'] and not r['deleted']
            and r['cellForm']==refs[PLAYER]['cellForm'] for r in refs.values()),
            "NPC origin changed before CLAW readback")
    require(number(d.pap("Actor","GetRace","race",target=target)["formId"])==WOLF, "Unexpected NPC race")
    def read_target(method,kind,*extra):
        result=d.pap(CLAW_SCRIPT,method,kind,[who,*extra])
        if not ((kind=="string" and isinstance(result,str))
                or (kind=="float" and type(result) in (float,int) and isfinite(result))
                or (kind=="int" and type(result) is int)
                or (kind=="bool" and type(result) is bool)
                or (kind=="string[]" and type(result) is list and all(type(x)is str for x in result))):
            raise ValueError("Unusable typed response: "+method)
        return result
    def state():
        return dict(status=read_target("GetStatus","int"), pattern=read_target("GetAppliedCoatPattern","string"),
                    patternStatus=read_target("GetCoatPatternStatus","string"))
    entry['start']=state()
    save()
    entry['details']={}
    for method,kind in (('GetMorphFamily','string'),('GetAssigned','string'),('GetLastError','string'),
                     ('GetAppearanceStatus','string'),('GetHumanWeight','float'),('GetBeastWeight','float')):
        entry['details'][method]=read_target(method,kind)
    entry['ownMorphs']={}
    for name in MORPHS:
        own=read_target('GetOwnMorph','float',name)
        stored=d.pap('NiOverride','GetBodyMorph','float',[who,name,'CLAW.Distribution'])
        require(type(stored) in (int,float) and isfinite(stored),"Invalid RaceMenu observation")
        entry['ownMorphs'][name]=dict(claw=own,raceMenu=stored,agree=abs(own-stored)<=1e-5)
    save()
    if full:
        requested=read_target("RequestCoatSurfaceAudit","bool")
        entry["surfaceAuditQueued"]=requested
        if requested:
            end=time.monotonic()+4
            while time.monotonic()<end:
                chunks=read_target("GetCoatSurfaceAuditChunks","string[]")
                if chunks:
                    audit=json.loads(''.join(chunks))
                    require(audit["schema"]==1 and 0<=audit["ageMs"]<=2000 and type(audit["surfaces"])is list,
                            "Stale CLAW surface audit")
                    entry['surfaceAudit']=audit
                    break
                time.sleep(.12)
    entry['end']=state()
    require(number(d.pap("Actor","GetRace","race",target=target)["formId"])==WOLF, "NPC race changed during read")
    after,current=pair_snapshot(d,actors)
    entry['after']=after
    require(after['sampleId']>before['sampleId'] and all(current[a]['identity']==refs[a]['identity']
        and current[a]['loaded3D'] and not current[a]['disabled'] and not current[a]['deleted']
        and current[a]['cellForm']==refs[a]['cellForm'] for a in actors),"NPC or player changed during readback")
    entry['sameOwnedPair']=True
    entry['stable']=entry['start']==entry['end']
    entry['nonzeroConfirmed']=[name for name,x in entry['ownMorphs'].items() if
        entry['stable'] and entry['start']['status']==2 and x['agree'] and abs(x['claw'])>1e-5]
    if 'surfaceAudit' in entry:
        audit=entry['surfaceAudit']; decision=audit.get('coatDecision') or {}
        visible=[i for i in audit["surfaces"] if i['name'].lower() in ('body','body_clawchest','fur_chest','head')]
        entry['matchedGeometryNames']=[i['name'] for i in visible if i.get('healthyLease') is True and
            i.get('managed') is True and i.get('diffuseResource') and key(i['diffusePath'])==key(i['diffuseResource'])]
        # A fallback pattern has no regional coatDecision. Preserve this distinction.
        entry['regionalDecisionMatches']=bool(entry['stable'] and audit.get('leaseRootCurrent')
            and decision.get('pattern')==entry['start']['pattern'] and entry['matchedGeometryNames'])
        entry['sampledCurrentCoat']=entry['regionalDecisionMatches']
        if not decision and entry['stable'] and 'automatic fallback pool' in entry['start']['patternStatus']:
            files = read(HERE / "STAGED-INPUTS.json")["stagedFiles"]
            catalog, = (item for item in files if key(item["destination"]) == "skse/plugins/claw/coatlibrary.xml")
            require(sha(catalog["source"]) == catalog["sha256"], "The actor coat catalog changed")
            entry['fallbackMatches']=verify_fallback(audit, entry["start"]["pattern"], catalog["source"])
            entry['sampledCurrentCoat']=bool(entry['fallbackMatches'])
    save()
    return entry


def measure(d):
    path = d.session.dir / "CLAW-VR-PLAYER-NPC-TAIL-ROUTING.json"
    report = {"schema": "claw-vr-player-npc-tail-routing/1", "id": d.session.state["id"],
              "game": d.game, "firstPersonArchiveStatic": True, "fixturePlaced": False,
              "playerSex": PLAYER_SEX, "npcSex": NPC_SEX,
              "solverMotionMeasured": False, "samples": []}

    def save():
        d.atomic_json(path, report)

    save()
    npc, base, identity = None, None, None
    try:
        aliases = verified_tail_configs(read(HERE / "STAGED-INPUTS.json"))
        report["pinnedTailAliases"] = aliases
        report["route"] = optical_routing(d)
        report["playerBeforeNpc"] = scope(d, {PLAYER: PLAYER_BASE})
        save()
        player_before = report["playerBeforeNpc"]["player"]
        require(not player_before["path"] and len(player_before["items"]) == 1
                and player_before["items"][0]["armorState"] == "has no physics system",
                "Static male player registration baseline not established")
        index = d.pap("Game", "GetModByName", "int", [NPC])
        require(0 < index < 0xFE and d.pap("Game", "GetModName", "string", [index]) == NPC,
                "Fixture ESP did not load at its claimed index")
        lookup = d.tool("papyrus", {"action": "call", "script": "Game", "function": "GetFormFromFile",
                                   "args": [0x800, NPC], "timeoutMs": 5000})
        require(lookup.get("called") is True and lookup.get("returnedType", "").casefold() in {"form", "actorbase"},
                "Could not resolve fixture actor base")
        base = number(lookup["returned"]["formId"])
        require(base == (index << 24 | 0x800) and d.pap("ActorBase", "GetSex", "int", target=form(base)["form"]) == NPC_SEX
                and d.pap("ActorBase", "GetWeight", "float", target=form(base)["form"]) == 50.,
                "Unexpected actor-base record")
        census = d.tool("inspect", {"kind": "refs", "formType": "Actor", "radius": 0, "limit": 1024})
        require(census.get("truncated") is False and census.get("count") == census.get("returned") == len(census["refs"]),
                "Pre-spawn census was not complete")
        created = d.change("ObjectReference", "PlaceAtMe", "objectreference", [form(base), 1, False, False],
                           target=form(PLAYER)["form"])
        reference = number(created["formId"])
        require(0xFF000000 <= reference < 0xFFFFFFFF
                and all(number(row["formId"]) != reference for row in census["refs"]),
                "Fixture did not allocate a fresh reference")
        npc = reference
        actors = {PLAYER: PLAYER_BASE, npc: base}
        target = form(npc)["form"]
        report["fixture"] = {"reference": target, "base": form(base)["form"], "placed": created}
        save()
        first = d.poll("claw-tail-pair-npc-loaded", lambda: pair_snapshot(d, actors)[1][npc],
                       lambda row: row["loaded3D"] is True, 7., .25)
        identity = first["identity"]
        require(number(d.pap("Actor", "GetRace", "race", target=target)["formId"]) == WOLF
                and d.pap("Actor", "IsDead", "bool", target=target) is False
                and d.pap("Actor", "IsInCombat", "bool", target=target) is False,
                "Expected a living stationary werewolf fixture")
        d.change("Actor", "SetRestrained", "none", [True], target=target)
        d.change("ObjectReference", "MoveTo", "none", [form(PLAYER), 40., 92., 0., False], target=target)
        report["fixturePlaced"] = True
        for _ in range(6):
            before, refs = pair_snapshot(d, actors)
            require(refs[npc]["identity"] == identity
                    and all(row["loaded3D"] is True for row in refs.values())
                    and refs[npc]["cellForm"] == refs[PLAYER]["cellForm"],
                    "Both wolves need loaded third-person roots in the same world")
            states = scope(d, actors)
            after, current = pair_snapshot(d, actors)
            require(after["sampleId"] > before["sampleId"] and all(
                        current[a]["identity"] == refs[a]["identity"] and current[a]["loaded3D"] is True
                        and current[a]["cellForm"] == refs[a]["cellForm"] for a in actors),
                    "FSMP query was not bracketed by the same two actors")
            root = {number(row["form"]): row for row in after["nodes"]
                    if row["name"] == WATCH[0] and row["status"] == "available"}
            require(set(root) == set(actors) and all(root[a]["identity"] == current[a]["identity"] for a in actors),
                    "The exact world scene roots were unavailable")
            a, b = (root[x]["world"]["translation"] for x in actors)
            states.update(before=before, after=after, rootSeparationGU=dist(a, b), verdict=outcome(states, aliases),
                          npcConfigSha256=aliases.get(key(states["npc"]["path"])))
            report["samples"].append(states)
            separate = states["rootSeparationGU"] > 15.
            recent = report["samples"][-2:]
            if separate and len(recent) == 2 and all(item["rootSeparationGU"] > 15. for item in recent) and (
                    states["verdict"] == recent[0]["verdict"] != "npc-active-tail-not-established"):
                break
            save()
            time.sleep(.65)
        last = report["samples"][-2:]
        report["verdict"] = last[-1]["verdict"] if len(last) == 2 and (
             last[0]["verdict"] == last[1]["verdict"] and all(item["rootSeparationGU"] > 15. for item in last)
        ) else "inconclusive-owned-pair"
        save()
        for full in (False, True):
            if full: time.sleep(1.0)
            actor_read(d,npc,identity,actors,full,save,report)
        require(report["verdict"]=="player-excluded-npc-active","Two proven independent systems required")
    except Exception as error:
        report["diagnosticError"] = str(error)
        raise
    finally:
        if npc is not None:
            try:
                _, refs = pair_snapshot(d, {PLAYER: PLAYER_BASE, npc: base})
                require(identity is not None and refs[npc]["identity"]==identity,"Refuse cleanup on changed actor identity")
                if refs[npc]["loaded3D"] is True:
                    d.change("ObjectReference", "Disable", "none", [False], target=form(npc)["form"])
                report["fixtureDisabled"] = d.pap("ObjectReference", "IsDisabled", "bool", target=form(npc)["form"])
                require(report["fixtureDisabled"] is True, "Disposable NPC disable unavailable")
            finally:
                save()
        save()


def returned(d):
    path = d.session.dir / "CLAW-VR-PLAYER-NPC-TAIL-RETURNED.json"
    check = d.poll("claw-tail-returned-fsmp", lambda: scope(d, {PLAYER: PLAYER_BASE}),
                   lambda row: not row["player"]["path"] and not row["player"]["items"], 8.)
    d.atomic_json(path, check)

def verify_fallback(audit, pattern, catalog):
    """Test fallback against the entire installed pattern. Never infer skin or hair transfer here."""
    require(audit.get("leaseRootCurrent") is True and audit["schema"]==1 and 0 <= audit["ageMs"] <= 2000
            and not audit.get("coatDecision"), "Not a current fallback coat")
    library, identifier = pattern.split("/")
    require(library == "elegant-2k-2.1", "Unknown coat catalog")
    root = ElementTree.parse(catalog).getroot()
    choice, = (p for p in root.find("Patterns") if p.attrib["id"] == identifier)
    textures = {k.attrib["name"]: key(k.attrib["path"]) for k in choice}
    expected = {s.attrib["name"].casefold(): textures[s.attrib["texture"]] for s in root.find("Surfaces")}
    expected["body_clawchest"] = expected["head"]
    actual = {}
    for row in audit["surfaces"]:
        if not row["managed"]:
            continue
        n = row["name"].casefold()
        require(n not in actual and row.get("healthyLease") is True and row.get("diffuseResource")
                and key(row["diffusePath"]) == key(row["diffuseResource"]), "Invalid surface " + n)
        actual[n] = key(row["diffuseResource"])
    require(actual and actual == expected, "Unexpected fallback surface set or resource")
    return sorted(actual)
