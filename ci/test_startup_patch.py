"""Regression test for stale import context in the startup prompt patch."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest


class StartupPatchTests(unittest.TestCase):
    def test_app_import_removals_allow_a_new_neighboring_import(self):
        path = "composeApp/src/commonMain/kotlin/com/maxrave/simpmusic/App.kt"
        patch = Path(__file__).with_name("remove-startup-prompts.patch").read_text(encoding="utf-8")
        app_patch = next(
            entry
            for entry in re.split(r"(?m)(?=^diff --git )", patch)
            if entry.startswith(f"diff --git a/{path} b/{path}\n")
        )
        header, *hunks = re.split(r"(?m)(?=^@@ )", app_patch)
        removed = (
            "import com.maxrave.simpmusic.ui.component.LocalAppDialogOpen\n"
            "import com.maxrave.simpmusic.ui.component.LocalNowPlayingOpen\n"
            "import com.maxrave.simpmusic.ui.component.LocalUserStarted\n"
        )
        imports_patch = header + "".join(
            hunk for hunk in hunks if any(f"\n-{line}\n" in hunk for line in removed.splitlines())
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
        with tempfile.TemporaryDirectory() as temp:
            app = Path(temp) / path
            app.parent.mkdir(parents=True)
            app.write_text(before + removed + after, encoding="utf-8", newline="\n")
            subprocess.run(
                ["git", "apply", "--unidiff-zero", "-"],
                cwd=temp,
                input=imports_patch.encode("utf-8"),
                check=True,
            )
            self.assertEqual(app.read_text(encoding="utf-8"), before + after)
