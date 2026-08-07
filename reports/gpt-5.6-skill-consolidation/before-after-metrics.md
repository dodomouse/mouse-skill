<!-- GENERATED SNAPSHOT: derive current counts from wuyong-skill-versions.md, internal-modules/registry.json and retained source files. -->

# GPT-5.6 Skill Consolidation Before/After Metrics

状态：`final-worktree-measurement`

生成时间：`2026-08-07T00:45:57Z`

## 结果

| 指标 | Before | After | 变化 | 降幅 |
| --- | ---: | ---: | ---: | ---: |
| Discoverable Skill | 8 | 5 | -3 | 37.50% |
| Registered internal Module | 30 | 8 | -22 | 73.33% |
| Public `SKILL.md` 总行数 | 1,131 | 619 | -512 | 45.27% |
| Registered reference Markdown 文件数 | 180 | 78 | -102 | 56.67% |
| Registered reference Markdown 总行数 | 9,050 | 3,247 | -5,803 | 64.12% |
| 普通任务启动必读文件 | 7 | 1 | -6 | 85.71% |
| 普通 Direct route Module | 6 | 0 | -6 | 100.00% |
| Wizard `SKILL.md` 行数 | 300 | 127 | -173 | 57.67% |

Audit traceability: 78 component-level records (`delete=24`, `merge=27`, `retain=18`, `retain_as_script_only=9`). The audit includes 17 root-level `scripts/*.py` component records individually: 9 are `delete`, 7 are `merge`, 1 is `retain_as_script_only`, and 16 are physically removed. Source mirrors, dedicated self-test runners, fixtures and projection files are not double-counted; the two deleted `scripts/migrations/*.py` components, nested Workflow dispatcher facade and nested legacy Task Context shared-memory helper are separate audit records.

此外，本次合并删除了 9 组重复规则和 3 个退役 public Skill 目录（`wuyong-habit-ultra`、`wuyong-loop-task`、`wuyong-check-version`）；Registry 实际删除 28 个旧名称（3 public + 25 internal）、新增 3 个 consolidated internal owner，净减少 25 项。28 个退役 Registry 组件的 self-test suite、1 个嵌套 dispatcher suite 与 1 个旧 shared-memory helper suite 已删除或迁入保留能力（fixture 不重复计数），dispatcher 源映射改绑 canonical Runtime suites；shared-memory 的 canonical snapshot/resume link 与 manifest/claim/source 行为分别由 Task Context 和 Artifact Provenance 覆盖。当前保留能力范围内共有 205 个 `.py`、`.ps1`、`.sh` 确定性脚本文件，其中 `habit_agent_cleanup_gate.py` 只保留 no-touch CodexMgr 已证明消费的四值状态词表，不恢复 evaluator、CLI、route 或 Skill。

## 普通 Direct Execution

```yaml
startup_required_files: 1
startup_references_loaded: 0
runtime_modules_loaded: 0
runtime_artifacts_created: 0
task_context_loaded: false
workflow_loaded: false
```

唯一启动文件是 `wuyong-task-wizard/SKILL.md`。Scope Lock 和必要 Verification 仍会按写入与验收需要调用确定性实现，但不作为 route Module 加载，也不创建 Managed Runtime 状态。

## Scope 晚授权运行期开销单样本

该 profile 只比较同一 active Session、同一约 1,400 个无关 Dirty Paths 的当前工作树在优化前后
的 late authorization；它不是起始提交 delta，也不是跨平台 SLA。

| Case | 结果 | instrumented `_run_git` | 额外 case probe |
| --- | ---: | ---: | ---: |
| 优化前 clean target | `>120s` timeout | 全仓逐 Dirty Path | 已包含于旧全仓路径 |
| 优化后 clean target | `0.677s` | 2 | 1 次 `git config core.ignorecase` |
| 优化后 dirty target | `1.021s` | 3 | 1 次 `git config core.ignorecase` |

clean target 的改善下界为 `>177.25x`，延迟降低下界为 `>99.44%`。新路径把成本与无关 Dirty
文件数量解耦：clean target 使用固定数量的 exact-path Git probes，dirty target 只额外 fingerprint
该目标。它不宣称 O(1)，也不改变最终安全边界；`final` audit 仍故意执行 full-repository diff、
Dirty Patch、rename、ignored、`no_touch` 与 Acceptance/Changed File 检查。

