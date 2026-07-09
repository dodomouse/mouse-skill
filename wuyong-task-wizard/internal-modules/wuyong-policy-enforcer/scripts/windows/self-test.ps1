$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)
$skillName = Split-Path -Leaf $skillDir

foreach ($relative in @(
    "SKILL.md",
    "VERSION",
    "README.md",
    "references/README.md",
    "templates/README.md",
    "scripts/install.sh",
    "scripts/install.ps1",
    "scripts/self-test.sh",
    "scripts/self-test.ps1",
    "scripts/macos/install.sh",
    "scripts/macos/self-test.sh",
    "scripts/linux/install.sh",
    "scripts/linux/self-test.sh",
    "scripts/windows/install.ps1",
    "scripts/windows/self-test.ps1"
)) {
    if (-not (Test-Path (Join-Path $skillDir $relative))) { throw "Missing $relative" }
}

$version = (Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "VERSION")).Trim()
if (-not $version) { throw "VERSION is empty" }
$skill = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "SKILL.md")
$readme = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "README.md")
if ($skill -notmatch "(?m)^name:\s+$([regex]::Escape($skillName))\s*$") { throw "Missing matching frontmatter name" }
if ($skill -notmatch "(?m)^description:\s+.+$") { throw "Missing frontmatter description" }
foreach ($pattern in @("internal support skill", "Lazy Load", "Control Plane Markers")) {
    if (-not $skill.Contains($pattern)) { throw "SKILL.md missing $pattern" }
}
foreach ($pattern in @("Lazy Load Contract", "self-test")) {
    if (-not $readme.Contains($pattern)) { throw "README.md missing $pattern" }
}
$searchText = $skill + "`n" + $readme
foreach ($dir in @("references", "templates")) {
    $path = Join-Path $skillDir $dir
    if (Test-Path $path) {
        Get-ChildItem -Path $path -Recurse -File | ForEach-Object {
            $searchText += "`n" + (Get-Content -Raw -Encoding UTF8 $_.FullName)
        }
    }
}
$patternsBySkill = @{
    "wuyong-runtime-trace" = @("runtime trace", "claim_evidence_map", "tools_used", "route_skill_evidence")
    "wuyong-policy-enforcer" = @("Policy Decision", "allow / block / needs_user_decision", "allowed paths", "no-touch paths", "desktop-input-authorized", "perform_secondary_action")
    "wuyong-context-budgeter" = @("minimal bootstrap", "resume_load_plan", "raw_evidence_loaded", "task_kb_full_loaded")
    "wuyong-verification-orchestrator" = @("Verification Gate", "acceptance_matrix", "completion_decision", "unverified")
    "wuyong-change-impact-reviewer" = @("Change Impact Report", "Diff Purpose Map", "Rollback Plan", "Review Recommendation")
    "wuyong-ci-adapter" = @("detected_ci", "minimal_commands", "full_commands", "ci_failure_mapping")
    "wuyong-environment-doctor" = @("environment_status", "runtime_versions", "missing_dependencies", "recommended_fix")
}
if (-not $patternsBySkill.ContainsKey($skillName)) { throw "Unsupported control plane skill: $skillName" }
foreach ($pattern in $patternsBySkill[$skillName]) {
    if (-not $searchText.Contains($pattern)) { throw "Missing required pattern for ${skillName}: $pattern" }
}
Write-Host "$skillName self-test passed."
