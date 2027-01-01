"""Check each startup edit has one exact target before letting Git apply it."""
from pathlib import Path
import re
import subprocess
import sys


PATCH = Path(__file__).with_name("remove-startup-prompts.patch")
APP = "composeApp/src/commonMain/kotlin/com/maxrave/simpmusic/App.kt"

# App.kt ORs together every dialog it can raise, and upstream keeps adding to that
# expression. A line-based hunk breaks each time, so only the two removed terms are matched.
PERMISSION_DIALOG_TERMS = re.compile(
    r"\bshowNotificationPermissionDialog\s*\|\|\s*showDesktopNotificationPermissionDialog\s*\|\|\s*"
)


def remove_permission_dialog_terms(root: Path) -> None:
    path = root / APP
    source = path.read_bytes().decode("utf-8")
    result, count = PERMISSION_DIALOG_TERMS.subn("", source)
    if count != 1:
        raise ValueError(f"{APP}: expected one permission dialog expression, found {count}")
    path.write_bytes(result.encode("utf-8"))


def apply_patch(root: Path, patch: str) -> None:
    # With --unidiff-zero Git can choose the closest of multiple matches.
    # Check complete lines, including indentation, before changing any file.
    for entry in re.split(r"(?m)^diff --git ", patch)[1:]:
        header, *hunks = re.split(r"(?m)^@@ ", entry)
        if "--- /dev/null\n" in header:
            continue  # Git checks that new files don't already exist.
        path = header.split("--- a/", 1)[1].splitlines()[0]
        source = "\n" + (root / path).read_text(encoding="utf-8")
        for hunk in hunks:
            location, body = hunk.split("\n", 1)
            # Git allows an empty context line without its leading space.
            before = [line[1:] for line in body.splitlines() if not line.startswith("+")]
            if not before:
                raise ValueError(f"{path} @@ {location} needs context for an insertion")
            target = "\n" + "\n".join(before) + "\n"
            first = source.find(target)
            if first < 0 or source.find(target, first + 1) >= 0:
                reason = "missing" if first < 0 else "ambiguous"
                raise ValueError(f"{path} @@ {location} {reason} target: {target.strip()[:160]}")

    subprocess.run(
        ["git", "apply", "--unidiff-zero", "-"],
        cwd=root, input=patch.encode("utf-8"), check=True,
    )


if __name__ == "__main__":
    try:
        root = Path(sys.argv[1])
        apply_patch(root, PATCH.read_text(encoding="utf-8"))
        remove_permission_dialog_terms(root)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
