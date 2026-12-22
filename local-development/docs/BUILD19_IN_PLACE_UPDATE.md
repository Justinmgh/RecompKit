# Build 19 (0.17.0): first same-ID update

Build 18 was installed and the user confirmed the migration step.
Target and base share manifest name RecompKit18 and Bundle ID
dev.recompkit.selfhost18. Only build/version increase and main.m changes.
The existing Build 18 stable manifest policy supports this update.

Build 19 adds a read-only workspace inventory in the startup log and
Storage panel: actual bundle identifier, expected stable identifier,
loaded SDK version/location class and local project-folder count,
with up to twelve names. This is diagnostic information, not proof
of previous container identity. It never recurses into private storage
or exposes absolute sandbox identifiers. The app attempts to load a
local SDK again on foregrounding if none is loaded and it is not busy.

## Acceptance — retain data, no uninstall
1. Keep the backup of SDK and source projects outside Build18 (the
   previously installed Build16 and its intact folders can be fallback).
   Back up any user projects that exist only in Build18 before installing.
2. In Build18, import this ZIP, build SelfHostProject-Build19, export IPA.
3. In FlareStore, ensure the same actual identifier/signing identity as
   Build18. Use update/overwrite only; if FlareStore wants to uninstall
   first or use a different app ID, stop. The IPA manifest identifier
   is dev.recompkit.selfhost18, but signing tools may rewrite it.
4. Launch updated app. Title must be build 19, startup summary reports
   actual identifier and SDK 18.2 (local). Projects list must retain
   SelfHostProject-Build18 and SelfHostProject-Build19; existing imported
   projects retained too. No copies or new SDK import in this step.
5. Self-test expected signed demo 84. Repeat Build19 ZIP import:
   Already applied: Build 19, nothing copied or built.

The app may be named RecompKit on Home Screen rather than RecompKit18
because Build18 sets the stable display name while packaging. Important:
the display name is not the bundle ID. No automatic app installation,
deletion, or backup is performed; user controls signing and install.
172 existing host tests passed. Native UIKit changes, signer identity
and actual iPadOS data retention still require device verification.
No GitHub Actions / Copilot.
