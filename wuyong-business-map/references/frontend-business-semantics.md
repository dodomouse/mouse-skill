# Frontend Business Semantics

Business Map owns page/control meaning, business objects, user intent, expected results, manual/testcase mapping
and click paths. Source routes/components/dependencies remain Code Map facts and are referenced by evidence links.

Each control records page/route, component, label/type, locator hint, business meaning/object, action,
preconditions, expected result, related API/state, source evidence and `verified|likely|unverified` confidence.

Each manual/testcase mapping records source, original step, interpreted intent, target page/control, action,
input, assertion, gap, source evidence and confidence. Each click path has an explicit navigation path; every
step records instruction, locator, input, wait condition, assertion/evidence and status. `left_click`,
`right_click`, `context_menu`, `secondary_click` and desktop `hotkey` are ordinary business interaction
semantics. This map does not carry execution authorization, confirmation tokens or `manual_only` policy;
credential, production and irreversible boundaries remain in Policy/Chrome.
The schema is closed to unknown fields, and the validator explicitly rejects retired execution-policy fields
such as `execution_mode`, `authorization_status`, `executable_action` and desktop confirmation markers.

Use `scripts/frontend_business_semantics_validate.py` and
`templates/frontend-business-semantics.schema.json`.
