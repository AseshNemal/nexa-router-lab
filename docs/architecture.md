# Architecture

| Layer | Responsibility |
| --- | --- |
| CLI | Requires a device ID, emits JSON, and reserves private `.local/` run directories for extraction and reports. |
| Core | Checks files by length and SHA-256, inventories ZIP metadata and hashes a member without extracting it. |
| Archive | Validates bounded CPIO newc entries, materializes regular files, and supports parse→repack round-trips. |
| Analyze | Classifies partition payloads, ELF metadata, startup scripts and modifiability limits from extraction trees. |
| WebUI | Decompresses gzip assets, builds an API inventory from JS and `authority.xml`, and serves a localhost mock preview. |
| Package | Validates Balong CRC-16 header/payload checksums, reconstructs unmodified containers, and verifies CPIO/filesystem round-trips; does not emit deployable modified firmware. |
| Customize | Maps independently customizable APP/WEBUI surfaces while keeping original firmware and custom overlays separate. |
| Trust | Distinguishes CRC packaging checks from cryptographic signature metadata and compares experimental payloads offline. |
| Overlay | Builds non-deployable experiment workspaces with overlays, CPIO rebuilds, CRC self-tests and change reports. |
| Deploy | Emits a blocked deployment-readiness assessment until authenticity, compatibility and recovery gates pass. |
| Extend | Summarizes ABI, library dependencies, startup surfaces and SIM-lock research limits for custom software work. |
| Platform | Interprets platform-specific image data. Balong walks the recorded partition chain, checks `HWEW11.1`, and reports stored payload ranges plus header extension sizes. |
| Device adapter | Records exact samples, associates them with a firmware release and defines partition roles, evidence paths and sample-specific extraction rules. |
| Tool runner | Checks the recorded sample inside the optional Linux guest before invoking a fixed file-only command. |

Add a device adapter and register its explicit ID only after obtaining a verified research sample. Reuse a platform implementation when the format and semantics are supported by evidence. Keep hardware revision, carrier variant, compatibility evidence and recovery notes with each adapter.

A SHA-256 match associates the file with this lab's sample record. Device authenticity and flash compatibility require independent evidence. Phase 1 exposes no deployment path. Any future deployment design must independently identify the connected device, validate signed image provenance and hardware compatibility, and require a proven recovery procedure before allowing writes.
