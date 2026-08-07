# External Reference Intake

External intake is part of Business Map source governance. Every intake uses the canonical fields from
`source-registry-rules.md` and `claim-source-rules.md`, plus one explicit adoption extension. Public research is permitted within the task boundary;
internal, restricted, login-only, paid or credential-backed access still requires authorization.

No-vendor is fail closed: retain metadata, a short original summary, claims and an adoption matrix. Do not copy
third-party source code, long copyrighted text, prompts, dashboards, plugin metadata, installers, private data
formats, credentials or session material. Failed or `review_required` sources cannot support adoption; partial
sources keep dependent claims `review_required`.

`scripts/external_reference_validate.py` delegates source and claim validation to the existing canonical
Business Map linters, then validates only the adoption/no-vendor extension. Use it with
`templates/external-reference-intake.schema.json`.
