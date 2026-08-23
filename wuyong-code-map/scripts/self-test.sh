#!/usr/bin/env bash
set -u

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
skill_dir="$(cd "$script_dir/.." && pwd)"
repo_dir="$(cd "$skill_dir/.." && pwd)"
failures=()
old_stage="source"
old_stage="${old_stage}-map"
old_skill="wuyong-${old_stage}"

fail() {
  failures+=("$1")
}

require_file() {
  local relative="$1"
  if [[ ! -f "$skill_dir/$relative" ]]; then
    fail "missing file: $relative"
  fi
}

require_dir() {
  local relative="$1"
  if [[ ! -d "$skill_dir/$relative" ]]; then
    fail "missing directory: $relative"
  fi
}

require_file "SKILL.md"
require_file "VERSION"
require_file "README.md"
require_file "skill.capability.json"
require_file "scripts/code_map.py"
require_file "scripts/frontend_source_map_validate.py"
require_file "scripts/frontend_source_map_selftest.py"
require_file "templates/frontend-source-map.schema.json"
require_file "scripts/project_scan_plan.py"
require_file "scripts/project_scan_result.py"
require_file "scripts/extract_structure.py"
require_file "scripts/diff_node_candidates.py"
require_file "scripts/static_graph_builder.py"
require_file "scripts/graph_review.py"
require_file "scripts/code_map_update.py"
require_file "scripts/code_map_freshness_gate.py"
require_file "scripts/diff_overlay.py"
require_file "scripts/export_explorer_data.py"
require_file "scripts/export_dashboard_html.py"
require_file "scripts/guided_tour.py"
require_file "scripts/build_share_pack.py"
require_file "scripts/foundation.py"
require_file "scripts/unified_graph_adapter.py"
require_file "scripts/python_ast_graph_extractor.py"
require_file "scripts/unified_graph_selftest.py"
require_file "scripts/external_graph_provider_intake.py"
require_file "scripts/external_graph_provider_intake_selftest.py"
require_dir "references"
require_dir "templates"
require_dir "selftests"

if [[ ! -f "$repo_dir/scripts/run_code_map_selftest.py" ]]; then
  fail "missing file: scripts/run_code_map_selftest.py"
fi
if [[ ! -f "$repo_dir/scripts/run_code_map_project_scan_plan_selftest.py" ]]; then
  fail "missing file: scripts/run_code_map_project_scan_plan_selftest.py"
fi
if [[ ! -f "$repo_dir/scripts/run_code_map_project_scan_result_selftest.py" ]]; then
  fail "missing file: scripts/run_code_map_project_scan_result_selftest.py"
fi
if [[ ! -f "$repo_dir/scripts/run_code_map_static_graph_builder_selftest.py" ]]; then
  fail "missing file: scripts/run_code_map_static_graph_builder_selftest.py"
fi
if [[ ! -f "$repo_dir/scripts/run_code_map_review_update_diff_selftest.py" ]]; then
  fail "missing file: scripts/run_code_map_review_update_diff_selftest.py"
fi
if [[ ! -f "$repo_dir/scripts/run_code_map_full_flow_selftest.py" ]]; then
  fail "missing file: scripts/run_code_map_full_flow_selftest.py"
fi

for relative in \
  "references/代码地图总体架构.md" \
  "references/图谱模型.md" \
  "references/扫描阶段.md" \
  "references/置信度与证据规则.md" \
  "references/代码评审集成.md" \
  "references/业务行为映射.md" \
  "references/架构评审规则.md" \
  "references/项目画像.md" \
  "references/从源码地图迁移到代码地图.md" \
  "references/项目代码地图实例协议.md" \
  "references/外部图谱工具no-vendor摄取.md" \
  "references/静态探索导出与分享包.md" \
  "references/有界查询与上下文切片.md"; do
  require_file "$relative"
done

for relative in \
  "templates/代码地图配置模板.yaml" \
  "templates/项目画像模板.yaml" \
  "templates/节点模型示例.json" \
  "templates/边模型示例.json" \
  "templates/影响查询报告模板.md" \
  "templates/业务行为地图模板.md" \
  "templates/架构评审模板.md" \
  "templates/代码评审地图查询模板.md" \
  "templates/项目代码地图授权模板.yaml" \
  "templates/.code-mapignore模板" \
  "templates/只读扫描计划模板.md" \
  "templates/diff节点候选映射模板.md" \
  "templates/no-vendor摄取模板.md" \
  "templates/explorer数据导出模板.json" \
  "templates/dashboard静态导出模板.md" \
  "templates/guided-tour模板.md" \
  "templates/share-pack清单模板.md" \
  "templates/share-pack.gitignore模板" \
  "templates/external-graph-provider-intake.schema.json"; do
  require_file "$relative"
