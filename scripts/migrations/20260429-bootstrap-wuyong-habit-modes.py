#!/usr/bin/env python3
'''Bootstrap wuyong-habit-lite and wuyong-habit-full in example-org/aiskill.

Run from the root of the aiskill repository:

    python3 bootstrap_wuyong_habit_modes.py

This script is idempotent: it creates/updates the two new skill folders,
updates the version index, and makes the root install scripts install all
repo-managed wuyong-* skills.
'''
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from textwrap import dedent

ROOT = Path.cwd()


def require_repo_root() -> None:
    required = [
        ROOT / "README.md",
        ROOT / "CUSTOM_SKILL_SPEC.md",
        ROOT / "wuyong-habit" / "SKILL.md",
        ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-playdown" / "MODULE.md",
        ROOT / "wuyong-skill-versions.md",
    ]
    missing = [str(p.relative_to(ROOT)) for p in required if not p.exists()]
    if missing:
        raise SystemExit(
            "This script must be run from the aiskill repository root. Missing: "
            + ", ".join(missing)
        )


def write_file(path: Path, content: str, executable: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(content).lstrip(), encoding="utf-8")
    if executable:
        path.chmod(path.stat().st_mode | 0o111)


def create_common_install_scripts(base: Path) -> None:
    write_file(
        base / "scripts" / "install.sh",
        r'''
        #!/usr/bin/env bash
        set -euo pipefail

        script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
        skill_dir="$(cd "$script_dir/.." && pwd)"
        skill_name="$(basename "$skill_dir")"
        codex_home="${CODEX_HOME:-$HOME/.codex}"
        dest_root="$codex_home/skills"
        dest_dir="$dest_root/$skill_name"

        mkdir -p "$dest_root"

        if [[ -e "$dest_dir" ]]; then
          existing="$(cd "$dest_dir" && pwd)"
          source="$(cd "$skill_dir" && pwd)"
          if [[ "$existing" == "$source" ]]; then
            echo "$skill_name is already installed at: $dest_dir"
            exit 0
          fi

          rm -rf "$dest_dir"
          echo "Uninstalled previous $skill_name install at: $dest_dir"
        fi

        cp -R "$skill_dir" "$dest_dir"
        find "$dest_dir" \( -name __pycache__ -o -name .pytest_cache -o -name _artifacts \) -type d -prune -exec rm -rf {} +
        find "$dest_dir" -name .DS_Store -type f -exec rm -f {} +
        chmod +x "$dest_dir"/scripts/*.sh "$dest_dir"/scripts/*.py 2>/dev/null || true
        echo "Installed $skill_name to: $dest_dir"
        echo "Restart or re-run Codex to pick up the new skill."
        ''',
        executable=True,
    )
    write_file(
        base / "scripts" / "install.ps1",
        r'''
        $ErrorActionPreference = "Stop"

        $scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
        $skillDir = Split-Path -Parent $scriptDir
        $skillName = Split-Path -Leaf $skillDir
        $codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $env:USERPROFILE ".codex" }
        $destRoot = Join-Path $codexHome "skills"
        $destDir = Join-Path $destRoot $skillName

        New-Item -ItemType Directory -Force -Path $destRoot | Out-Null

        if (Test-Path $destDir) {
            try {
                $existing = (Resolve-Path $destDir).Path
                $source = (Resolve-Path $skillDir).Path
                if ($existing -eq $source) {
                    Write-Host "$skillName is already installed at: $destDir"
                    exit 0
                }
            } catch {
            }

            Remove-Item -LiteralPath $destDir -Recurse -Force
            Write-Host "Uninstalled previous $skillName install at: $destDir"
        }

        Copy-Item -Path $skillDir -Destination $destDir -Recurse
        Get-ChildItem -LiteralPath $destDir -Recurse -Force -Directory | Where-Object { $_.Name -in @("__pycache__", ".pytest_cache", "_artifacts") } | Remove-Item -Recurse -Force
        Get-ChildItem -LiteralPath $destDir -Recurse -Force -File -Filter ".DS_Store" | Remove-Item -Force
        Write-Host "Installed $skillName to: $destDir"
        Write-Host "Restart or re-run Codex to pick up the new skill."
        ''',
    )


