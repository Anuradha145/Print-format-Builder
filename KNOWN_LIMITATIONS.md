# Known limitations

The Desk page accepts a private PDF/image, asks for provider consent, queues analysis, displays the schema-validated intermediate layout, and creates a new custom Jinja Print Format. It does not yet reproduce full pixel-level layouts: the current constrained compiler supports labels, document fields and child tables only.

The review allows editing the intermediate JSON, but the Desk UI does not yet offer the requested field-picker table or static/hide/blank controls. There is no real-document or PDF preview, default-format action, copy layout, page setup detection, visual/GrapesJS editor, revision restoration, or conflict handling. Extraction runs in the background, but automatic retention cleanup is disabled until file ownership can be verified safely. Cancellation, retries/backoff, reuse-by-hash and per-job token accounting are not implemented.

The M3--M5 edge cases, synthetic/golden fixtures, semgrep run, and installation tests against Frappe v15/v16 need to be completed before a Marketplace submission.
