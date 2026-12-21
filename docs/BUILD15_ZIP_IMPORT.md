# Build 15 (0.13.0) candidate — direct ZIP import

Build 14 was installed on the user's iPad. Screenshots show the iPadOS
directory-only document picker navigating the correct extracted update
folder without any selection/open action. Maximizing and long-press did
not help. Treat the folder picker as unsuitable on this device. The
compiler pipeline remains Build 13/14; this batch specifically fixes UX.

## New import flow

- Import ZIP (project / update) opens a ZIP-file picker (UTTypeZIP, asCopy).
  Select the actual ZIP rather than a directory; no extraction required.
- If the system picker also fails, copy the ZIP into the automatically
  created local Imports folder, then tap Import from local Imports folder.
  A local extracted project or update folder may also be chosen this way.
- An update automatically searches direct child directories of Projects
  and Imports for the exact base manifest SHA-256. One matching base is
  required; ambiguous/missing bases produce explicit refusal. The existing
  Build 14 updater validates changed-source hashes and creates the new
  project in a private staging directory before publishing.
- If the current app has a separate sandbox, copy the intact previous
  SelfHostProject folder once from its previous storage into Imports.
  No duplicating by hand, no individual source substitutions. It is not
  possible to read arbitrary private app containers without permission.
  Existing projects are preserved; no automatic build or signing.
  For future releases a stable bundle ID could reduce copying, but would
  replace the installation and is not enabled in this candidate.

## ZIP safety and limitations

Portable C parser uses zlib for raw DEFLATE and CRC-32. Reads classic
single-disk ZIP, stored/deflated files, maximum 16 MiB compressed,
64 MiB uncompressed total, 8 MiB per file, 512 entries, 16 path components.
No ZIP64, encryption, descriptor records, non-ASCII names or special
files. Rejects path traversal, duplicate case-insensitive paths, invalid
central/local headers, overlapping records, CRC and size mismatch.
Unsupported archives can be extracted in Files and put in Imports.
All writes occur within a unique temporary directory; no project is
published unless extraction and validation finish successfully. Regular
project import retains existing Build 14 folder-copy limits. SHA-256
checks detect corruption, not provenance/authenticity. Only trust
updates you obtained from an authorized source.

## Installation and tests

One final manual patch from Build 14: main.m replacement, new
rk_zip_import.h, new manifest identity and explicit system library z
(zlib was already validated by RKExtended). Keep rk_update.h and all
existing toolchain inputs. Install Build 15 separately.

1. Launch Build 15; self-test 84.
2. Select RKExtended.zip directly; project appears in Projects. Sign/run
   expected 42. A repeated import refuses the existing destination.
3. Put intact SelfHostProject-Build14 in Build 15 Imports. Select the
   original Build15 update ZIP directly. Expected new
   Projects/SelfHostProject-Build15, original unchanged. No build starts.
4. Repeat with local Imports ZIP instead of picker on a clean destination
   (or expect existing-project refusal). Verify wrong base fails.
5. The native iPad UI and self-host zlib link are not tested on Linux.
   154 local tests passed, including actual C parser/zlib integration.
   No cloud build/Copilot.
