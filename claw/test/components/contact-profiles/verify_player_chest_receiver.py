"""Admit a typed CBPC receiver observation before using a contact result."""

from dataclasses import dataclass

from stage_player_contact import require
from cbpc_event_readback import Audience, VR_CHEST_EVENT_SCHEMA, _score_holds, matches_snapshot


SCHEMA = "claw-vr-cbpc-chest-receiver/1"
RECEIVER_NODE = "CLAWContactChestReceiver"
SKIN_CARRIER = "NPC Spine2 [Spn2]"
MODEL_PATH = "actors/werewolfbeast/character assets/femalebodywerewolf_1.nif"
BODY_TRI = "actors/werewolfbeast/claw/firstperson/female/body.tri"
HOLDS = ("unattachedNear", "nearBefore", "far", "nearAfter", "nearDetached")
SUBJECT_KEYS = ("actor", "base", "race", "cell", "runtimeHandle", "loadGeneration",
                "modelGeneration", "bodyClone", "armor", "addon")
IDENTITY_KEYS = ("root", "receiver", "parent")
FLOAT32_MAX = 3.4028234663852886e38


@dataclass(frozen=True)
class Checkpoint:
    process: tuple
    lifecycle: int
    sequence: int
    time_ns: int
    nonce: str
    subject: tuple
    paths: tuple
    registration: str
    write_sequence: int


def positive_integer(value):
    return type(value) is int and value > 0


