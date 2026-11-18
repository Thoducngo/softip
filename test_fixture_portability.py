"""Fixture content must survive Git checkout unchanged."""
import hashlib,json,unittest
from fixture_support import FIXTURES,fixture_json

class FixturePortabilityTests(unittest.TestCase):
    def test_every_preserved_source_matches_its_recorded_hash(self):
        provenance=json.loads((FIXTURES/'PROVENANCE.json').read_text('utf-8'))
        for record in provenance['files']:
            path=(FIXTURES/record['fixture']).resolve()
            with self.subTest(file=record['fixture']):
                path.relative_to(FIXTURES.resolve())
                self.assertTrue(path.is_file())
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),record['sha256'])

    def test_input_manifest_is_portable_and_does_not_reference_other_folders(self):
        records=fixture_json(FIXTURES/'softip_filing_exe_20261023/inputs.json')
        self.assertEqual(len(records),9)
        from pathlib import Path
        for record in records:
            path=Path(record['local']);path.relative_to(FIXTURES)
            self.assertTrue(path.read_bytes().startswith(b'%PDF'))

if __name__=='__main__':unittest.main()
