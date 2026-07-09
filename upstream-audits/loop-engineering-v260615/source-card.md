# Source Card: Loop Engineering 橙皮书 v260615

- source_type: user-provided PDF
- local_path: `/Users/wuyong/Downloads/Loop-Engineering橙皮书-v260615.pdf`
- title_metadata: `Loop Engineering`
- creator_metadata: `Chromium`
- producer_metadata: `Skia/PDF m148`
- created_at_metadata: `2026-06-15T05:22:12Z`
- observed_at: 2026-07-03
- pages: 32
- accessibility: text extracted locally with `pypdf`
- intake_mode: no-vendor summary only
- storage_decision: do not copy PDF into repository

## Summary

The PDF frames Loop Engineering as a layer above prompt, context and harness work. Its practical model is a repeated engineering loop that discovers useful next work, hands it to agents, verifies the output, persists state and decides the next run. It emphasizes that unattended loops also amplify mistakes unless independent checking and durable state are built in.

## Local Relevance

The source supports creating a narrowly scoped `wuyong-loop-task` facade because aiskill already has workflow runtime and runtime foundation runner capabilities. The new skill should capture loop task design, validation and state handoff without restoring old Supervisor-style execution.

## No-Vendor Boundary

This audit records only metadata, paraphrased claims and local adoption decisions. It does not copy long PDF passages, prompt packs, hook code, wrapper code, templates or third-party skill source.
