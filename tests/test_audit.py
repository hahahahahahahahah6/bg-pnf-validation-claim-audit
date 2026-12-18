import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from bg_pnf_validation_claim_audit.audit import audit, claims, evidence, prose


class AuditTests(unittest.TestCase):
    def test_claims(self):
        for subject in ('Bulgarian PNF', 'Bulgaria PNF', 'Bulgarian personal number of a foreigner', 'PNF', 'LNCh'):
            self.assertEqual(claims('We validate ' + subject), (True, False))
            self.assertEqual(claims('We do not check ' + subject), (False, True))
        self.assertEqual(claims(prose('```python\nvalidate PNF\n```\n~~~\ncheck LNCh\n~~~')), (False, False))
        self.assertEqual(claims('We validate a personal number'), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.bg.pnf\nstdnum.bg.pnf.validate(x)', 'import stdnum.bg.pnf as p\np.is_valid(x)', 'from stdnum.bg import pnf as p\np.validate(x)', 'from stdnum.bg.pnf import validate as v\nv(x)', 'validate_bg_pnf(x)', 'is_valid_bg_pnf(x)', 'check_bg_pnf(x)', 'verify_bg_pnf(x)', 'validate_bulgarian_pnf(x)', 'validate_pnf(x)', 'validate_lnch(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.bg.pnf import validate\nvalidate = other\nvalidate(x)', 'from stdnum.bg import pnf as p\np = other\np.validate(x)', 'import stdnum.bg.egn\nstdnum.bg.egn.validate(x)', 'import stdnum.bg.vat as p\np.validate(x)', 'from stdnum.bg.egn import validate as validate_pnf\nvalidate_pnf(x)', 'import stdnum.bg.egn as p\np.check_bg_pnf(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate Bulgarian PNF.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.bg.pnf import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'bg_pnf_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-bg-pnf-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'README.md').write_text('It does not validate Bulgarian PNF.\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            (root / 'app.py').write_text('from stdnum.bg.pnf import is_valid\nis_valid(x)\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-bg-pnf-validation-claim-false')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'HIGH')
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(subprocess.run([sys.executable, '-m', 'bg_pnf_validation_claim_audit', 'audit', str(root / 'missing')], env=env, capture_output=True).returncode, 1)

    def test_self_audit_and_version(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run([sys.executable, '-m', 'bg_pnf_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_interface(self):
        from stdnum.bg import pnf as m
        for name in ('validate', 'is_valid', 'compact', 'calc_check_digit'):
            self.assertTrue(callable(getattr(m, name)))
        for name in ('format', 'checksum', 'info', 'split', 'mask'):
            self.assertFalse(hasattr(m, name))

    def test_valid_and_compact(self):
        from stdnum.bg import pnf as m
        for value in ('7111 042 925', '7111042925', '7111-042-925', '7111.042.925', ' 7111042925 ', '７１１１０４２９２５'):
            self.assertEqual(m.validate(value), '7111042925')
            self.assertTrue(m.is_valid(value))
        for value in ('0000000000', '1111111111'):
            self.assertEqual(m.validate(value), value)
        for value, expected in (('abcdefghij', 'ABCDEFGHIJ'), ('', ''), ('7111/042/925', '7111/042/925')):
            self.assertEqual(m.compact(value), expected)
        self.assertEqual(m.calc_check_digit('711104292'), '5')
        self.assertEqual(m.calc_check_digit('000000000'), '0')

    def test_errors(self):
        from stdnum.bg import pnf as m
        from stdnum.exceptions import InvalidFormat, InvalidLength, InvalidChecksum
        for exc, values in ((InvalidChecksum, ('7111042922',)), (InvalidFormat, ('71110A2922', '', 'abcdefghij', '7111/042/925')), (InvalidLength, ('123', '71110429255'))):
            for value in values:
                with self.subTest(value=value):
                    with self.assertRaises(exc):
                        m.validate(value)
                    self.assertFalse(m.is_valid(value))
