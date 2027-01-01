#!/usr/bin/env python3
"""Fork-specific modifications applied AFTER transform.py.

These are the changes that make the tree a Loukious/SimpleMusic fork rather
than just a rebranded copy:

  1. Repoint every maxrave-dev/SimpMusic reference to Loukious/SimpleMusic
     (README, conveyor vcs-url, Discord RPC, review/credit screens, ...).
     This also covers the in-app update-check URL in core's Ytmusic.kt.
  2. Give UpdateData the release's APK download URL and have the update
     dialog's Download button open it directly instead of the upstream
     website.
  3. Keep upstream blog notifications available, but make them opt-in by
     default instead of scheduling the RSS worker for every fresh install.
  4. Avoid applying upstream F-Droid signing-key enforcement to this independently
     signed fork (regular and vivo release variants share MainActivity).
  5. Start shared view model observers after their state is initialized,
     including when Android has already restored the playback queue.

Every code replacement is EXACT and verified: if upstream edits any of the
touched regions, this script exits non-zero with the failing pattern so the
CI run fails loudly instead of silently shipping a half-patched build.

Line-ending agnostic: patterns are written with \n and matched against a
\n-normalised copy; the file's original ending (LF or CRLF) is preserved.

Usage: python forkify.py <repo-root>
"""
import os
import sys

FORK_REPOINTS = [
    ("maxrave-dev/SimpleMusic", "Loukious/SimpleMusic"),
    ("maxrave-dev%2FSimpleMusic", "Loukious%2FSimpleMusic"),
]

EXACT_EDITS = [
    # ---- Initialize startup state before collecting restored playback ----
    (
        "composeApp/src/commonMain/kotlin/com/maxrave/simpmusic/viewModel/SharedViewModel.kt",
        """    init {
        startUsageStatistics()""",
        """    private fun startObservers() {
        startUsageStatistics()""",
    ),
    (
        "composeApp/src/commonMain/kotlin/com/maxrave/simpmusic/viewModel/SharedViewModel.kt",
        """}

sealed class UIEvent {""",
        """
    // A restored track can reach the lyrics observer inline on Main.immediate.
    init {
        startObservers()
    }
}

sealed class UIEvent {""",
    ),
    # ---- Fork APKs use a different signing key from upstream's F-Droid build ----
    # MainActivity is shared by androidApp and vivoAndroidApp, so a single
    # exact edit covers both release variants on every upstream rebuild.
    (
        "androidApp/src/main/java/com/maxrave/simpmusic/MainActivity.kt",
        """        if (!BuildConfig.DEBUG) viewModel.checkOfficialBuild(packageName, signingCertSha256())
        setContent {""",
        """        // Fork releases are independently signed; upstream F-Droid keys must not gate their UI.
        setContent {""",
    ),
    
    # ---- Blog notifications stay available but default to OFF ----
    (
        "core/data/src/commonMain/kotlin/com/maxrave/data/dataStore/DataStoreManagerImpl.kt",
        """    override val blogNotificationEnabled: Flow<String> =
        settingsDataStore.data.map { preferences ->
            preferences[BLOG_NOTIFICATION_ENABLED] ?: TRUE
        }""",
        """    override val blogNotificationEnabled: Flow<String> =
        settingsDataStore.data.map { preferences ->
            preferences[BLOG_NOTIFICATION_ENABLED] ?: FALSE
        }""",
    ),
    (
        "composeApp/src/commonMain/kotlin/com/maxrave/simpmusic/viewModel/SettingsViewModel.kt",
        """    private val _blogNotificationEnabled = MutableStateFlow(true)
    val blogNotificationEnabled: StateFlow<Boolean> = _blogNotificationEnabled""",
        """    private val _blogNotificationEnabled = MutableStateFlow(false)
    val blogNotificationEnabled: StateFlow<Boolean> = _blogNotificationEnabled""",
    ),

    # ---- UpdateData gains the APK download URL (core) ----
    (
        "core/domain/src/commonMain/kotlin/com/maxrave/domain/data/model/update/UpdateData.kt",
        """data class UpdateData(
    val tagName: String,
    val releaseTime: String?,
    val body: String,
)""",
        """data class UpdateData(
    val tagName: String,
    val releaseTime: String?,
    val body: String,
    /** Direct download URL of the release's primary APK asset, when the release carries one. */
    val downloadUrl: String? = null,
)""",
    ),
    # ---- UpdateRepositoryImpl picks the APK asset (core) ----
    (
        "core/data/src/commonMain/kotlin/com/maxrave/data/repository/UpdateRepositoryImpl.kt",
        """import com.maxrave.kotlinytmusicscraper.YouTube
""",
        """import com.maxrave.kotlinytmusicscraper.YouTube
import com.maxrave.kotlinytmusicscraper.models.simpmusic.Asset
""",
    ),
    (
        "core/data/src/commonMain/kotlin/com/maxrave/data/repository/UpdateRepositoryImpl.kt",
        """                            UpdateData(
                                tagName = response.tagName ?: "",
                                releaseTime = response.publishedAt ?: "",
                                body = response.body ?: "",
                            ),""",
        """                            UpdateData(
                                tagName = response.tagName ?: "",
                                releaseTime = response.publishedAt ?: "",
                                body = response.body ?: "",
                                downloadUrl = pickApkDownloadUrl(response.assets),
                            ),""",
    ),
    (
        "core/data/src/commonMain/kotlin/com/maxrave/data/repository/UpdateRepositoryImpl.kt",
        """        }.flowOn(Dispatchers.IO)
}""",
        """        }.flowOn(Dispatchers.IO)

    private fun pickApkDownloadUrl(assets: List<Asset?>?): String? =
        assets
            ?.filterNotNull()
            ?.filter { it.name?.endsWith(".apk", ignoreCase = true) == true }
            ?.maxByOrNull { it.size ?: 0 }
            ?.browserDownloadUrl
}""",
    ),
    # ---- update dialog: direct APK download instead of the website ----
    (
        "composeApp/src/commonMain/kotlin/com/maxrave/simpmusic/App.kt",
        """                        confirmButton = {
                            TextButton(
                                onClick = {
                                    shouldShowUpdateDialog = false
                                    viewModel.showedUpdateDialog = false
                                    openUrl("https://simpmusic.org/download")
                                },
                            ) {""",
        """                        confirmButton = {
                            TextButton(
                                onClick = {
                                    val url =
                                        response.downloadUrl
                                            ?: "https://github.com/Loukious/SimpleMusic/releases/latest"
                                    shouldShowUpdateDialog = false
                                    viewModel.showedUpdateDialog = false
                                    openUrl(url)
                                },
                            ) {""",
    ),
]

