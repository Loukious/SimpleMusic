"""Exercise the real startup patch against small upstream Kotlin snippets."""
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from apply_startup_patch import PATCH, apply_patch


COMMON = "composeApp/src/commonMain/kotlin/com/maxrave/simpmusic/"
SHARED = COMMON + "viewModel/SharedViewModel.kt"
JOIN = "            shareSavedLyricsJob.join()\n"


class StartupPatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def prepare(self, path, source, *targets):
        file_patch = next(
            entry
            for entry in re.split(r"(?m)(?=^diff --git )", PATCH.read_text(encoding="utf-8"))
            if entry.startswith(f"diff --git a/{path} b/{path}\n")
        )
        header, *hunks = re.split(r"(?m)(?=^@@ )", file_patch)
        patch = header + "".join(
            hunk for hunk in hunks if any(f"\n-{line}\n" in hunk for line in targets)
        )
        for line in targets:
            self.assertIn(f"\n-{line}\n", patch)
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(source.encode("utf-8"))
        return file, patch

    def test_app_import_removals_allow_a_new_neighboring_import(self):
        removed = (
            "import com.maxrave.simpmusic.ui.component.LocalAppDialogOpen\n"
            "import com.maxrave.simpmusic.ui.component.LocalNowPlayingOpen\n"
            "import com.maxrave.simpmusic.ui.component.LocalUserStarted\n"
        )
        before = (
            "package com.maxrave.simpmusic\n\n"
            "import com.maxrave.simpmusic.ui.component.AppNavigationRail\n"
            "import com.maxrave.simpmusic.ui.component.DesktopSidebar\n"
            "import com.maxrave.simpmusic.ui.component.LiquidGlassAppBottomNavigationBar\n"
            "import com.maxrave.simpmusic.ui.component.LiquidGlassLook\n"
        )
        after = (
            "import com.maxrave.simpmusic.ui.icon.ArrowForwardIos\n"
            "import com.maxrave.simpmusic.ui.icon.SimpIcons\n"
        )
        app, patch = self.prepare(COMMON + "App.kt", before + removed + after, *removed.splitlines())
        apply_patch(self.root, patch)
        self.assertEqual(app.read_text(encoding="utf-8"), before + after)

    def test_new_timeouts_and_renamed_lyrics_job_survive(self):
        before = "import kotlin.time.TimeSource\n\n"
        constant = 'const val FOOTGUNS_STAR_KEY = "footguns_starred"'
        key = (
            "// DataStore key for the kotlin-footguns star prompt. Cleared on every version bump,\n"
            "// so the ask comes back after an update - same policy as OPEN_APP_TIME.\n"
            f"{constant}\n\n"
        )
        lyrics = (
            "private val LYRICS_SOURCE_TIMEOUT = 12.seconds\n"
            "private val LYRICS_FETCH_LIMIT = 25.seconds\n"
            "            lyricsSourcesJob.join()\n"
        )
        file, patch = self.prepare(
            SHARED, before + key + lyrics + JOIN, constant, JOIN.rstrip()
        )
        apply_patch(self.root, patch)
        self.assertEqual(file.read_text(encoding="utf-8"), before + lyrics)

    def test_missing_or_ambiguous_target_leaves_source_untouched(self):
        for source, reason in [(" " + JOIN, "missing"), (JOIN * 2, "ambiguous")]:
            with self.subTest(reason=reason):
                file, patch = self.prepare(SHARED, source, JOIN.rstrip())
                with self.assertRaisesRegex(ValueError, reason):
                    apply_patch(self.root, patch)
                self.assertEqual(file.read_text(encoding="utf-8"), source)

    def test_insertion_into_existing_file_requires_context(self):
        file, _ = self.prepare(SHARED, JOIN, JOIN.rstrip())
        patch = (
            f"diff --git a/{SHARED} b/{SHARED}\n--- a/{SHARED}\n+++ b/{SHARED}\n"
            "@@ -1,0 +2 @@\n+    unrelated()\n"
        )
        with self.assertRaisesRegex(ValueError, "needs context"):
            apply_patch(self.root, patch)
        self.assertEqual(file.read_text(encoding="utf-8"), JOIN)
