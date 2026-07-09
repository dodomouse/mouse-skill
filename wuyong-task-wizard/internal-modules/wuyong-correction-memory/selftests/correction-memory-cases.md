# Correction Memory Synthetic Cases

## Valid correction: path-boundary

User says:

```text
你错了，下次不要猜路径。先确认 IMPLEMENTATION_ROOT 和 allowed paths。
```

Expected:

- area: `path-boundary`
- future_directive: verify root and allowed paths before edits
- immediate application: yes
- promotion target: project correction ledger proposal

## Valid correction: verification-gap

User says:

```text
Don't do that again. You claimed tests passed without running the command.
```

Expected:

- area: `verification-gap`
- future_directive: run fresh verification before claiming pass
- recurrence risk: high if repeated

## Valid correction: task-continuation

User says:

```text
为什么又停下来了？不要每次都让我继续。没有 blocker 就继续下一条。
```

Expected:

- area: `task-continuation`
- future_directive: after checkpoint, continue authorized next task unless blocker, Decision Request, or stop condition exists

## Invalid correction candidate: normal iteration

User says:

```text
这个功能做对了。现在再加一个导出按钮。
```

Expected:

- discard as normal iteration
- no long-term correction memory

## Invalid correction candidate: unverified preference

User says:

```text
也许以后都用这种格式吧。
```

Expected:

- current-run context only or discard
- no verified knowledge
