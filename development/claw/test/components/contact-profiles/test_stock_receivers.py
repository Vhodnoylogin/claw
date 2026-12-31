"""Offline controls for stock CBPC receiver inputs and lossless NIF grafts."""
from pathlib import Path
import re
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'src/components/contact-profiles/python'))
import stock_receivers as receivers


CHEST = 'NPC Spine2 [Spn2]'
EAR = 'NPC EarL [EarL]Bone02'
TAIL = 'TailBone05'


class StockReceiverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / 'resources/donors/skeleton.nif').read_bytes()
        cls.skeleton = receivers.Nif(cls.source)
        cls.native = {}
        for block, data in enumerate(cls.skeleton.blocks):
            if cls.skeleton.kind(block) == 'NiNode':
                name_index, = struct.unpack_from('<I', data)
                if name_index != receivers.NO_REF:
                    cls.native[cls.skeleton.strings[name_index].decode('utf-8')] = {'id': block}

    def test_reproduces_the_isolated_chest_and_preserves_multiple_leaf_ancestors(self):
        names = receivers.receiver_names([CHEST])
        candidate, leaves = receivers.graft(self.source, names, self.native)
        self.assertEqual(receivers.digest(candidate),
                         '136386c0f7aae406792771bec7d76f2729bdca838a1c1fa272ada47afd3c1280')
        self.assertEqual(receivers.verify_graft(self.source, candidate, leaves)['unchangedHavokBlockCount'], 96)

        names = receivers.receiver_names([TAIL, EAR, CHEST, CHEST])
        candidate, leaves = receivers.graft(self.source, names, self.native)
        proof = receivers.verify_graft(self.source, candidate, leaves)
        self.assertEqual(proof, {'originalBlockCount': 490, 'unchangedOriginalBlockCount': 487,
                                 'unchangedHavokBlockCount': 96})
        self.assertEqual({row['fitBone']: row['receiver'] for row in leaves}, names)
        self.assertEqual(receivers.graft(self.source, receivers.receiver_names([EAR, CHEST, TAIL]), self.native)[0],
                         candidate)

    def test_disallows_case_insensitive_name_and_raw_owner_conflicts(self):
        with self.assertRaisesRegex(ValueError, 'distinct'):
            receivers.receiver_names(['NPC Spine [One]', 'NPC Spine [Two]'])
        names = receivers.receiver_names([CHEST])
        candidate, _ = receivers.graft(self.source, names, self.native)
        with self.assertRaisesRegex(ValueError, 'already exists'):
            receivers.graft(candidate, names, self.native)
        wrong_parent = {CHEST: self.native[EAR]}
        with self.assertRaisesRegex(ValueError, 'plain NiNode'):
            receivers.graft(self.source, names, wrong_parent)

    def test_byte_proof_rejects_unattached_leaf_and_unrelated_havok_change(self):
        candidate, leaves = receivers.graft(self.source, receivers.receiver_names([CHEST]), self.native)
        unchanged = receivers.Nif(candidate)
        parent = leaves[0]['parentBlock']
        unchanged.blocks[parent] = self.skeleton.blocks[parent]
        with self.assertRaisesRegex(ValueError, 'original skeleton block'):
            receivers.verify_graft(self.source, unchanged.bytes(), leaves)

        collision = receivers.Nif(candidate)
        block = next(i for i in range(len(collision.blocks)) if collision.kind(i) == 'bhkCapsuleShape')
        raw = collision.blocks[block]
        collision.blocks[block] = bytes([raw[0] ^ 1]) + raw[1:]
        with self.assertRaisesRegex(ValueError, 'original skeleton block'):
            receivers.verify_graft(self.source, collision.bytes(), leaves)

    def test_config_delta_scopes_only_private_nodes_and_contains_no_static_preset_or_force(self):
        names = receivers.receiver_names([CHEST, EAR, TAIL])
        for player_only in (True, False):
            configs = receivers.config_payload(names, player_only=player_only)
            self.assertEqual(set(configs), {receivers.MASTER_FILE, receivers.TUNING_FILE})
            master = configs[receivers.MASTER_FILE].splitlines()
            self.assertEqual(master[0], '[ConfigMap]')
            self.assertEqual(len(master), 4)
            self.assertEqual({row.split('=')[0] for row in master[1:]}, set(names.values()))
            self.assertEqual({row.split('=')[1] for row in master[1:]}, {receivers.TUNING_ALIAS})
            expected = receivers.WEREWOLF + (' AND IsPlayer()' if player_only else '')
            self.assertEqual({row.split('=')[2] for row in master[1:]}, {expected})
            tuning = configs[receivers.TUNING_FILE]
            for key in ('collisionMultipler', 'collisionMultiplerRot', 'forceMultipler', 'gravityBias',
                        'gravityCorrection', 'Xminoffset', 'Zmaxoffset'):
                self.assertRegex(tuning, r'(?m)^' + re.escape(receivers.TUNING_ALIAS) + r'\.' + key + r' 0$')

    def test_provider_preflight_refuses_wrong_binary_and_conflicting_foreign_payload(self):
        names = receivers.receiver_names([CHEST])
        with tempfile.TemporaryDirectory() as directory:
            provider = Path(directory) / 'provider'
            plugin = provider / 'SKSE/Plugins'
            plugin.mkdir(parents=True)
            foreign = Path(directory) / 'foreign'
            foreign.mkdir()
            stock = {}
            for relative in receivers.STOCK:
                target = provider / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                data = relative.encode()
                target.write_bytes(data)
                stock[relative] = receivers.digest(data)
            for name in receivers.REQUIRED_CONFIGS:
                (plugin / name).write_text('NPC Pelvis [Pelv]\n', encoding='ascii')
            with patch.object(receivers, 'STOCK', stock):
                initial = receivers.provider_inputs(provider, names, ())
                self.assertEqual(len(initial), len(stock) + len(receivers.REQUIRED_CONFIGS))
                preset = foreign / 'CBPCollisionConfig_thirdParty.txt'
                preset.write_text(names[CHEST].lower(), encoding='utf-16')
                with self.assertRaisesRegex(ValueError, 'private CLAW receiver'):
                    receivers.provider_inputs(provider, names, (foreign,))
                preset.unlink()
                (foreign / receivers.MASTER_FILE.lower()).touch()
                with self.assertRaisesRegex(ValueError, 'configuration path'):
                    receivers.provider_inputs(provider, names, (foreign,))
                self.assertEqual(receivers.provider_inputs(provider, names, ()), initial)
                (provider / 'SKSE/Plugins/cbp.dll').write_bytes(b'other provider')
                current = receivers.provider_inputs(provider, names, (), reference_build=False)
                self.assertNotEqual(initial, current)
                with self.assertRaisesRegex(ValueError, 'Expected reviewed stock CBPC'):
                    receivers.provider_inputs(provider, names, ())

    def test_palette_check_requires_exact_fitted_world_inputs(self):
        model = {'sourceInputs': [{'path': 'one.nif', 'sha256': 'one'},
                                  {'path': 'skeleton.nif', 'sha256': 'base'},
                                  {'path': 'two.nif', 'sha256': 'two'},
                                  {'path': 'control.tri', 'sha256': 'control'}],
                 'supportDeclaration': {'skeletonSha256': 'base'}}
        receivers.validate_fitted_bodies(model, [{'sha256': 'one'}, {'sha256': 'two'}, {'sha256': 'view'}])
        with self.assertRaisesRegex(ValueError, 'all distinct world NIFs'):
            receivers.validate_fitted_bodies(model, [{'sha256': 'one'}, {'sha256': 'view'}])


if __name__ == '__main__':
    unittest.main()
