# Build 11 preparation: CMake link inventory

The compile database describes compilation, not the final link. This read-only
helper inventories link fragments of a selected executable target produced by the
CMake File API codemodel v2. It does not configure the project, run any compiler
or automatically generate a manifest.

For an original or authorized project with an existing build configuration, on
the development host request the File API before configuring locally:

    mkdir -p build/.cmake/api/v1/query
    touch build/.cmake/api/v1/query/codemodel-v2

Configure with the project's existing iOS options (not a fresh default
configuration). In build/.cmake/api/v1/reply, use the index and codemodel of
the intended configuration to identify the executable target JSON; do not
select the first file by filename when several targets/configurations exist.

    python3 scripts/audit-cmake-link.py path/to/target-Sample-Release-XYZ.json

The JSON lists ordered inputs (including duplicate archives), framework names,
search paths, system libraries, response-file references and unmapped arguments.
Every review item refers to a zero-based index in ordered_inputs. Exit 0 means
the inventory was generated, not that RecompKit can link the target. Missing or
malformed required inputs return exit 2. Run the existing
manifest-from-compdb.py --audit separately for compile commands.

Review archive platform/index and locations, resolved framework dependencies,
weak linkage, linker flags, generated sources/resources, SDK and signing before
conversion. Fragments are POSIX-tokenized; no shell expansion or response-file
expansion is performed. File API fragments and dependencies are not the complete
executed command or proof of transitive linkage. Nothing is changed on disk.
No automatic app manifest is emitted, and compatibility is always
not_established until device validation.

Local regression:

    python3 -m unittest discover -s tests -p 'test_audit_cmake_link.py' -v

These tests use synthetic target JSON; real CMake-generated iOS target replies,
full repository regressions and on-device linking remain unverified.

## Combined project preflight (Build 11)

When the compile database and File API target JSON come from the same
configured build, combine the existing compile audit with source-set checking
and the link inventory:

    python3 scripts/preflight-cmake-project.py /path/to/portable-project \
      /path/to/build/compile_commands.json /path/to/target-Sample-Release.json \
      --name Sample --bundle-id dev.example.sample \
      --library-target 'Engine=engine/*' --per-target-settings \
      --library-target-json 'Engine=/path/to/target-Engine-Release.json'

Use matching converter options (`--framework`, `--static-library`,
`--resource`, `--exclude`, `--target-deps`, `--library-target`,
`--per-target-settings`). If the CMake top-level source directory is inside
the portable root, specify it with `--cmake-source-root`. Paths in File API
source entries are relative to that CMake source directory or absolute, as
specified by the [CMake File API documentation](https://cmake.org/cmake/help/latest/manual/cmake-file-api.7.html).
Explicit `--library-target-json NAME=PATH` entries cross-check the compiled
source sets of selected STATIC_LIBRARY targets against the corresponding
manifest groups; omitted groups remain unverified. Dependency IDs are not
used to infer transitive links or target assignments.

The combined JSON contains compile blockers, ordered linker inputs, explicitly
listed generated sources/headers and their availability inside the portable
root, plus missing/extra translation units. It refuses missing or symlinked
generated inputs, mismatched source sets and unsupported compile options.
The command never generates files or executes CMake or compile commands.
It deliberately does not resolve or validate library ABI, framework contents,
unlisted generated headers, source freshness, resource contents or signing.

Exit 2 means a blocker or malformed input; a structured report is emitted for
detected compatibility blockers, while malformed JSON/metadata is reported on
stderr. Exit 0 means compile and source-set checks found no blocking issue
in the supplied records; link/device review is still required. There is no
"ready to build" or "device compatible" result.

Regression check:

    python3 -m unittest discover -s tests -p 'test_preflight_cmake_project.py' -v

Coverage includes independent library target mismatches, missing generated
headers, source-root remapping, CLI exit codes and unchanged project files.
Synthetic inputs only; a real CMake-generated iOS project remains necessary
before first device acceptance.
