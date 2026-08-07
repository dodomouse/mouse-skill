# Frontend Business Semantics

Business Map owns page/control meaning, business objects, user intent, expected results, manual/testcase mapping
and click paths. Source routes/components/dependencies remain Code Map facts and are referenced by evidence links.

Each control records page/route, component, label/type, locator hint, business meaning/object, action,
preconditions, expected result, related API/state, source evidence and `verified|likely|unverified` confidence.

Each manual/testcase mapping records source, original step, interpreted intent, target page/control, action,
input, assertion, gap, source evidence and confidence. Each click path has an explicit navigation path; every
step records instruction, locator, input, wait condition, assertion/evidence and status. A normal
`left_click` may be executable after ordinary browser policy checks. `right_click`, `context_menu`,
`secondary_click` and desktop `hotkey` must remain `manual_only` and
`blocked_until_explicit_desktop_input_authorization`; they cannot carry an executable action.

Use `scripts/frontend_business_semantics_validate.py` and
`templates/frontend-business-semantics.schema.json`.
