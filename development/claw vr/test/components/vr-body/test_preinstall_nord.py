from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from preinstall_nord import ABSENT, verify_pair, verify_source


class NordTests(unittest.TestCase):
    def test_reject_either_active_plugin_or_available_dll(self):
        rows = [dict(path=p, status='not-found') for p in ABSENT]
        plugin = dict(plugin='CLAW.esp', active=False)
        proof = dict(observation=dict(files=rows, complete=True), pluginOrder=[plugin])
        verify_source(proof)
        plugin['active'] = True
        with self.assertRaises(ValueError):
            verify_source(proof)
        plugin['active'] = False
        rows[3]['status'] = 'verified'
        with self.assertRaises(ValueError):
            verify_source(proof)
        rows.pop(3)
        with self.assertRaises(ValueError):
            verify_source(proof)

    def test_evidence_and_both_save_files_must_match(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            save = dict(stem='nord', completed=True, ownedByAttempt=True)
            event = dict(topic='lifecycle', data=dict(event='saveGame'))
            record = dict(save, files={}, saveEvent=event)
            for ext in ('ess', 'skse'):
                data = ext.encode()
                (folder / ('nord.' + ext)).write_bytes(data)
                digest = sha256(data).hexdigest()
                record['files'][ext] = dict(sha256=digest, bytes=len(data))
                save[ext + 'Sha256'] = digest
            self.assertEqual(verify_pair(folder, record, save)['skseSha256'], save['skseSha256'])
            for ext in ('ess', 'skse'):
                path = folder / ('nord.' + ext)
                path.write_bytes(b'x'*len(ext))
                with self.assertRaises(ValueError):
                    verify_pair(folder, record, save)
                path.write_bytes(ext.encode())
            record['ownedByAttempt'] = False
            with self.assertRaises(ValueError):
                verify_pair(folder, record, save)
