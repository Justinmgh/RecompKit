# Build 14 candidate (0.12.0) — easier project and update imports

This batch prioritizes the user's repetitive manual workflow. Build 13's
incremental and fully warm 99-TU/three-archive tests passed; other proposed
performance improvements are deferred. The proven compiler pipeline from
Build 13 is unchanged.

## Usage

One last manual self-host patch is required to install Build 14:
duplicate SelfHostProject-Build13, replace src/main.m, add src/rk_update.h,
replace recompkit.json, build with Build 13, sign/install independently.

From Build 14 onward, tap Import project / update.
- Select an extracted normal project directory containing recompkit.json;
  a validated new copy appears in Projects.
- Select an extracted update package directory containing update-plan.json,
  recompkit.json and replace-src. The button then becomes
  Select previous SelfHostProject. Select the previous version's full
  source project in Files (can be an accessible local folder belonging to
  the earlier app). The builder creates a new SelfHostProject-BuildN in
  its own Projects directory. The old project is not edited.
- Load an authorized SDK as before. Use the existing SDK folder picker
  if accessible rather than duplicating SDK data. Choose Projects to
  explicitly start the new build. No import starts a build or signs an IPA.

The update-plan generator is a host Python tool. It binds exact base and
replacement manifest SHA-256 values, relative source paths and original and
replacement source hashes. New files require absence at that path. Native
import requires a strictly increasing self-host build identity. The
manifest and changed files are verified again in staged copy. The final
project must pass the existing manifest validation. Hashes detect accidental
mismatches/corruption, not authenticity; use only trusted update packages.

The importer copies regular files and real directories only, capped at
32 levels, 50000 items and 8 GiB or available storage less a 256 MiB reserve.
It does not replace existing project folders or follow symlinks. Import
stages outside Projects and publishes only on success. A stale
selfhost.lock.json is removed only from the updated copy. The original
remains intact. It does not deduplicate all storage or verify every
unchanged file's hash, and concurrent edits of unrelated source files
during cloning are unsupported. Keep the source project idle during import.
The iOS picker may refuse cross-app folders; in that case copy the chosen
source directory once into an accessible location. ZIP extraction in Files
and external signing remain manual.

## Acceptance

1. Install Build 14 manually, verify self-test 84.
2. Select RKExtended folder via Import project / update. Build it normally.
   Select it again: the already-existing destination must be refused.
3. For a practice update, use the included Build 14 update package from
   within the Build 14 app and select intact SelfHostProject-Build13
   (exact original Build 13 package manifest and main.m). Expect
   Projects/SelfHostProject-Build14 in the new app. No build starts.
   Original base folder unchanged. Selecting same update a second time
   must refuse the existing destination; cancel before any source selection.
4. Wrong base manifest or modified main.m must fail before copying.
   Try on a copied test folder if testing manually, never alter a known
   working base. Check that the copied project is listed in Projects.
5. Native UI / security-scoped picker / clone/publish integration still
   require device testing. On Linux, 145 host tests pass, including
   five hash-plan generator tests. No cloud build or Copilot session.
