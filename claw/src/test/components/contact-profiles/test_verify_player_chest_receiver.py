import copy
import unittest

from verify_player_chest_receiver import (
    BODY_TRI, HOLDS, MODEL_PATH, RECEIVER_NODE, SCHEMA, SKIN_CARRIER, VR_CHEST_EVENT_SCHEMA,
    admit_checkpoint, match_checkpoints, score_contact_window,
)


class ReceiverCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.subject = dict(actor=0x14, base=7, race=0xCDD84, cell=0x32AE7, runtimeHandle=1200,
                            loadGeneration=1, modelGeneration=3, bodyClone="body-token", armor=0xCDD86, addon=0xCDD87)
        self.process = dict(pid=3032, createdFileTime100ns=134416722930627312)
        self.stage = {"schema": "claw-vr-player-chest-receiver-stage/1",
                      "projectedFiles": {"skeleton.nif": "a" * 64}, "inherits": {"SKSE/cbp.dll": "b" * 64},
                      "receiver": {"node": "CLAWContactChestReceiver", "parent": "NPC Spine2 [Spn2]"}}
        self.body_assets = {"body.nif": "c" * 64, "body.tri": "d" * 64}
        self.vfs = self.stage["projectedFiles"] | self.stage["inherits"] | self.body_assets
        pose = dict(translation=[0., 0., 0.], rotation=[1, 0, 0, 0, 1, 0, 0, 0, 1], scale=1.)
        bind = dict(method="loadedState.node", witness="registered", registration="registration-57",
                    root="root-bind", receiver="proxy-bind",
                    parent="spine-bind", receiverName=self.stage["receiver"]["node"],
                    parentName=self.stage["receiver"]["parent"], matches=1, directChild=True, local=pose, world=pose)
        update = dict(bind, method="GetNiRootNode", mode=2, mode2Root="root-update", witness="write", writeSequence=8,
                      root="root-update", receiver="proxy-update", parent="spine-update")
        self.reply = dict(schemaVersion=2, contract="owned-snapshot-v2", ok=True, available=True, readOnly=True,
                          process=dict(self.process, identityAvailable=True), lifecycleEpoch=2,
                          sample=dict(lifecycleEpoch=2, sequence=41, producerMonotonicNs=1234560,
                                      requestNonce="a" * 32, phase="skse_main_thread_task"),
                          chestReceiver=dict(schema=SCHEMA, available=True, subject=copy.deepcopy(self.subject),
                                             bind=bind, update=update, bodyPalette=dict(complete=True,
                                                 bodyClone=self.subject["bodyClone"], visibleSpine2="spine-update",
                                                 nodeIdentities=["spine-update", "pelvis"])))

    def admit(self, reply):
        return admit_checkpoint(reply, subject=self.subject, process=self.process, vfs=self.vfs, stage=self.stage,
                                body_assets=self.body_assets)

    def next_reply(self):
        updated = copy.deepcopy(self.reply)
        updated["sample"].update(sequence=42, producerMonotonicNs=1234561, requestNonce="b" * 32)
        updated["chestReceiver"]["update"]["writeSequence"] += 1
        return updated

    def test_distinct_bound_and_updated_roots(self):
        self.assertFalse(match_checkpoints(self.admit(self.reply), self.admit(self.next_reply()))["sameBindAndUpdateRoot"])

    def test_mode_zero_is_a_valid_fallback_for_a_null_mode_two_root(self):
        receiver = self.reply["chestReceiver"]
        receiver["update"] = dict(receiver["bind"], method="GetNiRootNode", mode=0, mode2Root=None, witness="write",
                                  writeSequence=8)
        receiver["bodyPalette"].update(visibleSpine2="spine-bind", nodeIdentities=["spine-bind"])
        self.assertTrue(match_checkpoints(self.admit(self.reply), self.admit(self.next_reply()))["sameBindAndUpdateRoot"])

    def test_admission_rejects_unavailable_ambiguous_or_incorrect_observation(self):
        bad_values = [
            (("chestReceiver", "available"), False, "unavailable"),
            (("process", "pid"), 4, "different process"),
            (("chestReceiver", "subject", "actor"), 0xFF000014, "wolf player"),
            (("chestReceiver", "subject", "modelGeneration"), 4, "wolf player"),
            (("chestReceiver", "update", "witness"), "named-scene-lookup", "actual CBPC route"),
            (("chestReceiver", "update", "registration"), "another-registration", "live bind registration"),
            (("chestReceiver", "update", "mode"), 0, "mode 2 root is null"),
            (("chestReceiver", "update", "matches"), 2, "unique receiver"),
            (("chestReceiver", "update", "directChild"), False, "directly under Spine2"),
            (("chestReceiver", "update", "receiver"), "spine-update", "distinct object identities"),
            (("chestReceiver", "update", "world", "translation"), [1, 1, float("nan")], "finite local and world"),
            (("chestReceiver", "update", "world", "translation"), [1, 1, 10**500], "finite local and world"),
            (("chestReceiver", "bodyPalette", "nodeIdentities"), ["spine-update", "proxy-bind"], "exclude both"),
            (("chestReceiver", "bodyPalette", "complete"), False, "loaded Body32 skin"),
        ]
        for path, value, diagnostic in bad_values:
            with self.subTest(path=path):
                reply = copy.deepcopy(self.reply)
                row = reply
                for key in path[:-1]:
                    row = row[key]
                row[path[-1]] = value
                with self.assertRaisesRegex(ValueError, diagnostic):
                    self.admit(reply)

    def test_admission_rejects_wrong_vfs_winners(self):
        self.vfs["body.tri"] = "e" * 64
        with self.assertRaisesRegex(ValueError, "Body32 assets differ"):
            self.admit(self.reply)

    def test_body_pins_cannot_substitute_a_different_skeleton(self):
        self.body_assets["SKELETON.NIF"] = "e" * 64
        self.vfs["skeleton.nif"] = "e" * 64
        with self.assertRaisesRegex(ValueError, "differ from the staged trial"):
            self.admit(self.reply)

    def test_shared_receiver_cannot_have_two_parents(self):
        self.reply["chestReceiver"]["update"]["receiver"] = "proxy-bind"
        with self.assertRaisesRegex(ValueError, "cannot have different direct parents"):
            self.admit(self.reply)

    def test_fresh_snapshot_with_cached_write_does_not_qualify(self):
        next_reply = self.next_reply()
        next_reply["chestReceiver"]["update"]["writeSequence"] -= 1
        with self.assertRaisesRegex(ValueError, "did not publish a fresh write"):
            match_checkpoints(self.admit(self.reply), self.admit(next_reply))

    def test_rejects_reused_reply_or_different_receiver_at_seal(self):
        start = self.admit(self.reply)
        with self.assertRaisesRegex(ValueError, "fresh reads"):
            match_checkpoints(start, start)
        next_reply = self.next_reply()
        next_reply["chestReceiver"]["update"]["receiver"] = "recreated-proxy"
        with self.assertRaisesRegex(ValueError, "changed while contact"):
            match_checkpoints(start, self.admit(next_reply))

    def callback_fixture(self):
        generation, nonce = 5, 77
        readiness = dict(schema=VR_CHEST_EVENT_SCHEMA, status="idle", pid=self.process["pid"],
                         generation=generation, sinkRegistered=True, loading=False)
        holds = {name: (130 + index * 20, 140 + index * 20) for index, name in enumerate(HOLDS)}
        events = [dict(sequence=index, qpc=hold_start + 1, numArg=.4, strArg=RECEIVER_NODE,
                       senderFormId=self.subject["actor"], eventName="CBPCPlayerCollisionWithFemaleEvent")
                  for index, (hold_start, _) in enumerate((holds["nearBefore"], holds["nearAfter"]), 1)]
        snapshot = dict(readiness, status="sealed", nonce=nonce, actorFormId=self.subject["actor"],
                        baseFormId=self.subject["base"], cellFormId=self.subject["cell"], dropped=0, unattributed=0,
                        observation="skse_mod_callback", sealedWithoutLocalDrops=True, qpcFrequency=100,
                        requestedQpc=100, armedQpc=105, closedQpc=250, lastSequence=2, events=events)
        snapshot["body32"] = dict(item=self.subject["armor"], addon=self.subject["addon"],
                                  runtimeHandle=self.subject["runtimeHandle"], female=True, checkedAtSeal=True,
                                  modelPath=MODEL_PATH, bodyTriPath=BODY_TRI, attachmentNode=SKIN_CARRIER,
                                  skinPaletteCount=20, chestBonePaletteSlot=0)
        return snapshot, readiness, holds

    def score_callbacks(self, snapshot, readiness, holds, after=None):
        start = self.admit(self.reply)
        end = self.admit(self.next_reply() if after is None else after)
        return score_contact_window(snapshot, readiness, start, end, holds, capture_nonce=77,
                                    capture_generation=5, minimum_hold_ticks=10)

    def test_callbacks_require_the_proxy_and_keep_the_spine_as_carrier(self):
        snapshot, readiness, holds = self.callback_fixture()
        self.assertEqual(self.score_callbacks(snapshot, readiness, holds)["contact"]["status"],
                         "qualified-emission-contrast")
        snapshot["events"][0]["strArg"] = SKIN_CARRIER
        with self.assertRaisesRegex(ValueError, "Unexpected actor, event or group"):
            self.score_callbacks(snapshot, readiness, holds)
        snapshot["events"][0]["strArg"] = RECEIVER_NODE
        snapshot["body32"]["attachmentNode"] = RECEIVER_NODE
        with self.assertRaisesRegex(ValueError, "exact skinned Body32 carrier"):
            self.score_callbacks(snapshot, readiness, holds)

    def test_callbacks_require_all_silent_controls_and_a_fresh_provider_write(self):
        snapshot, readiness, holds = self.callback_fixture()
        after = self.next_reply()
        after["chestReceiver"]["update"]["writeSequence"] -= 1
        with self.assertRaisesRegex(ValueError, "did not publish a fresh write"):
            self.score_callbacks(snapshot, readiness, holds, after)
        snapshot["events"][1]["qpc"] = holds["far"][0] + 1
        self.assertEqual(self.score_callbacks(snapshot, readiness, holds)["contact"]["status"],
                         "insufficient-emission-contrast")
        holds.pop("nearDetached")
        with self.assertRaisesRegex(ValueError, "Complete contact hold set"):
            self.score_callbacks(snapshot, readiness, holds)

    def test_callback_join_requires_exact_json_types_for_identity(self):
        snapshot, readiness, holds = self.callback_fixture()
        for row, field, invalid, error in (
            (readiness, "loading", 0, "initial listener admission"),
            (readiness, "generation", 5.0, "initial listener admission"),
            (snapshot["events"][0], "senderFormId", 20.0, "Unexpected actor"),
            (snapshot["body32"], "runtimeHandle", 1200.0, "exact skinned Body32 carrier"),
        ):
            with self.subTest(field=field):
                old = row[field]
                row[field] = invalid
                with self.assertRaisesRegex(ValueError, error):
                    self.score_callbacks(snapshot, readiness, holds)
                row[field] = old