def create_common_selftests(base: Path, skill_name: str) -> None:
    write_file(
        base / "scripts" / "self-test.sh",
        f'''
        #!/usr/bin/env bash
        set -euo pipefail
        skill_dir="$(cd "$(dirname "${{BASH_SOURCE[0]}}")/.." && pwd)"
        test -f "$skill_dir/SKILL.md"
        test -f "$skill_dir/VERSION"
        test -f "$skill_dir/README.md"
        test -f "$skill_dir/config.yaml"
        grep -q "name: {skill_name}" "$skill_dir/SKILL.md"
        grep -q "description:" "$skill_dir/SKILL.md"
        grep -q "核心约束" "$skill_dir/SKILL.md"
        echo "{skill_name} self-test passed."
        ''',
        executable=True,
    )
    write_file(
        base / "scripts" / "self-test.ps1",
        f'''
        $ErrorActionPreference = "Stop"
        $scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
        $skillDir = Split-Path -Parent $scriptDir
        foreach ($file in @("SKILL.md", "VERSION", "README.md", "config.yaml")) {{
            if (-not (Test-Path (Join-Path $skillDir $file))) {{ throw "Missing $file" }}
        }}
        $skill = Get-Content (Join-Path $skillDir "SKILL.md") -Raw
        if (-not $skill.Contains("name: {skill_name}")) {{ throw "Missing skill name" }}
        if (-not $skill.Contains("description:")) {{ throw "Missing description" }}
        if (-not $skill.Contains("核心约束")) {{ throw "Missing 核心约束" }}
        Write-Host "{skill_name} self-test passed."
        ''',
    )