## 合并的重复规则组

1. Habit profile 与调度方法论。
2. Playdown、Slice 与 Workflow 生命周期控制。
3. CI、Code Review 与 Verification 规则。
4. Operation Guardrails 与 Policy Enforcement。
5. Evidence、Trace、Closeout 与 Knowledge Provenance。
6. Context Budgeting 与 Task Context 加载。
7. Correction Memory 与受治理 Knowledge Proposal。
8. External Reference Intake 与 Business Map 治理。
9. Frontend Source Map 与 Frontend Business Semantics。

## 保留的确定性能力

205 个脚本文件不是 205 个默认加载层。它们覆盖 Scope Lock、Decision/Authorization Gate、Policy、Verification/Test Evidence/Independent Review Provenance、Workflow Persistence/Bounded Recovery、Task Context/CAS/Secure Snapshot、Runtime Foundation、Execution Adapter、Artifact Provenance、Code Map、Business Map、Chrome Adapter、Diagram Renderer/Validator/Patcher、Task Init、Version/Skill Maintenance、Resume Normalization，以及一个不加载的 CodexMgr 状态词表兼容脚本。

这些能力包含真实 Git diff、权限边界、可复算验证、CAS、跨会话状态、平台安全存储、外部系统适配、schema、validator、renderer 或 provenance；模型能够理解其目的，但不能仅靠提示词可靠替代其确定性结果。

独立 Review 由单一 13 类 policy 触发。高风险路径必须经注册的进程内
`HostReviewVerifier` 校验非序列化 host receipt，并把 reviewer/implementer、fresh-minimal
context、Git/task diff、Scope session 与 reviewer-owned evidence 绑定后才可通过。仓库不提供默认
verifier；bundled CLI 没有 Host registry 时保持 `inconclusive`，不得宣称高风险 PASS。普通低风险
未提供 provenance 时为 `not_required`。

## 计数口径

- Before 固定来自任务起始提交 `f20f6a10fc7b482d4b2b6483773b354ce33b6227` 的隔离只读复算：8 个 discoverable Skill、30 个 internal Module、1,131 行 Public Skill Markdown、180 个 Reference Markdown 文件共 9,050 行、Wizard 300 行、普通 `small-task` route 加载 6 个 Module。Git object 枚举使用 NUL-delimited path，中文文件名不会被 `core.quotepath` 转义后漏计。
- `startup_required_files_before=7` 是起始提交 loader 的实际结果：Wizard 入口 1 个文件加 6 个 routed Module；After 只要求 Wizard 入口。
- After 的 Skill 与 Module 数分别来自 `wuyong-skill-versions.md` fenced JSON 和 `wuyong-task-wizard/internal-modules/registry.json`。
- 行数按 UTF-8 `splitlines()` 逻辑行统计。Skill 行数只统计 5 个注册 Skill 根的实际 `SKILL.md`；reference 只统计这些 Skill 和 8 个注册 internal Module 下的实际 `references/**/*.md`。
- 所有路径先去重。`*.py.source`、`*.json.source` 等生成或 SafeNet source sibling 不作为脚本、Skill Markdown 或 reference Markdown 重复计数。
- `deterministic_scripts_preserved=205` 统计保留 Skill、注册 internal Module、`wuyong-task-wizard/internal-runtime` 及 audit 明列的 unregistered compatibility script 下的 `.py/.ps1/.sh`；排除 `__pycache__`。
- 排除历史报告、`docs/project-map/CHANGELOG.md` 历史段、`codexmgr` no-touch tree、兼容卸载名单、ignored cache-only 目录和未注册的仓库级测试/维护脚本。

## Before 隔离复算证据

Baseline 通过 Git object 对起始提交只读取证，未用当前工作树文件替换旧文件。文件枚举使用
`git ls-tree -r -z`，按 NUL 分隔的原始路径选择注册组件的 `references/**/*.md`，再用
`git cat-file --batch` 读取 blob bytes 并以 UTF-8 `splitlines()` 计数；这会保留包括
`wuyong-code-map/references/` 下 12 个中文文件在内的全部路径。起始提交的
`wuyong-task-wizard/scripts/internal_module_loader.py` 对普通 `small-task` route 加载：

