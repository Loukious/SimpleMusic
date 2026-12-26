# SimpleMusic fork CI

This fork tracks upstream [maxrave-dev/SimpMusic](https://github.com/maxrave-dev/SimpMusic)
without ever rebasing. The `dev` branch is **regenerated** on every sync:

```
upstream dev ──clone──▶ fresh checkout
                         │
              ci/transform.py   (deterministic rebrand: user-visible text only,
                         │       packages / schemes / infra URLs stay upstream's)
              vendor `core`     (the submodule becomes plain files — the fork
                         │       cannot push into maxrave-dev/core)
              ci/forkify.py     (repoint to Loukious/SimpleMusic, GitHub update
                         │       check, direct-APK download button)
              ci/apply_startup_patch.py (check and remove startup prompts)
                         │
              drop CLAUDE.md    (upstream's agent instructions — the fork does
                         │       not carry the file at all)
              replace CI        (upstream workflows out, fork workflows in)
                         │
                force-push ──▶ fork dev ──▶ version changed? ──▶ FOSS APK release
```

Because the rebrand is a script re-applied to a *pristine* upstream checkout,
upstream edits to any renamed line are absorbed silently — a rebase of the
same diff would conflict on every single one.

## Workflows

| Workflow | Trigger | What it does |
|---|---|---|
| `fork-sync.yml` | daily cron + manual | Rebuild `dev` from upstream, rebrand, vendor `core`, force-push, then call the release job |
| `fork-release.yml` | called by sync, push to `dev`, manual | Build the FOSS APK (`isFullBuild=false`), tag `v<version-name>`, publish a GitHub Release with the APK as an asset. Skips itself when the tag already exists, so it only actually builds when the version changed |

`ci/remove-startup-prompts.patch` removes the Home launch promotions, lyrics
contribution request, YouTube sign-in reminder, and automatic notification
permission prompts. The automatic app update dialog still opens when a newer
version is available. Notification permissions are available from the
Notifications screen's Settings action.

The release chain is a **reusable-workflow call, not a pushed event**: the
default `GITHUB_TOKEN` cannot dispatch `workflow_dispatch` events (403
"Resource not accessible by integration") and — the subtler trap — a
`GITHUB_TOKEN` push does **not** trigger `on: push` workflows at all
(GitHub's recursion guard). So `fork-sync.yml` finishes by calling
`fork-release.yml` as a `workflow_call` job in the same run, against the dev
HEAD it just force-pushed. Pushes made with real user credentials still
trigger the release workflow directly.

### Signing compatibility

The upstream Android release UI check compares the APK signature against **upstream**
F-Droid signing-key metadata. Our releases use our own keystore, so that check
would incorrectly block both regular and vivo releases. `ci/forkify.py` makes
an exact, verified edit to the **shared** `androidApp/.../MainActivity.kt` to
omit the check on every rebuild. If upstream changes the call site, sync fails
rather than silently restoring the blocking behavior.

Android still verifies that APK updates have the installed application's signing
certificate. Keep a stable fork keystore; this change is not a substitute for
release signing. The check's removal means upstream's anti-repack UI screen
does not protect this fork. Regression tests: `python -m unittest discover -s ci
-p 'test_*.py' -v`.

**Existing releases are not rebuilt by this fix alone.** The release workflow
skips any version tag that already exists; publish a new version to ship a
corrected APK.

The in-app update checker (`core/…/Ytmusic.kt`) queries
`api.github.com/repos/Loukious/SimpleMusic/releases/latest`; the update
dialog's Download button opens the release's `.apk` asset directly.

## One-time setup

1. **Create the fork repo** (a fresh repo, not a GitHub fork, so GitHub's
   fork UI doesn't interfere): `Loukious/SimpleMusic`.

2. **Push this branch as `dev` and make it the default branch** (scheduled
   workflows only fire from the default branch):

   ```bash
   git remote add fork https://github.com/Loukious/SimpleMusic.git
   git push fork dev
   # Settings → Branches → default branch → dev
   ```

3. **Signing key** (recommended — see below): generate a keystore and add the
   secrets. Then run **Actions → Fork sync → Run workflow** once to verify the
   whole chain, and **Fork release** for the first release.

## Stable APK signing

Without secrets, the release workflow generates a throwaway keystore each
run. Android refuses to install an update whose signature differs from the
installed app, so every release would require uninstall + reinstall. Fix it
once:

```bash
keytool -genkeypair -v \
  -keystore simplemusic.jks \
  -alias simplemusic \
  -keyalg RSA -keysize 4096 -validity 10000 \
  -storepass '<KEY_STORE_PASSWORD>' -keypass '<KEY_PASSWORD>' \
  -dname "CN=SimpleMusic, OU=Fork, O=Loukious, C=US"

base64 -w0 simplemusic.jks > simplemusic.jks.b64
```

Add four repository secrets (**Settings → Secrets and variables → Actions**):

| Secret | Value |
|---|---|
| `BASE_64_SIGNING_KEY` | contents of `simplemusic.jks.b64` |
| `KEY_STORE_PASSWORD` | the `-storepass` |
| `ALIAS` | `simplemusic` |
| `KEY_PASSWORD` | the `-keypass` |

Keep `simplemusic.jks` somewhere safe (not in the repo) — it is the only way
to ship an update your users can install in place.

## When upstream changes something the scripts touch

`ci/forkify.py` applies its code edits with **exact-match verification**: if
upstream refactors `Ytmusic.kt`, `UpdateRepositoryImpl.kt`, `UpdateData.kt`
or the update dialog in `App.kt`, the sync run **fails loudly** with the
pattern that no longer matches instead of silently shipping a half-patched
build. When that happens, update the `EXACT_EDITS` block in `ci/forkify.py`
against the new upstream source.

`python ci/apply_startup_patch.py upstream` checks each edit in
`ci/remove-startup-prompts.patch` before applying it. Keep each independent
deletion in its own hunk with zero context so changes to neighboring imports,
declarations and coroutine jobs do not invalidate it. For insertions into an
existing file, include enough context to locate the insertion uniquely.
If a target is missing or ambiguous, review the named hunk against the
rebranded source after `forkify.py`. Run `python -m unittest discover -s ci`
to check the regression cases.

`ci/transform.py` never fails: it is pure string replacement and re-applies
cleanly whatever upstream does.

## Release APK correctness and signing identity (2026-10-20)

The publishing workflow **must** select the signed universal APK explicitly:
`androidApp/build/outputs/apk/release/SimpleMusic-foss-universal-release.apk`.
The previous `find '*.apk' | head -1` selected an x86_64-only APK in v2.3.0.
The workflow verifies the APK signature and that all 3 Android ABIs are present
before upload.

Never generate throwaway release keys. The working GitHub Actions signing key
matches the certificate in v2.1.0 and v2.3.0 (SHA-256
`3f6d5b9742bc2510c1f7a1f2cf55fcefab57219c4e778e2b4ce129b8b0ce476a`).
The v2.2.0 release was signed with a temporary different key, and existing
v2.2.0 installations cannot be updated in place using the stable key; users
must back up their app data before any uninstall/reinstall.

Use **Actions → Fork release → Run workflow** and enable
`repair_existing_release` only to replace a known-broken APK asset for an
existing tag. Normal scheduled sync/release runs will continue to skip tags
that already exist. The replacement is performed only after build, signature,
and ABI verification succeeds.
