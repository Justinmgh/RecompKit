# Build 11 package: manifest-driven portable projects

The preflight and converter are separate from device compilation. After
configuration and manifest review, the host can now prepare a bounded
portable project without copying the entire repository/build tree. The
existing Build 10 app consumes the same unchanged recompkit.json format.

## 1. Inspect before copying

    python3 scripts/export-portable-project.py plan /path/to/project \
        --extra LICENSE --extra app/private_headers \
        --generated-spec generated-spec.json

Optional flags are examples; only specify paths that exist in the source.
The project must contain recompkit.json. The plan lists source files,
include directories (recursively copied), declared target-specific inputs,
imported archives, embedded framework directories, resources and explicit
extra paths, with counts and bytes. Neighboring headers, generator scripts,
licenses and build inputs that are not declared in those paths must be
explicitly reviewed and added where needed. It does not infer a CMake
dependency graph or search #include directives. Run the existing
CMake preflight first for configured projects.

Generated-spec verification is optional. When selected, the existing
prepare-generated.py operates in check-only mode: the specified outputs
must already exist with the expected content; their templates/spec and
generated files are automatically included in the export. An outdated
header is not silently regenerated. Run the generator separately and
review its output if a refresh is wanted.

This tool uses a stricter transport policy than the app: printable ASCII
relative paths only, no hidden files, suspicious path components, SDK
directories, common private-key/provisioning extensions, symlinks, special
files or case-insensitive collisions. It copies at most 16,384 files,
8,192 directories and 2 GiB of data, with a 32-component path cap.
This is not secret detection; review the plan before exporting trusted
source material, and never export an SDK, credentials or proprietary
third-party content without authorization.

## 2. Verify prebuilt archive inputs

On a local host with a C compiler, build the trusted RecompKit validator:

    cc -std=c17 -Wall -Wextra -Isrc scripts/check-rk-archive.c \
        src/rk_archive.c -o /tmp/check-rk-archive

    /tmp/check-rk-archive /path/to/library.a

The CLI is a thin wrapper over the exact C parser used by the app. It
rejects malformed, unindexed, wrong-architecture and simulator archives;
it returns the member count, not a proof of complete symbol-table,
relocation or ABI validity. No project compiler command is executed.
Always use the trusted helper you built, not an executable from a project.

A plan without a checker marks archives as unverified. An export declaring
static_libraries requires the explicit checker, which runs before and after
copying. The archive order in the manifest is preserved. Embedded frameworks
are copied as declared but their Mach-O ABI/signing must still be checked
separately by RecompKit; they are marked for review in the plan. No framework
validator is silently substituted.

## 3. Export and verify

    python3 scripts/export-portable-project.py export /path/to/project \
        --destination /path/to/new-portable-project \
        --archive-checker /tmp/check-rk-archive \
        --extra LICENSE --generated-spec generated-spec.json

The destination must not exist and must be outside the source tree. No
source files are changed. Do not edit the project concurrently with export.
If copying fails, the partial output has no final portable.lock.json; use
a new destination rather than silently overwriting an existing project.

    python3 scripts/export-portable-project.py verify /path/to/new-portable-project \
        --archive-checker /tmp/check-rk-archive

The lock records each copied file's SHA-256 and length, directories and
archive member counts. Verify checks manifest-declared paths, exact file
and directory inventory and hashes, with optional native archive
revalidation. This detects accidental modifications, not a malicious actor
who can replace both lock and data, nor does it verify source freshness
except for an explicit generated spec. The lock describes export-time
contents: legitimate edits on iPad after export will invalidate the lock.
Copy the verified folder to Projects in RecompKit. There is no automatic
compilation or signing.

## 4. Automated RKMultiTarget acceptance

The existing report verifier now supports:
- multi-cold: 0 hits / 99 misses.
- multi-warm: 99 hits / 0 misses.
- multi-math-change: 67 hits / 32 misses, all misses in Math.

    python3 scripts/verify-build.py verify /path/to/build-folder --case multi-math-change

Checks include source/target identities and settings, three archive member
counts, resource inventory, the complete 205-stage journal, and per-object
cache transitions. A wrong target with the same aggregate hit/miss counts
fails. For future benchmarking, multi-warm is also available for the
existing repeated-run comparison mode. The report verifier does not
verify signed launch; retain the device screenshot or other launch evidence.

## Verified here

- The actual generated RKMultiTarget fixture exports 106 locked files
  (99 translation units); its CMakeLists and host entrypoint are omitted
  unless explicitly included.
- Native C archive-checker tested on structural Mach-O fixture archives
  and rejects a real incompatible host archive.
- The tester's actual 21:26 CET incremental build report and journal pass
  the new multi-math-change case (205 stages, 67 hits, 32 misses).
- No cloud runs or Copilot invoked. Actual external iOS archive linkage,
  general CMake configuration and exporting arbitrary large projects are
  not proven by these tests. The exporter is host-side, not a new iPad
  compiler binary or an in-app project-import interface.