def main() -> int:
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    failures = []

    # blanket repoint over all text files
    repointed = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d not in (".git", ".gradle", ".idea", "build", "mpv-natives", "ci")]
        for name in filenames:
            # fork-owned CI files reference upstream by name on purpose
            if name.startswith("fork-") and dirpath.replace(os.sep, "/").endswith(".github/workflows"):
                continue
            path = os.path.join(dirpath, name)
            try:
                with open(path, "rb") as fh:
                    data = fh.read()
            except OSError:
                continue
            if not any(marker in data for marker in (b"maxrave-dev/SimpleMusic", b"maxrave-dev%2FSimpleMusic")):
                continue
            text = data.decode("utf-8", errors="surrogateescape")
            for old, new in FORK_REPOINTS:
                text = text.replace(old, new)
            with open(path, "wb") as fh:
                fh.write(text.encode("utf-8", errors="surrogateescape"))
            repointed += 1

    # exact code edits, verified (staged in memory so partial edits are never written on failure)
    staged = {}
    edited = 0
    for rel, old, new in EXACT_EDITS:
        if rel not in staged:
            path = os.path.join(root, rel)
            try:
                with open(path, "r", encoding="utf-8", errors="surrogateescape", newline="") as fh:
                    raw = fh.read()
            except OSError as e:
                failures.append(f"{rel}: cannot read ({e})")
                staged[rel] = None
                continue
            crlf = "\r\n" in raw
            staged[rel] = [path, raw.replace("\r\n", "\n"), crlf, False]
        entry = staged[rel]
        if entry is None:
            continue
        norm = entry[1]
        if new in norm:
            continue  # already applied (idempotent)
        matches = norm.count(old)
        if matches == 0:
            failures.append(f"{rel}: pattern not found — upstream changed?\n---\n{old[:300]}\n---")
            continue
        if matches > 1:
            failures.append(
                f"{rel}: pattern matched {matches} times (ambiguous) — upstream changed?\n---\n{old[:300]}\n---"
            )
            continue
        entry[1] = norm.replace(old, new, 1)
        entry[3] = True
        edited += 1

    if not failures:
        for entry in staged.values():
            if entry is None or not entry[3]:
                continue
            path, norm, crlf, _ = entry
            out = norm.replace("\n", "\r\n") if crlf else norm
            with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
                fh.write(out)

    applied = edited if not failures else 0
    print(f"forkify: repointed {repointed} files, applied {applied} code edits")
    if failures:
        print("\nFAILED PATTERNS:", file=sys.stderr)
        for f in failures:
            print(f"  * {f}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
