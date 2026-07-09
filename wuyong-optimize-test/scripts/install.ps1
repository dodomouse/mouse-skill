$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent $scriptDir
$skillName = Split-Path -Leaf $skillDir
$scope = "user"
$mode = "link"

for ($i = 0; $i -lt $args.Count; $i++) {
  switch -Regex ($args[$i]) {
    '^--scope$' {
      $i++
      if ($i -ge $args.Count) { throw "--scope requires user, codex-home, or repo" }
      $scope = $args[$i]
      continue
    }
    '^--scope=' {
      $scope = $args[$i].Substring("--scope=".Length)
      continue
    }
    '^--copy$' {
      $mode = "copy"
      continue
    }
    '^--link$' {
      $mode = "link"
      continue
    }
    '^-h$|^--help$' {
      Write-Output "Usage: install.ps1 [--scope user|codex-home|repo] [--link|--copy]"
      exit 0
    }
    default {
      throw "Unknown install option: $($args[$i])"
    }
  }
}

switch ($scope) {
  "user" {
    $destRoot = if ($env:AISKILL_SKILLS_ROOT) { $env:AISKILL_SKILLS_ROOT } else { Join-Path $HOME ".agents\skills" }
  }
  "codex-home" {
    $codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME ".codex" }
    $destRoot = Join-Path $codexHome "skills"
  }
  "repo" {
    Write-Output "Repo-scope install is intentionally not automatic."
    Write-Output "To use repo-local skills, point Codex/agent tooling at: $skillDir"
    exit 0
  }
  default {
    throw "Unsupported --scope: $scope"
  }
}

$destDir = Join-Path $destRoot $skillName
New-Item -ItemType Directory -Force -Path $destRoot | Out-Null

if (Test-Path -LiteralPath $destDir) {
  Remove-Item -LiteralPath $destDir -Recurse -Force
  Write-Output "Uninstalled previous $skillName install at: $destDir"
}

if ($mode -eq "copy") {
  Copy-Item -LiteralPath $skillDir -Destination $destDir -Recurse
  $installKind = "copy"
} else {
  try {
    New-Item -ItemType SymbolicLink -Path $destDir -Target $skillDir | Out-Null
    $installKind = "symlink"
  } catch {
    Copy-Item -LiteralPath $skillDir -Destination $destDir -Recurse
    $installKind = "copy-fallback"
  }
}

if ($installKind.StartsWith("copy")) {
  $marker = @{schema_version="1.0"; repository="dodomouse/aiskill"; skill_name=$skillName; install_kind=$installKind; source_path=$skillDir} | ConvertTo-Json -Compress
  Set-Content -LiteralPath (Join-Path $destDir ".aiskill-managed.json") -Value $marker -Encoding UTF8
}

Write-Output "Installed $skillName to: $destDir ($installKind, scope=$scope)"
Write-Output "Restart or re-run Codex to pick up the new skill."
