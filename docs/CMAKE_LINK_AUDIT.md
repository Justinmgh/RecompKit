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
