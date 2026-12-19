# RecompKit 0.5.0 (build 7) acceptance

Back up SDK and Projects before replacing an older app. Install RecompKit-0.5.0-build7-bootstrap.ipa, load the authorized iPhoneOS SDK, and open Projects. Old example folders are not overwritten. New project folders are created only if absent.

## Test in order

| Project | Expected |
| --- | --- |
| Compiler self-test | 15 passed steps including an intentional syntax diagnostic, isolated 8-byte cache eviction/clear test, output IPA showing 84 |
| SourceLibraryExample | 2 cold cache misses; indexed standalone .a with two members, SHA-256 and size recorded; no IPA or signing needed |
| ArchiveExample | 6 cold misses; two generated archives Left and Right (one object each); linked and signed IPA displays 108 |
| ScaleExample | 260 cold misses; two generated archives (128 members each); linked and signed IPA displays 3072 |
| ScaleExample again (unchanged) | 260 hits if cache fits; preprocessing/link/archive steps rerun; same expected screen |
| ResumeExample (intentional error) | First build fails at preprocessing finish.c, 12 completed sources; no IPA |
| ResumeExample after repair | Delete the first #error line from finish.c, close/reopen RecompKit if necessary, rebuild; 12 hits and 1 miss on a clean initial attempt, signed IPA displays 84 |

Cold counts assume unchanged SDK/compiler and a clean per-project object cache. To verify the standalone archive externally, export it into a backup-safe copy of LibraryExample/libs as libfactor.a, replacing only the copied project's original archive, then build that copy (108). Keep the original LibraryExample intact. A .a is not an installable app; sign only the resulting IPA.

For ScaleExample header testing, optionally edit parts/part.h: change RK_PART_VALUE 1 to 2. Expect 256 misses (both archive groups), 4 unrelated hits and 6144. Revert afterward. The 260 file example uses intentionally small sources; not a benchmark for a large real-world app.

Reports include translation_units, completed_translation_units, product_type, built_libraries (SHA-256/member count/bytes), output_filename and output_bytes. For standalone archive, archive/ archive_sha256 and archive_bytes replace IPA-specific metadata. Report the first failing step if applicable. An intentional recovery failure differs from an OS kill; forced termination/restart remains a separate test.

## Limits
The indexed archive writer creates deterministic regular Darwin archives from ARM64 iOS relocatable objects; no fat binaries, bitcode, nested archives, dynamic libraries, arbitrary linker flags or archive mutation. Each archive is capped at 512 MiB (including headers and the symbol table), up to 512 members. Device objects require supported Mach-O load commands and a bounded symbol table. The user project must be trusted source code. Ordered local targets share compile options and do not implement a general dependency graph or CMake. No parallel compilation or mid-invocation resume is implemented. Rerunning uses verified completed object entries and regenerates archives/link output.
