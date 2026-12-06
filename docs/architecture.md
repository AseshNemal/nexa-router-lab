# Architecture

| Layer | Responsibility |
| --- | --- |
| CLI | Requires a device ID and emits JSON and reserves a private run directory for extraction. |
| Core | Checks files by length and SHA-256, inventories ZIP metadata and hashes a member without extracting it. |
| Archive | Validates bounded CPIO newc entries and materializes regular files in an empty private directory. |
| Platform | Interprets platform-specific image data. Balong walks the recorded partition chain and reports bounded stored payload ranges. |
| Device adapter | Records exact samples, associates them with a firmware release and defines partition roles, evidence paths and sample-specific extraction rules. |
| Tool runner | Checks the recorded sample inside the optional Linux guest before invoking a fixed file-only command. |

Add a device adapter and register its explicit ID only after obtaining a verified research sample. Reuse a platform implementation when the format and semantics are supported by evidence. Keep hardware revision, carrier variant, compatibility evidence and recovery notes with each adapter.

A SHA-256 match associates the file with this lab's sample record. Device authenticity and flash compatibility require independent evidence. Phase 1 exposes no deployment path. Any future deployment design must independently identify the connected device, validate signed image provenance and hardware compatibility, and require a proven recovery procedure before allowing writes.
