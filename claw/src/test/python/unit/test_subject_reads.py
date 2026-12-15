"""Ensure the offline Autotest contract describes the actual CLAW read API."""
import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[4]
RESOURCE = ROOT / 'src/test/resources/autotest/subject-reads.json'


class SubjectReads(unittest.TestCase):
    def test_single_actor_reads_match_papyrus_and_vm(self):
        doc = json.loads(RESOURCE.read_bytes())
        script = doc['script']
        papyrus = (ROOT / 'src/main/papyrus/claw' / (script + '.psc')).read_text(encoding='utf-8-sig')
        native = (ROOT / 'src/main/cpp/src/Plugin.cpp').read_text(encoding='utf-8')
        self.assertRegex(papyrus, rf'(?im)^Scriptname\s+{script}\s+Native\b')
        self.assertIn(f'constexpr auto script = "{script}";', native)
        self.assertEqual(doc['editions'], ['se', 'vr'])
        # Explicit review boundary. Never infer safety from a function name or metadata.
        self.assertEqual(set(doc['reads']), {'GetStatus', 'GetAppliedCoatPattern',
                         'GetCoatPatternStatus', 'GetCoatSurfaceAuditChunks'})
        for name, expected in doc['reads'].items():
            with self.subTest(name=name):
                declaration = rf'(?im)^(\w+(?:\[\])?)\s+Function\s+{name}\(Actor\s+\w+\)\s+Global\s+Native\b'
                self.assertEqual([v.lower() for v in re.findall(declaration, papyrus)], [expected])
                self.assertEqual(len(re.findall(rf'vm->RegisterFunction\("{name}",\s*script,', native)), 1)