def token(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 128


def transform(value):
    def numbers(items, count):
        return (isinstance(items, list) and len(items) == count and
                all(type(item) in (int, float) and abs(item) <= FLOAT32_MAX for item in items))

    return (isinstance(value, dict) and numbers(value.get("translation"), 3) and
            numbers(value.get("rotation"), 9) and numbers([value.get("scale")], 1) and value["scale"] > 0)


def read_route(row, expected, method, witness):
    require(row.get("method") == method and row.get("witness") == witness,
            "Expected the actual CBPC route witness")
    require((row.get("receiverName"), row.get("parentName")) == (expected["node"], expected["parent"])
            and type(row.get("matches")) is int and row["matches"] == 1 and row.get("directChild") is True,
            "Expected a unique receiver directly under Spine2")
    identity = tuple(row.get(key) for key in IDENTITY_KEYS)
    require(all(token(value) for value in identity) and len(set(identity)) == len(identity),
            "Proxy, Spine2 and root must have distinct object identities")
    require(transform(row.get("local")) and transform(row.get("world")),
            "Expected finite local and world transforms for the exact receiver")
    return identity


def normalized_pins(files):
    normalized = {}
    for path, digest in files.items():
        key = path.replace("\\", "/").casefold()
        require(normalized.setdefault(key, digest) == digest, f"Conflicting byte pins for {path}")
    return normalized


def admit_checkpoint(result, *, subject, process, vfs, stage, body_assets):
    """Consume a trusted Autotest envelope and independent run ownership and VFS reads.

    The provider itself must be admitted and pinned by the runner. This gate
    checks the meanings and joins of its fields, not the authenticity of a DLL.
    """
    sample = result.get("sample", {})
    observed_process = result.get("process", {})
    process_key = tuple(process.get(key) for key in ("pid", "createdFileTime100ns"))
    require(result.get("schemaVersion") == 2 and result.get("contract") == "owned-snapshot-v2"
            and result.get("ok") is True and result.get("available") is True and result.get("readOnly") is True
            and observed_process.get("identityAvailable") is True
            and all(positive_integer(value) for value in process_key)
            and process_key == tuple(observed_process.get(key) for key in ("pid", "createdFileTime100ns")),
            "Receiver observation unavailable or from a different process")
    cursor = (result.get("lifecycleEpoch"), sample.get("sequence"), sample.get("producerMonotonicNs"))
    nonce = sample.get("requestNonce")
    require(all(positive_integer(value) for value in cursor) and sample.get("lifecycleEpoch") == cursor[0]
            and sample.get("phase") == "skse_main_thread_task"
            and isinstance(nonce, str) and len(nonce) == 32 and all(char in "0123456789abcdef" for char in nonce),
            "Expected a fresh world sample from the owned snapshot transport")

    witness = result.get("chestReceiver", {})
    require(witness.get("schema") == SCHEMA and witness.get("available") is True,
            "Actual CBPC registration and write witness is unavailable")
    actual = witness.get("subject", {})
    require(all(positive_integer(actual.get(key)) for key in SUBJECT_KEYS if key != "bodyClone")
            and token(actual.get("bodyClone"))
            and tuple(actual[key] for key in ("actor", "base", "race", "armor", "addon")) ==
            (0x14, 7, 0xCDD84, 0xCDD86, 0xCDD87)
            and all(actual.get(key) == subject.get(key) for key in SUBJECT_KEYS),
            "Receiver observation does not match the independently observed wolf player and Body32 generation")
    winners = normalized_pins(vfs)
    require(stage.get("schema") == "claw-vr-player-chest-receiver-stage/1"
            and stage["projectedFiles"] and stage["inherits"]
            and {".nif", ".tri"} <= {path[-4:].casefold() for path in body_assets}
            and all(winners.get(path) == digest for files in (stage["projectedFiles"], stage["inherits"], body_assets)
                    for path, digest in normalized_pins(files).items()),
            "Running CBPC overlay, configuration, DLL or Body32 assets differ from the staged trial")

    expected = stage["receiver"]
    require((expected.get("node"), expected.get("parent")) == (RECEIVER_NODE, SKIN_CARRIER),
            "Expected the isolated unweighted chest receiver fixture")
    bind_row = witness.get("bind", {})
    bind = read_route(bind_row, expected, "loadedState.node", "registered")
    update_row = witness.get("update", {})
    registration = bind_row.get("registration")
    write_sequence = update_row.get("writeSequence")
    require(token(registration) and update_row.get("registration") == registration and positive_integer(write_sequence),
            "Expected a provider write paired with the live bind registration")
    mode = update_row.get("mode")
    root_2 = update_row.get("mode2Root")
    require(type(mode) is int and ((mode == 2 and token(root_2) and root_2 == update_row.get("root"))
                                  or (mode == 0 and "mode2Root" in update_row and root_2 is None)),
            "CBPC uses the mode 0 root only when the sampled mode 2 root is null")
    update = read_route(update_row, expected, "GetNiRootNode", "write")
    require(bind[0] != update[0] or bind == update, "Different receivers reported for the same root")
    require(bind[1] != update[1] or bind[2] == update[2], "One receiver cannot have different direct parents")
    palette = witness.get("bodyPalette", {})
    nodes = palette.get("nodeIdentities")
    require(palette.get("complete") is True and palette.get("bodyClone") == actual["bodyClone"]
            and isinstance(nodes, list) and all(token(node) for node in nodes)
            and palette.get("visibleSpine2") in (bind[2], update[2])
            and palette.get("visibleSpine2") in nodes and bind[1] not in nodes and update[1] not in nodes,
            "The loaded Body32 skin must use Spine2 and exclude both receiver identities")
    return Checkpoint(process_key, *cursor, nonce, tuple(actual[key] for key in SUBJECT_KEYS), (bind, update, mode),
                      registration, write_sequence)


def match_checkpoints(before_arm, before_seal):
    """Preserve receiver and subject identity across the scored contact window."""
    require((before_arm.process, before_arm.lifecycle, before_arm.subject, before_arm.paths, before_arm.registration) ==
            (before_seal.process, before_seal.lifecycle, before_seal.subject, before_seal.paths, before_seal.registration),
            "CBPC receiver or owned model changed while contact was being measured")
    require(before_arm.sequence < before_seal.sequence and before_arm.time_ns < before_seal.time_ns
            and before_arm.nonce != before_seal.nonce, "Receiver checkpoints must be separate fresh reads")
    require(before_arm.write_sequence < before_seal.write_sequence,
            "CBPC did not publish a fresh write on the sealed receiver")
    return {"status": "qualified-receiver-brackets", "sameBindAndUpdateRoot": before_arm.paths[0][0] == before_arm.paths[1][0]}


def score_contact_window(snapshot, readiness, before_arm, before_seal, holds, *,
                         capture_nonce, capture_generation, minimum_hold_ticks):
    """Join provider checkpoints to callbacks in independently measured hand holds.

    The caller takes the typed checkpoints on either side of the holds, before
    Arm and before Seal. It separately verifies the hand geometry and capsule
    attachment, since the callback carries a receiver name but no wand ID.
    """
    receiver = match_checkpoints(before_arm, before_seal)
    subject = dict(zip(SUBJECT_KEYS, before_arm.subject, strict=True))
    pid, _ = before_arm.process
    audience = Audience(pid, capture_nonce, capture_generation, subject["actor"],
                        subject["base"], subject["cell"], "Female", RECEIVER_NODE)
    matches_snapshot(snapshot, audience, schema=VR_CHEST_EVENT_SCHEMA)
    require(readiness == {"schema": VR_CHEST_EVENT_SCHEMA, "status": "idle", "pid": pid,
                          "generation": capture_generation, "sinkRegistered": True, "loading": False}
            and readiness["sinkRegistered"] is True and readiness["loading"] is False
            and all(positive_integer(readiness[key]) for key in ("pid", "generation")),
            "Missing initial listener admission for this process")
    body = snapshot.get("body32", {})
    body_keys = ("item", "addon", "runtimeHandle")
    model_paths = (body.get("modelPath"), body.get("bodyTriPath"))
    require(all(positive_integer(body.get(key)) for key in body_keys)
            and tuple(body[key] for key in body_keys) == (subject["armor"], subject["addon"], subject["runtimeHandle"])
            and body.get("female") is True and body.get("checkedAtSeal") is True
            and all(isinstance(path, str) and path.replace("\\", "/").casefold() == expected
                    for path, expected in zip(model_paths, (MODEL_PATH, BODY_TRI), strict=True))
            and all(type(body.get(key)) is int for key in ("skinPaletteCount", "chestBonePaletteSlot"))
            and (body.get("attachmentNode"), body.get("skinPaletteCount"), body.get("chestBonePaletteSlot")) ==
            (SKIN_CARRIER, 20, 0), "Callback listener did not retain the exact skinned Body32 carrier")
    require(set(holds) == set(HOLDS), "Complete contact hold set required")
    contact = _score_holds(snapshot, audience, holds, .3, minimum_hold_ticks)
    return {"receiver": receiver, "contact": contact}