def create_lite_skill() -> None:
    base = ROOT / "wuyong-habit-lite"
    write_file(
        base / "SKILL.md",
        r'''
        ---
        name: wuyong-habit-lite
        description: 当用户需要使用吴勇默认执行习惯的轻量模式，只保留进度汇报、总耗时、北京时间、路径边界、Markdown 上下文摘要、证据索引和可验证收口，但不默认安装 CLI-Anything、不强制不少于 5 个 agents、不自动写知识库、不自动 commit 或 push 时使用。
        ---

        # wuyong-habit-lite

        `wuyong-habit-lite` 是吴勇默认执行习惯的轻量模式。它适合需求澄清、方案设计、仓库扫描、skill 编写、上下文整理、短中型工程任务，以及任何需要纪律但不希望自动安装工具、自动写库或自动发布的任务。

        ## 优先入口

        - 配置口径：`config.yaml`
        - 模式契约：`references/mode-contract.md`
        - 安装：`scripts/install.sh` / `scripts/install.ps1`
        - 自检：`scripts/self-test.sh` / `scripts/self-test.ps1`

        ## 核心约束

        - 当前 turn 被显式点名 `$wuyong-habit-lite` 后生效。
        - 对预计超过 10 秒的任务，先输出一条简短进度行。
        - 对预计超过 30 秒的任务，每约 30 秒输出一次可解释进度。
        - 进度百分比只能是阶段性估算，未完成前不得输出 `100%`。
        - 结束时输出总耗时和北京时间，格式为 `YYYY-MM-DD HH:mm:ss CST`。
        - 默认不自动安装 CLI-Anything；只有用户显式要求或任务明确依赖时才检查或安装。
        - 默认不强制不少于 5 个并行 agents；可以按任务需要做角色化思考，但不要为了形式虚构 agent。
        - 默认不自动写入 `KNOWLEDGE_ROOT`；长期知识只生成 `knowledge-update-proposal.md`。
        - 默认不自动 commit，不自动 push。
        - 默认只把任务过程写成 Markdown 摘要、handoff、decision 或 evidence manifest。
        - 原始日志、截图、trace、JSON、二进制证据必须写入 `ARTIFACT_ROOT` 或用户指定的证据目录，不写入 Markdown-only 的 `codex_context`。
        - 必须尊重 `no-commit`、`no-push`、`dry-run`、`local-only`。
        - 不得把 partial、blocked、unverified 伪装成 pass。

        ## 必填输入

        轻量任务至少需要明确：

        - 任务目标
        - 允许读取和修改的范围
        - 输出位置，或明确说明只在最终回答中输出

        如果涉及工程任务，优先要求或解析：

        - `IMPLEMENTATION_ROOT`：允许修改的代码或工程目录
        - `CONTEXT_ROOT`：Markdown 上下文目录，例如 `codex_context`
        - `ARTIFACT_ROOT`：原始证据目录
        - `KNOWLEDGE_ROOT`：长期知识库目录，默认只读

        ## 标准流程

        1. 识别任务类型和是否需要升级到 `$wuyong-habit-full` 或 `wizard ???? `wuyong-task-playdown``。
        2. 明确路径边界和数据分类。
        3. 如需写入 `CONTEXT_ROOT`，先读取根 README / AGENTS / SPEC 等治理文件。
        4. 执行任务时保留关键命令、判断、证据索引和风险。
        5. 收口时区分：已完成、部分完成、阻塞、未验证。
        6. 如产生稳定知识，只生成 `knowledge-update-proposal.md`，不默认直接写入知识库。

        ## 什么时候升级到 full

        遇到以下情况，建议切换或叠加 `$wuyong-habit-full`：

        - 用户明确要求完整吴勇习惯。
        - 任务需要自动续跑、自动恢复、持续监督或自动发布记录。
        - 任务已经进入 `wizard ???? `wuyong-task-playdown`` 的正式执行阶段。
        - 用户明确要求 CLI-Anything 自动检查、安装和验证。
        - 用户明确要求 knowledge/context sink 和 auto git publish。

        ## 交付与验证

        最终输出必须包含：

        - 本轮做了什么
        - 修改了什么，或确认没有修改
        - 验证了什么
        - 证据在哪里
        - 哪些内容未验证
        - 下一步最小动作

        最低自检：

        ```bash
        bash wuyong-habit-lite/scripts/self-test.sh
        ```
        ''',
    )
    write_file(base / "VERSION", "1.0\n")
    write_file(
        base / "README.md",
        r'''
        # wuyong-habit-lite

        `wuyong-habit-lite` 是 `wuyong-habit` 的轻量入口。

        它保留吴勇执行习惯里最关键的纪律：进度、耗时、北京时间、路径边界、Markdown 上下文摘要、证据索引和可验证收口；同时关闭默认自动安装、默认多 agents、默认写知识库、默认 commit/push。

        ## 适用场景

        - 需求澄清
        - 方案设计
        - 只读扫描
        - skill 编写和审计
        - 上下文整理
        - 短中型工程任务
        - 还没有进入 playdown 正式执行的任务

        ## 不适用场景

        - 需要持续执行和自动恢复的长任务
        - 需要自动安装 CLI-Anything 的 GUI/CLI harness 任务
        - 需要 knowledge/context sink 和 auto git publish 的任务
        - 已经进入 `wizard ???? `wuyong-task-playdown`` 的正式 Worker 执行阶段

        这些场景请使用 `$wuyong-habit-full` 或直接叠加 `wizard ???? `wuyong-task-playdown``。

        ## 安装

        ```bash
        bash wuyong-habit-lite/scripts/install.sh
        ```

        PowerShell：

        ```powershell
        .\wuyong-habit-lite\scripts\install.ps1
        ```

        ## 自检

        ```bash
        bash wuyong-habit-lite/scripts/self-test.sh
        ```
        ''',
    )
    write_file(
        base / "config.yaml",
        r'''
        mode: lite

        progress:
          enabled: true
          initial_update: true
          interval_seconds: 30
          complete_requires_final_summary: true

        cli_anything:
          default_enabled: false
          auto_install: false
          check_only_when_explicit: true

        agents:
          require_parallel_agents: false
          minimum_agents: 0
          use_role_separation_when_helpful: true

        knowledge:
          enabled: false
          auto_write: false
          default_read_only: true
          proposal_file: knowledge-update-proposal.md

        context:
          enabled: true
          markdown_only: true
          auto_write: false
          require_readme_governance: true

        artifacts:
          require_artifact_root_for_raw_evidence: true
          never_write_raw_artifacts_to_markdown_context: true

        git_publish:
          enabled: false
          auto_commit: false
          auto_push: false
          allow_force_push: false

        runtime:
          respect_no_commit: true
          respect_no_push: true
          respect_local_only: true
          respect_dry_run: true
        ''',
    )
    write_file(
        base / "references" / "mode-contract.md",
        r'''
        # wuyong-habit-lite 模式契约

        ## 保留能力

        - 进度汇报
        - 总耗时
        - 北京时间
        - 路径边界
        - README governance
        - Markdown 上下文摘要
        - evidence manifest
        - partial / blocked / unverified 明确区分

        ## 默认关闭能力

        - CLI-Anything 自动安装
        - 强制不少于 5 个 agents
        - 自动写长期知识库
        - 自动 commit
        - 自动 push
        - 把原始证据写进 `codex_context`

        ## 与 full 的边界

        lite 是“安全轻量纪律”。full 是“完整持续执行系统”。

        只要任务进入长时间执行、自动恢复、playdown Worker、自动发布或 GUI harness 建设，应该升级到 full。
        ''',
    )
    create_common_install_scripts(base)
    create_common_selftests(base, "wuyong-habit-lite")


