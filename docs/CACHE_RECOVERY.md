# Object-cache interruption recovery

The project builder is serial. On every project build, before preprocessing, it prepares the private object cache and removes abandoned writer staging directories named .pending-<UUID>. It reports cache_recovery.available and cache_recovery.pending_directories_removed. This runs even if every object is a cache hit. Other files, invalid names and symbolic links are not removed. A missing cache may be created; a symlink/non-directory root or failed cleanup disables caching for this build rather than accessing an unsafe cache.

Restores are staged beside the destination, verified against the SHA-256, then moved into place. A failed restore does not leave a partial object at the destination or overwrite an existing destination. The cache writer verifies the staged copy before publication. A successful compiler exit without a nonempty regular output is an error. The report counts unsuccessful cache writes in cache_store_failures; these are nonfatal when a valid compiled object exists. completed_translation_units is updated inside the object stage before that stage's report is saved.

The existing length-framed content-addressed key includes the compiler executable hash, SDK version/path, source and language, flags and full preprocessed bytes. Every retry still preprocesses each translation unit: direct and transitive include changes are observed without a dependency graph or mtime heuristics. Archives and link always regenerate. A new compiler binary invalidates old cache keys, as before.

## Verification

- Linux: 54/54 host tests passed, including a new regression for transitive include edits; no Foundation execution.
- macOS Foundation driver (pending): simulate a stale pending directory; check cleanup on startup and idempotence; retain completed cached objects and unrelated files; reject linked and non-directory cache roots; verify destination collision preservation and no staging residue.
- iPadOS (pending): on a cold ScaleExample build, force-close RecompKit after several object stages complete. Relaunch, select the same SDK and project, rebuild. Verify completed cached objects hit, remaining objects compile, final signed app displays 3072. Check cache_recovery and completed_translation_units in diagnostics. Do not expect the same UUID or continuation inside the interrupted compiler call; a real process termination test is distinct from the deliberate ResumeExample syntax error. If the device evicts cache entries or the app is reinstalled, hit counts may differ.

This is restart-by-retry, not an in-flight compiler checkpoint, a cross-project scheduler, or a power-loss durability guarantee. No automatic deletion of past build reports or user projects is introduced.
