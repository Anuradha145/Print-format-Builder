# Build report

## Delivered

- Frappe application package `print_studio` with the Print Studio module.
- `Print Studio Settings` Single with provider, encrypted API-key field, quotas, retention, role, paper, and consent controls.
- `Print Studio Job` and mapping-decision child DocTypes with private-upload reference, status, IR/output fields, audit fields, and permissions.
- A retention scheduler hook, a permission-checked Print Format integration endpoint, and a hook-only Print Format client integration.
- Marketplace collateral, CI/linter definitions, licence, assumptions, limitations, and a 1254px square logo.
- Content-validated PDF/image extraction, bounded page rasterisation, OpenAI and Anthropic provider adapters, and a schema-only analysis prompt.
- A deterministic compiler that accepts a small, validated data layout and emits custom Jinja Print Formats. It rejects invented fields and escapes labels instead of accepting model-authored HTML or Jinja.
- Private upload, consent, job-cap, background-job, polling, review/save Desk workflow. Saving always creates a new custom Jinja Print Format and records the Job linkage.
- Mapping-review persistence endpoint and a Print Format **Edit visually** entry point for generated formats.

## Verified

- Python compilation and JSON parsing of all DocType definitions.
- Package imports in the isolated environment: Frappe `14.101.1`, ERPNext `14.92.15`, Print Studio `0.1.0`.
- `pip check` passes in that environment.
- The installed v14 Print Format DocType exposes `standard`, `custom_format`, `print_format_type`, `html`, and `css`; Frappe v14 also exposes `doctype_js` and `scheduler_events` hooks.

## Verification run

- Python 3.14: `compileall`, Ruff format and lint, and 12 unit tests passed.
- Unit coverage includes extraction limits, provider response handling, layout validation, field injection rejection, compiler output, and static markup escaping.

## Remaining milestones

The full M3--M5 scope remains: rich per-element mapping UI, real-document/PDF preview, copy/page-layout compiler features, GrapesJS visual editor, revision history, golden fixtures, semgrep execution, and end-to-end Frappe v15/v16 site tests.

## Manual Marketplace checklist

- Approve the logo and capture the screenshots listed in `marketplace/SCREENSHOTS.md`.
- Record the demo video from `marketplace/DEMO_VIDEO_SCRIPT.md`.
- Publish support and privacy URLs, then replace the draft references.
- Recheck application-name uniqueness and Marketplace release-version requirements before submission.
