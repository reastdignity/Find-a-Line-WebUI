---
paths:
  - "search.py"
  - "mapping.py"
  - "jobs.py"
  - "sources/choose.py"
  - "viewer/src/types.ts"
  - "viewer/src/result/view/ResultSummary.tsx"
---
# The source choice's notes (`source_notes`)

- `source_notes` ([{code, params}]; absent: none): `choose.Reason.notes` -> `Plan.source_notes` -> run.json
  (`save_run`) and the head (`map_head`), kept by `runs.public_meta`, `without_identity` and runs.js;
  `RunHead.source_notes` (`types.ts`); drawn by `SourceNotes` (`ResultSummary.tsx`) from `ui.result.<code>`. A new
  code needs that text and its entry in `SOURCE_NOTES`; an unknown code draws nothing. A form's warning is `Reason.warning`, apart.
- A web job chooses its source in the download phase only: the notes reach the compute phase as
  `source_notes.json` in the job folder (`jobs.py`, as `tile_core.json`).
