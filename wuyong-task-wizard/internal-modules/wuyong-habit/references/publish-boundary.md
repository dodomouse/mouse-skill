# Publish Boundary

Publish is separate from habit implementation profiles.

```yaml
publish_intent: none | commit | commit_and_push
commit_authorization: pending | confirmed
push_authorization: pending | confirmed
```

Commit and push do not trigger lite/full/ultra selection. Publish must use a single Integration/Publish Owner. Worker agents must not commit or push. Force push is always blocked.
