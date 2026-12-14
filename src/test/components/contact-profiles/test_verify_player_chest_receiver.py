import copy
import unittest

from verify_player_chest_receiver import SCHEMA, admit_checkpoint, match_checkpoints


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
