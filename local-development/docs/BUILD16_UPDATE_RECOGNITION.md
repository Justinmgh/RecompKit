# Build 16 (0.14.0) — update recognition

Build 15 device evidence: ZIP fixture successfully imported, SDK 18.2
detected. Re-importing the Build 15 update failed because only a
Build 15 manifest was supplied: the user's uploaded manifest exactly
matched the target digest, not the Build 14 prerequisite.

Build 16 retains the hash-bound copy-on-update transaction and unchanged
original project as a rollback copy. It validates update payload before
scanning the direct children of local Projects and Imports. The scanner
checks the target manifest, changed source hashes and project input
availability before declaring an update already applied. Matching old
manifest and changed-source hashes are necessary for the base; there
must be one unambiguous base. Missing bases report detected versions and
the required base when declared in the plan. Wrong/missing sources and
existing inconsistent destination are reported without replacement.
No build or signing is triggered by import.

Plan format remains v1, with optional base_build for clearer diagnostics.
Build 15 accepts this additional metadata. Separate app IDs remain to
avoid replacing the user's known-good installations. Sandbox boundaries
still require the intact previous project to be copied once between apps.

Host tests: 159 passed, including C selection policy and ZIP parser.
Foundation/iPadOS adapter and local ARM64 build are pending device tests.
No cloud build, Copilot, or new GitHub workflow.