done

python_cmd=""
if command -v python3 >/dev/null 2>&1; then
  python_cmd="$(command -v python3)"
elif command -v python >/dev/null 2>&1; then
  python_cmd="$(command -v python)"
elif [[ -x /ucrt64/bin/python3.exe ]]; then
  python_cmd="/ucrt64/bin/python3.exe"
fi

if [[ -n "$python_cmd" ]]; then
  "$python_cmd" "$skill_dir/scripts/code_map.py" validate \
    --input "$skill_dir/selftests/合成代码地图示例.json" \
    --format json >/dev/null || fail "code_map.py validate failed"
  "$python_cmd" "$repo_dir/scripts/run_code_map_selftest.py" >/dev/null || fail "scripts/run_code_map_selftest.py failed"
  "$python_cmd" "$repo_dir/scripts/run_code_map_project_scan_plan_selftest.py" >/dev/null || fail "scripts/run_code_map_project_scan_plan_selftest.py failed"
  "$python_cmd" "$repo_dir/scripts/run_code_map_project_scan_result_selftest.py" >/dev/null || fail "scripts/run_code_map_project_scan_result_selftest.py failed"
  "$python_cmd" "$repo_dir/scripts/run_code_map_static_graph_builder_selftest.py" >/dev/null || fail "scripts/run_code_map_static_graph_builder_selftest.py failed"
  "$python_cmd" "$repo_dir/scripts/run_code_map_review_update_diff_selftest.py" >/dev/null || fail "scripts/run_code_map_review_update_diff_selftest.py failed"
  "$python_cmd" "$repo_dir/scripts/run_code_map_full_flow_selftest.py" >/dev/null || fail "scripts/run_code_map_full_flow_selftest.py failed"
  "$python_cmd" "$skill_dir/scripts/frontend_source_map_selftest.py" >/dev/null || fail "frontend_source_map_selftest.py failed"
  "$python_cmd" "$skill_dir/scripts/unified_graph_selftest.py" >/dev/null || fail "unified_graph_selftest.py failed"
  "$python_cmd" "$skill_dir/scripts/external_graph_provider_intake_selftest.py" >/dev/null || fail "external_graph_provider_intake_selftest.py failed"
else
  fail "python3 or python is required for JSON validation"
fi

if [[ -d "$repo_dir/$old_skill" ]]; then
  fail "$old_skill directory still exists"
fi

if grep -Fq "\"name\": \"$old_skill\"" "$repo_dir/wuyong-skill-versions.md" || grep -Fq "\"path\": \"$old_skill\"" "$repo_dir/wuyong-skill-versions.md"; then
  fail "wuyong-skill-versions.md still registers $old_skill"
fi

if command -v rg >/dev/null 2>&1; then
  refs=()
  while IFS= read -r ref; do
    refs+=("$ref")
  done < <(
    cd "$repo_dir" && rg -n "$old_skill" . \
      --glob "!codex_context/**" \
      --glob "!codex_artifact/**" \
      --glob "!wuyong-code-map/README.md" \
      --glob "!wuyong-code-map/SKILL.md" \
      --glob "!wuyong-code-map/references/从源码地图迁移到代码地图.md" \
      --glob "!wuyong-code-map/scripts/self-test.sh" \
      --glob "!wuyong-code-map/scripts/self-test.ps1" \
      --glob "!.git/**" || true
  )
  if (( ${#refs[@]} > 0 )); then
    fail "active $old_skill references remain: ${refs[*]}"
  fi
elif command -v grep >/dev/null 2>&1; then
  refs=()
  while IFS= read -r ref; do
    refs+=("$ref")
  done < <(
    cd "$repo_dir" && grep -R -n -F "$old_skill" . \
      --exclude-dir=.git \
      --exclude-dir=codex_context \
      --exclude-dir=codex_artifact \
      --exclude-dir=__pycache__ \
      --exclude-dir=.pytest_cache \
      --exclude=self-test.sh \
      --exclude=self-test.ps1 \
      | grep -v -F "wuyong-code-map/README.md" \
      | grep -v -F "wuyong-code-map/SKILL.md" \
      | grep -v -F "wuyong-code-map/references/从源码地图迁移到代码地图.md" || true
  )
  if (( ${#refs[@]} > 0 )); then
    fail "active $old_skill references remain: ${refs[*]}"
  fi
else
  fail "rg or grep is required for reference validation"
fi

if (( ${#failures[@]} > 0 )); then
  echo "fail"
  for item in "${failures[@]}"; do
    echo "- $item"
  done
  exit 1
fi

echo "pass"