def create_full_skill() -> None:
    base = ROOT / "wuyong-habit-full"
    write_file(
        base / "SKILL.md",
        r'''
        ---
        name: wuyong-habit-full
        description: 当用户需要完整启用吴勇默认执行习惯，包括每 30 秒进度、总耗时、北京时间、CLI-Anything 检查或安装、不少于 5 个职责互补 agents、持续执行、同模型容量不足重试、Apps/Connectors 韧性、knowledge/context sink、README governance gate、auto git publish 和 playdown 联动进度时使用；只应在用户明确要求 full、长任务、正式执行或 playdown 阶段使用。
        ---

        # wuyong-habit-full

        `wuyong-habit-full` 是吴勇执行习惯的完整模式。它显式承载原 `wuyong-habit 4.2` 的完整能力，用于长任务、正式工程执行、playdown Worker、自动恢复、自动记录和自动发布。

        ## 优先入口

        - 兼容源：`../wuyong-habit/SKILL.md` 或已安装的 `$CODEX_HOME/skills/wuyong-habit/SKILL.md`
        - 配置口径：`config.yaml`
        - 模式契约：`references/mode-contract.md`
        - 安装：`scripts/install.sh` / `scripts/install.ps1`
        - 自检：`scripts/self-test.sh` / `scripts/self-test.ps1`

        ## 核心约束

        - 当前 turn 被显式点名 `$wuyong-habit-full` 后生效。
        - 必须立刻输出首条进度行。
        - 正式模式下每 30 秒输出一次可解释进度百分比。
        - 任务完成前最高只能输出 `99%`，不得提前输出 `100%`。
        - 结束时必须输出总耗时和北京时间，格式为 `YYYY-MM-DD HH:mm:ss CST`。
        - 默认启用 CLI-Anything 检查；缺失时可按原 `wuyong-habit` 规则自动安装和验证。
        - 默认启用不少于 5 个职责互补的并行 agents。
        - 默认启用 best-effort persistent execution、auto-retry、checkpoint resume。
        - 默认启用 Apps/Connectors 启动韧性。
        - 默认启用 knowledge sink、context sink、auto git publish。
        - 对 knowledge/context 路径写入、提交或推送前，必须先读取根 README 和目标子目录最近 README / SPEC / 规范文件。
        - 默认只允许提交和推送知识库与上下文仓库，不得提交业务代码仓库，除非用户明确授权。
        - 不允许 `git push --force`。
        - 必须尊重 `no-commit`、`no-push`、`dry-run`、`local-only`。
        - 敏感资料、secret 或未经授权的项目材料不得写入未授权 GitHub、未授权 `codex_context` 或未授权知识库。

        ## 与 wuyong-habit 的关系

        `wuyong-habit-full` 是显式 full 入口，不取代 `wuyong-habit`。

        - `wuyong-habit`：历史兼容入口。
        - `wuyong-habit-lite`：轻量安全入口。
        - `wuyong-habit-full`：完整执行入口。

        如果本地同时安装了 `wuyong-habit`，执行 full 时应优先遵守 `wuyong-habit/SKILL.md` 中的详细规则；本 skill 负责把“完整模式”的触发边界和安全边界说清楚。

        ## 标准流程

        1. 读取任务目标、路径和数据分类。
        2. 立刻输出首条进度。
        3. 解析并固定 `IMPLEMENTATION_ROOT`、`CONTEXT_ROOT`、`ARTIFACT_ROOT`、`KNOWLEDGE_ROOT`。
        4. 读取 context/knowledge 根 README 和目标子目录规范。
        5. 检查 CLI-Anything、运行环境、连接器依赖和可恢复策略。
        6. 建立不少于 5 个职责互补 agents 的协作模型。
        7. 执行任务，持续记录 progress、commands、evidence、blockers、handoff。
        8. 结束前写入 context / knowledge，并按规则 auto commit / push。
        9. 输出最终状态、总耗时、北京时间、证据、风险和下一步。

        ## 什么时候不要用 full

        - 简单问答。
        - 只要轻量方案或只读分析。
        - 用户明确 `local-only`、`no-push`、`no-commit`，且没有要求持续执行。
        - 公司任务但没有公司 `CONTEXT_ROOT` / `KNOWLEDGE_ROOT` / `ARTIFACT_ROOT`。

        这些情况优先用 `$wuyong-habit-lite`。

        ## 交付与验证

        最低自检：

        ```bash
        bash wuyong-habit-full/scripts/self-test.sh
        ```

        如果本地存在原 `wuyong-habit`，完整验证还应运行：

        ```bash
        bash wuyong-habit/scripts/self-test.sh
        ```
        ''',
    )
    write_file(base / "VERSION", "1.0\n")
    write_file(
        base / "README.md",
        r'''
        # wuyong-habit-full

        `wuyong-habit-full` 是 `wuyong-habit` 的完整模式入口。

        它用于长任务、正式工程执行、`wuyong-task-playdown` Worker、自动恢复、自动记录、knowledge/context sink 和 auto git publish。

        ## 适用场景

        - 用户明确要求完整吴勇执行习惯
        - 长任务
        - 正式 playdown 执行
        - 需要 CLI-Anything 自动检查或安装
        - 需要不少于 5 个职责互补 agents
        - 需要自动恢复和 checkpoint 续跑
        - 需要 knowledge/context sink
        - 需要 auto git publish

        ## 与 lite 的区别

        | 能力 | lite | full |
        | --- | --- | --- |
        | 进度 / 耗时 / 北京时间 | 开启 | 开启 |
        | CLI-Anything 自动安装 | 关闭 | 开启 |
        | 不少于 5 agents | 不强制 | 强制 |
        | knowledge sink | 默认只 proposal | 开启 |
        | context sink | Markdown 摘要 | 完整记录 |
        | auto commit / push | 关闭 | 开启，但受 README 和 no-push 约束 |
        | playdown 联动 | 可辅助 | 正式执行推荐 |

        ## 安装

        ```bash
        bash wuyong-habit-full/scripts/install.sh
        ```

        PowerShell：

        ```powershell
        .\wuyong-habit-full\scripts\install.ps1
        ```

        ## 自检

        ```bash
        bash wuyong-habit-full/scripts/self-test.sh
        ```
        ''',
    )
    write_file(
        base / "config.yaml",
        r'''
        mode: full

        progress:
          enabled: true
          initial_update: true
          interval_seconds: 30
          complete_requires_final_summary: true

        cli_anything:
          default_enabled: true
          auto_install: true
          verify_after_install: true

        agents:
          require_parallel_agents: true
          minimum_agents: 5
          require_complementary_roles: true

        knowledge:
          enabled: true
          auto_write: true
          default_read_only: false
          require_readme_governance: true

        context:
          enabled: true
          markdown_only_if_context_repo_requires: true
          auto_write: true
          require_readme_governance: true

        artifacts:
          require_artifact_root_for_raw_evidence: true
          allow_raw_artifacts_only_in_artifact_root: true

        git_publish:
          enabled: true
          auto_commit: true
          auto_push: true
          allow_force_push: false

        runtime:
          persistent_execution: true
          checkpoint_resume: true
          same_model_capacity_retry: true
          connectors_resilience: true
          respect_no_commit: true
          respect_no_push: true
          respect_local_only: true
          respect_dry_run: true
        ''',
    )
    write_file(
        base / "references" / "mode-contract.md",
        r'''
        # wuyong-habit-full 模式契约

        full 是完整执行模式，用于正式工程推进。

        ## 开启能力

        - 进度汇报
        - 总耗时和北京时间
        - CLI-Anything 检查、安装和验证
        - 不少于 5 个职责互补 agents
        - best-effort persistent execution
        - checkpoint resume
        - 同模型容量不足重试
        - Apps/Connectors 韧性
        - knowledge sink
        - context sink
        - auto git publish
        - README governance gate
        - playdown 串行任务链进度联动

        ## 安全边界

        - 不允许 force push。
        - 不默认提交业务代码仓库。
        - 尊重 no-commit / no-push / dry-run / local-only。
        - 公司机密不得写入个人 GitHub、个人 codex_context 或个人知识库。
        - 如果 CONTEXT_ROOT 是 Markdown-only 仓库，原始证据必须写入 ARTIFACT_ROOT，只在 context 中写 manifest。

        ## 与 wuyong-habit 4.2 的关系

        full 入口承接 `wuyong-habit 4.2` 的完整能力。它的存在是为了让用户能明确选择 lite 或 full，而不是让 `wuyong-habit` 一个入口承担所有场景。
        ''',
    )
    create_common_install_scripts(base)
    create_common_selftests(base, "wuyong-habit-full")


