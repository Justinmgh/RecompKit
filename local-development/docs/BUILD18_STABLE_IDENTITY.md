# Build 18 (0.16.0): stable app identity and automatic local SDK selection

Build 17 was installed and the user confirmed project import; signed
fixture result and repeat-update device result remain pending. Frequent
copying of SDK and source projects between app IDs is the user blocker.

The stable identity is dev.recompkit.selfhost18, with manifest name
RecompKit18 and monotonically increasing build/version. Build 18 is
compatible with the Build 17 importer, which still expects name and
bundle ID to match the new build number. Build 18 and later use the
same identity, while source folders remain SelfHostProject-BuildN.
The Build 18 packager displays stable self-host apps as RecompKit
(starting with the next app it packages). Other projects are unaffected.

The native check and host update-plan generator allow legacy IDs only
for builds 1–17; build 18 and beyond require the stable pair. Existing
exact SHA-256 manifest and changed-source checks, copy-on-update and
no-overwrite behavior remain enabled. The Build 18 app automatically
validates a local Documents SDK at launch via the existing SDK locator,
without downloading or copying the SDK or running a build.

## Migration (one final planned separate installation)
- Keep Build 17 installed, with its SDK and source project intact.
- Import Build18 ZIP in Build17, build the new source project, sign and
  install. Keep the original stable bundle ID and consistent signing
  identity. No old app uninstall.
- Copy the intact SDK and SelfHostProject-Build18 from Build17's
  Documents into the new Build18 app folder (Projects contains the
  project; SDK/iPhoneOS.sdk directly in Documents), only if absent.
  Copy other needed user projects; do not overwrite existing folders.
- Relaunch Build18. Expected: auto SDK selection (18.2 for current user)
  and project list. Self-test expected signed demo Result 84.
- Before first subsequent same-ID installation, back up SDK and Projects
  outside the app container. Do not select any uninstall/reinstall flow.
  Verify the next signed IPA has the identical actual installed bundle ID
  and compatible signing identity. Test marker file, SDK and projects
  before/after update. If signer forces app removal, abort that migration:
  retention is not guaranteed by RecompKit.

Native iPad/FlareStore data-retention behavior is unverified. No deletion
or automatic installation is implemented. 172 local tests passed,
including portable C identity checks, migration plan and stable future
update. No cloud actions or Copilot.
