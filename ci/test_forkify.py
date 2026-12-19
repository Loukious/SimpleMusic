"""Regression tests for forkify.py exact code edits."""
import contextlib
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import forkify


class ForkSigningCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        entries = [e for e in forkify.EXACT_EDITS if e[0].endswith('/MainActivity.kt')]
        assert len(entries) == 1, 'Exactly one shared MainActivity override is required'
        cls.edit = entries[0]

    def run_script(self, original):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / self.edit[0]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(original)
            old_edits, old_argv = forkify.EXACT_EDITS, sys.argv
            forkify.EXACT_EDITS = [self.edit]
            sys.argv = ['forkify.py', td]
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    result = forkify.main()
                    output = path.read_bytes()
                    repeat = forkify.main() if result == 0 else None
                    after_repeat = path.read_bytes()
            finally:
                forkify.EXACT_EDITS, sys.argv = old_edits, old_argv
            return result, output, repeat, after_repeat

    def test_release_check_removed(self):
        status, output, _, _ = self.run_script(self.edit[1].encode())
        self.assertEqual(status, 0)
        self.assertNotIn(b'viewModel.checkOfficialBuild(', output)
        self.assertIn(b'Fork releases are independently signed', output)

    def test_idempotence(self):
        status, first, second_status, second = self.run_script(self.edit[1].encode())
        self.assertEqual((status, second_status), (0, 0))
        self.assertEqual(first, second)

    def test_crlf_is_preserved(self):
        status, output, _, _ = self.run_script(self.edit[1].replace('\n', '\r\n').encode())
        self.assertEqual(status, 0)
        self.assertIn(b'\r\n', output)
        self.assertNotIn(b'\n', output.replace(b'\r\n', b''))

    def test_upstream_drift_fails_closed(self):
        original = self.edit[1].replace('viewModel.checkOfficialBuild(', 'viewModel.changedAPI(')
        status, output, _, _ = self.run_script(original.encode())
        self.assertEqual(status, 1)
        self.assertEqual(output, original.encode())

    def test_other_activity_code_is_untouched(self):
        original = ('BEFORE\n' + self.edit[1] + '\nAFTER\n').encode()
        status, output, _, _ = self.run_script(original)
        self.assertEqual(status, 0)
        self.assertTrue(output.startswith(b'BEFORE\n'))
        self.assertTrue(output.endswith(b'\nAFTER\n'))


class SharedViewModelObserverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.edits = [e for e in forkify.EXACT_EDITS if e[0].endswith('/SharedViewModel.kt')]
        assert len(cls.edits) == 2, 'Expected two SharedViewModel observer-deferral edits'
        cls.rel = cls.edits[0][0]

    def run_script(self, original):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / self.rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(original)
            old_edits, old_argv = forkify.EXACT_EDITS, sys.argv
            forkify.EXACT_EDITS = list(self.edits)
            sys.argv = ['forkify.py', td]
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    result = forkify.main()
                    output = path.read_bytes()
                    repeat = forkify.main() if result == 0 else None
                    after_repeat = path.read_bytes()
            finally:
                forkify.EXACT_EDITS, sys.argv = old_edits, old_argv
            return result, output, repeat, after_repeat

    def sample_source(self, body_after_stats):
        return (
            'class SharedViewModel {\n'
            '    init {\n'
            '        startUsageStatistics()\n'
            f'{body_after_stats}'
            '    }\n'
            '\n'
            '    private val lateState = 1\n'
            '}\n'
            '\n'
            'sealed class UIEvent {\n'
            '}\n'
        ).encode('utf-8')

    def test_defers_observers_even_with_new_startup_work_after_stats(self):
        source = self.sample_source(
            '        if (getPlatform() == Platform.Desktop) {\n'
            '            viewModelScope.launch { runPlaylistUpdatesIfDue() }\n'
            '        }\n'
            '        viewModelScope.launch { log("init") }\n'
        )
        status, first, second_status, second = self.run_script(source)
        self.assertEqual((status, second_status), (0, 0))
        self.assertEqual(first, second)
        text = first.decode('utf-8')
        self.assertIn('    private fun startObservers() {\n        startUsageStatistics()\n', text)
        self.assertIn('    init {\n        startObservers()\n    }\n}\n\nsealed class UIEvent {', text)
        self.assertLess(text.index('private val lateState'), text.index('    init {\n        startObservers()'))

    def test_partial_drift_leaves_file_untouched(self):
        source = self.sample_source('        viewModelScope.launch {}\n').replace(
            b'startUsageStatistics()', b'startSomethingElse()'
        )
        status, output, _, _ = self.run_script(source)
        self.assertEqual(status, 1)
        self.assertEqual(output, source)

    def test_ambiguous_match_fails_closed(self):
        duplicate_init = (
            'class SharedViewModel {\n'
            '    init {\n'
            '        startUsageStatistics()\n'
            '    }\n'
            '    init {\n'
            '        startUsageStatistics()\n'
            '    }\n'
            '}\n'
            '\n'
            'sealed class UIEvent {\n'
            '}\n'
        ).encode('utf-8')
        status, output, _, _ = self.run_script(duplicate_init)
        self.assertEqual(status, 1)
        self.assertEqual(output, duplicate_init)


if __name__ == '__main__':
    unittest.main()
