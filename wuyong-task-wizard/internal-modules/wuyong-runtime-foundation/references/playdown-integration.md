# Playdown Integration

Playdown remains sequential by default with `active_slice_limit: 1`.

It may use runner primitives for sequential_pipeline, barrier_join, cache_lookup, cache_store, worktree_prepare, synthesize and closeout. It delegates agent launch to habit + spawn driver, worktree isolation to worktree adapter and cache to agent result cache.
