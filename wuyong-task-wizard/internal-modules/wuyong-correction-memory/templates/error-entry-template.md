# Error Entry

```md
## ERR-YYYYMMDD-HHMMSS-001

**Logged**: YYYY-MM-DD HH:mm:ss CST
**Command**: command or tool name
**Exit Code**: numeric or unknown
**Area**: environment | dependency | test | tool | workflow | other
**Status**: unresolved | resolved | recurring
**Project**:
**Run ID**:
**Redaction Status**: sanitized

### Symptom
Short description of the failure.

### Context
Sanitized execution context. Do not paste raw secrets, full transcripts, cookies, or private connection strings.

### Diagnosis
Known or suspected cause.

### Suggested Fix
Concrete next recovery action.

### Sanitized Output
```text
Only redacted and truncated output belongs here.
```
```

## Notes

- Never store token, password, cookie, Authorization header, private key, or raw credential-bearing output.
- If unsure whether output is sensitive, summarize it instead of storing it.