```text
wuyong-context-budgeter
wuyong-correction-memory
wuyong-hmex-intake
wuyong-vertical-slice-planner
wuyong-policy-enforcer
wuyong-evidence-guardian
```

因此 `ordinary_direct_route_modules_before=6`，加上 Wizard 入口后 `startup_required_files_before=7`。

## After 精确复算命令

以下命令是本快照实际使用的完整口径。它只枚举注册组件的实际文件；`.source` sibling 不符合目标 suffix 或 glob，因此不会重复计数。

```powershell
@'
import json, re
from pathlib import Path

public = json.loads(re.search(
    r'```json\s*(.*?)\s*```',
    Path('wuyong-skill-versions.md').read_text(encoding='utf-8'),
    re.S,
).group(1))
internal = json.loads(Path(
    'wuyong-task-wizard/internal-modules/registry.json'
).read_text(encoding='utf-8'))
audit = json.loads(Path(
    'reports/gpt-5.6-skill-consolidation/component-audit.json'
).read_text(encoding='utf-8'))
skill_roots = [Path(item['path']) for item in public['skills']]
module_roots = [Path(item['path']) for item in internal['modules']]
line_count = lambda path: len(path.read_text(encoding='utf-8').splitlines())
references = {
    path.resolve()
    for root in skill_roots + module_roots
    for path in (root / 'references').rglob('*.md')
    if path.is_file()
}
scripts = {
    path.resolve()
    for root in skill_roots + module_roots + [Path('wuyong-task-wizard/internal-runtime')]
    for path in root.rglob('*')
    if path.is_file()
    and path.suffix.lower() in {'.py', '.ps1', '.sh'}
    and '__pycache__' not in path.parts
}
scripts.update(
    Path(path).resolve()
    for path in audit['proposed_target']['unregistered_compatibility_scripts']
    if Path(path).is_file()
)
print(json.dumps({
    'discoverable_skill_count_after': len(public['skills']),
    'internal_module_count_after': len(internal['modules']),
    'skill_markdown_total_lines_after': sum(line_count(root / 'SKILL.md') for root in skill_roots),
    'reference_markdown_file_count_after': len(references),
    'reference_markdown_total_lines_after': sum(line_count(path) for path in references),
    'wizard_line_count_after': line_count(Path('wuyong-task-wizard/SKILL.md')),
    'deterministic_scripts_preserved': len(scripts),
}, indent=2))
'@ | py -3 -
```

JSON 语法验证命令：

```powershell
py -3 -m json.tool reports/gpt-5.6-skill-consolidation/before-after-metrics.json
```

## 测量说明

After 数值是 `2026-08-07T00:45:57Z` 的当前共享工作树精确测量：5/8 个注册组件，619 行 Public `SKILL.md`，78 个注册 reference Markdown 文件共 3,247 行，Wizard 127 行，保留确定性脚本 205 个。审计覆盖 78 个组件级决策，并逐项列出 17 个根级 `scripts/*.py` 组件记录（9 `delete`、7 `merge`、1 `retain_as_script_only`；物理移除 16 个）；另有两个 `scripts/migrations/*.py` 删除组件、一个嵌套 Workflow dispatcher facade 和一个嵌套 legacy Task Context shared-memory helper。JSON 与本页使用相同数字、delta 和百分比。

这些计数不宣称全仓零 Habit 残留：明确 `no_touch` 的 `codexmgr/` 仍保留完整 Habit 命名的 UI、API 与数据库表面，并被排除在 active Skill/Module 加载指标之外。Policy 的 host-only `AuthorizationContext` 也仍以可信宿主注入为信任边界；仓库没有把它夸称为对宿主或用户意图的外部密码学 attestation。Workflow 的 `runtime_agent_id|spawn_call_id` 也仅是 caller-provided identity reference：Runtime 校验结构、不可变性和结果绑定，但不认证 caller provenance，也不把它们视为 Host attestation。
