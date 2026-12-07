# Known limitations

The Desk page accepts a private PDF/image, asks for provider consent, queues analysis, displays the schema-validated intermediate layout, and creates a new custom Jinja Print Format. It does not yet reproduce full pixel-level layouts: the current constrained compiler supports labels, document fields and child tables only.

Local matching runs without an AI key and needs selectable PDF text. It suggests parent fields from short labels; it does not interpret comments, detect child tables, preserve the reference layout, or OCR scanned files. Unmatched elements are not yet presented for mapping, so the resulting draft is incomplete and must be reviewed.

The review offers a basic field picker and hide control for generated blocks, plus advanced JSON editing. It does not yet offer confidence levels, blank/static decisions, or individual child-table column mapping. Named copies can be configured, but automatic copy detection is not implemented. There is no real-document or PDF preview, default-format action, page setup detection, visual/GrapesJS editor, revision restoration, or conflict handling. Extraction runs in the background and cancellation prevents subsequent stages, but an already running provider request cannot be interrupted. Automatic retention cleanup is disabled until file ownership can be verified safely. Retries/backoff, reuse-by-hash and per-job token accounting are not implemented.

The M3--M5 edge cases, synthetic/golden fixtures, semgrep run, and installation tests against Frappe v15/v16 need to be completed before a Marketplace submission.
