# Working in Nexa Router Lab

Read the current implementation and evidence before changing behavior. Use the codebase knowledge graph for discovery when available and index the repository first if needed. Verify conclusions against the source files.

- Keep shared analysis in `routerlab/core.py`, format-specific logic in `routerlab/platforms/`, and model and carrier rules in `routerlab/devices/`.
- Require explicit device selection and reject unrecorded samples. Record source and verification limits for each supported hardware revision and firmware sample.
- Read firmware as data. Phase 1 permits local inspection only. Keep router writes, flashing, credential collection, and execution of firmware binaries outside this phase.
- Keep proprietary inputs, extracted content, credentials and generated reports outside Git. Use `.local/` for private working files. Commit only source, synthetic fixtures and reviewed research summaries.
- Run relevant checks and record what was actually verified, including the host platform and sample digest when applicable.
