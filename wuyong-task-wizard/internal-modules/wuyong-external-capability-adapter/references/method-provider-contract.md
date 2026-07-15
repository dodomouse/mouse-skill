# Method Provider Contract

| Phase | Preferred provider skill | Wuyong fallback |
| --- | --- | --- |
| brainstorming | `superpowers:brainstorming` | `wuyong-vertical-slice-planner` |
| planning | `superpowers:writing-plans` | `wuyong-vertical-slice-planner` |
| executing-plan | `superpowers:subagent-driven-development` | `wuyong-task-playdown` |
| tdd | `superpowers:test-driven-development` | `wuyong-tdd-slice` |
| debugging | `superpowers:systematic-debugging` | `wuyong-diagnose-loop` |
| requesting-review | `superpowers:requesting-code-review` | `wuyong-codereview` |
| receiving-review | `superpowers:receiving-code-review` | `wuyong-codereview` |
| verification | `superpowers:verification-before-completion` | `wuyong-verification-orchestrator` |
| branch-finishing | `superpowers:finishing-a-development-branch` | `wuyong-closeout-sync` |
| skill-authoring | `superpowers:writing-skills` | `wuyong-skill-auditor` |

`external_primary` requires verified provider identity, `present|installed`
provider status, exact host catalog callability, `version_status=audited-equal`
and an exact install-kind version: `codex-plugin=5.1.3`, while
`legacy-official-copy|legacy-official-clone=6.1.1`. These caller-visible fields are only admission
claims: `provider_trust.py` must independently rehash the canonical receipt and
all 11 audited method files. The marketplace plugin uses its 5.1.3 content
catalog; legacy copy/clone uses the v6.1.1 pinned Git commit catalog and the receipt
must bind that commit. Any missing, changed, unreviewed, older or newer live
observation yields `provider-observation-unverified` or
`provider-version-not-audited`, then uses the Wuyong fallback.
仓库态若提供 `external-projects/wuyong-external-capabilities.json`，其版本、来源与两套 hash catalog 必须与 packaged trust anchors 完全一致；安装态不要求把 repo-only `external-projects/` 复制进 `$CODEX_HOME/skills`。

只允许 `external_primary|legacy_fallback|blocked`。`external_primary` 仅生成 `ready_for_host` 交接，不伪称 provider 已执行；有副作用的执行路径必须唯一。物理删除 fallback 仍需要未来独立 evidence、消费者审计和 owner 决策。