def default_registry_data() -> dict:
    return {
        "updated_at": date.today().isoformat(),
        "skills": [
            {
                "name": "wuyong-habit",
                "version": (ROOT / "wuyong-habit" / "VERSION").read_text(encoding="utf-8").strip(),
                "path": "wuyong-habit",
                "description": "吴勇默认执行习惯：进度、耗时、北京时间、CLI-Anything、多 agents、持续执行、knowledge/context sink 和 auto git publish。",
            },
            {
                "name": "wuyong-task-playdown",
                "version": (ROOT / "wuyong-task-wizard" / "internal-modules" / "wuyong-task-playdown" / "VERSION").read_text(encoding="utf-8").strip(),
                "path": "wuyong-task-wizard/internal-modules/wuyong-task-playdown",
                "description": "Recovery-Aware Serial Task Orchestrator：把大型工程、迁移、验证或长期推进任务拆成可审计、可恢复、可收口的串行任务链。",
            },
        ],
    }


def load_versions_data(path: Path) -> dict:
    try:
        data = json.loads(extract_json_document(path.read_text(encoding="utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return default_registry_data()

    if not isinstance(data, dict) or not isinstance(data.get("skills"), list):
        return default_registry_data()
    return data


def extract_json_document(text: str) -> str:
    if text.lstrip().startswith("{"):
        return text
    fence = "```json"
    start = text.find(fence)
    if start == -1:
        raise json.JSONDecodeError("missing ```json fenced block", text, 0)
    json_start = text.find("\n", start)
    end = text.find("```", json_start + 1)
    if json_start == -1 or end == -1:
        raise json.JSONDecodeError("unterminated ```json fenced block", text, start)
    return text[json_start + 1 : end].strip()


def format_registry_markdown(data: dict) -> str:
    rendered = json.dumps(data, ensure_ascii=False, indent=2)
    return (
        "# Wuyong Skill Versions\n\n"
        "Machine-readable registry for repo-managed `wuyong-*` skills.\n\n"
        "```json\n"
        f"{rendered}\n"
        "```\n"
    )


def update_versions() -> None:
    path = ROOT / "wuyong-skill-versions.md"
    data = load_versions_data(path)
    data["updated_at"] = date.today().isoformat()
    skills = {item["name"]: item for item in data.get("skills", [])}
    skills["wuyong-habit-lite"] = {
        "name": "wuyong-habit-lite",
        "version": "1.0",
        "path": "wuyong-habit-lite",
        "description": "吴勇默认执行习惯轻量模式：进度、耗时、北京时间、路径边界、Markdown 上下文摘要和证据索引；默认不安装、不写库、不提交、不推送。",
    }
    skills["wuyong-habit-full"] = {
        "name": "wuyong-habit-full",
        "version": "1.0",
        "path": "wuyong-habit-full",
        "description": "吴勇默认执行习惯完整模式：承接 wuyong-habit 4.2 的 CLI-Anything、多 agents、持续执行、自动恢复、knowledge/context sink 和 auto git publish。",
    }
    order = [
        "wuyong-habit-lite",
        "wuyong-habit-full",
        "wuyong-habit",
        "wuyong-task-playdown",
    ]
    remaining = [name for name in sorted(skills) if name not in order]
    data["skills"] = [skills[name] for name in order + remaining if name in skills]
    path.write_text(format_registry_markdown(data), encoding="utf-8")


def update_root_installers() -> None:
    write_file(
        ROOT / "install.sh",
        r'''
        #!/usr/bin/env bash
        set -euo pipefail

        SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

        mapfile -t skill_dirs < <(find "$SCRIPT_DIR" -maxdepth 1 -type d -name 'wuyong-*' | sort)

        for skill_dir in "${skill_dirs[@]}"; do
          if [[ -f "$skill_dir/SKILL.md" && -x "$skill_dir/scripts/install.sh" ]]; then
            bash "$skill_dir/scripts/install.sh" "$@"
          fi
        done

        echo "Installed repo-managed wuyong skills."
        ''',
        executable=True,
    )
    write_file(
        ROOT / "install.ps1",
        r'''
        $ErrorActionPreference = "Stop"

        $scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

        Get-ChildItem -Path $scriptDir -Directory -Filter "wuyong-*" |
          Sort-Object Name |
          ForEach-Object {
            $install = Join-Path $_.FullName "scripts/install.ps1"
            $skill = Join-Path $_.FullName "SKILL.md"
            if ((Test-Path $install) -and (Test-Path $skill)) {
              & $install @args
            }
          }

        Write-Host "Installed repo-managed wuyong skills."
        ''',
    )


def update_readme() -> None:
    path = ROOT / "README.md"
    text = path.read_text(encoding="utf-8")
    text = text.replace("当前仓库只保留吴勇自维护的两个 `wuyong-*` skill 源码", "当前仓库保留吴勇自维护的 `wuyong-*` skill 源码")
    text = text.replace(
        "本仓库的本地源码范围只有两个目录：\n   - `wuyong-habit/`\n   - `wuyong-task-wizard/internal-modules/wuyong-task-playdown/`",
        "本仓库的本地源码范围是根目录下登记在 `wuyong-skill-versions.md` 的 `wuyong-*` skill 目录，当前至少包括：\n   - `wuyong-habit-lite/`\n   - `wuyong-habit-full/`\n   - `wuyong-habit/`\n   - `wuyong-task-wizard/internal-modules/wuyong-task-playdown/`",
    )
    if "### `wuyong-habit-lite`" not in text:
        insert = dedent(r'''
        ### `wuyong-habit-lite`

        定位：吴勇默认执行习惯的轻量模式。

        主要能力：

        - 进度、总耗时和北京时间
        - 路径边界与 README governance
        - Markdown 上下文摘要和证据索引
        - 默认不自动安装 CLI-Anything
        - 默认不强制不少于 5 个 agents
        - 默认不自动写知识库、不自动 commit、不自动 push

        安装：

        ```bash
        bash wuyong-habit-lite/scripts/install.sh
        ```

        自检：

        ```bash
        bash wuyong-habit-lite/scripts/self-test.sh
        ```

        ### `wuyong-habit-full`

        定位：吴勇默认执行习惯的完整模式，承接 `wuyong-habit 4.2` 的完整能力。

        主要能力：

        - `wuyong-habit-lite` 的全部纪律
        - CLI-Anything 自动检查、安装和验证
        - 不少于 5 个职责互补 agents
        - best-effort 持续执行、自动重试、checkpoint 续跑
        - Apps/Connectors 启动韧性
        - knowledge/context sink
        - auto git publish
        - 与 `wuyong-task-playdown` 联动的串行进度

        安装：

        ```bash
        bash wuyong-habit-full/scripts/install.sh
        ```

        自检：

        ```bash
        bash wuyong-habit-full/scripts/self-test.sh
        ```
        ''')
        marker = "### `wuyong-habit`"
        text = text.replace(marker, insert + "\n\n" + marker)
    text = text.replace("安装两个 `wuyong-*` skill：", "安装所有仓库登记的 `wuyong-*` skill：")
    text = text.replace(
        "安装脚本会分别调用：\n\n```text\nwuyong-habit/scripts/install.*\nwuyong-task-playdown/scripts/install.*\n```",
        "安装脚本会扫描根目录下带 `SKILL.md` 且有 `scripts/install.*` 的 `wuyong-*` skill 并逐个安装。",
    )
    path.write_text(text, encoding="utf-8")


def update_custom_spec() -> None:
    path = ROOT / "CUSTOM_SKILL_SPEC.md"
    text = path.read_text(encoding="utf-8")
    text = text.replace(
        "当前保留的本地 skill 是 `wuyong-habit` 和 `wuyong-task-playdown`。",
        "当前保留的本地 skill 以 `wuyong-skill-versions.md` 为准，当前至少包括 `wuyong-habit-lite`、`wuyong-habit-full`、`wuyong-habit` 和 `wuyong-task-playdown`。",
    )
    path.write_text(text, encoding="utf-8")


def main() -> None:
    require_repo_root()
    create_lite_skill()
    create_full_skill()
    update_versions()
    update_root_installers()
    update_readme()
    update_custom_spec()
    print("Created/updated wuyong-habit-lite and wuyong-habit-full.")
    print("Next validation commands:")
    print("  python3 scripts/wuyong_skill_versions.py verify")
    print("  bash wuyong-habit-lite/scripts/self-test.sh")
    print("  bash wuyong-habit-full/scripts/self-test.sh")
    print("  bash wuyong-habit/scripts/self-test.sh")
    print("  bash wuyong-task-playdown/scripts/self-test.sh")


if __name__ == "__main__":
    main()
