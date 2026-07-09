$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$guard = Join-Path (Join-Path $scriptDir "scripts") "migrate_visible_skills.py"
if (Get-Command py -ErrorAction SilentlyContinue) {
  & py -3 $guard --apply
} elseif (Get-Command python3 -ErrorAction SilentlyContinue) {
  & python3 $guard --apply
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
  & python $guard --apply
} else {
  throw "Python 3 is required to run migrated visible skill guard."
}
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$target = Join-Path (Join-Path (Join-Path $scriptDir "platform") "windows") "install.ps1"
if (-not (Test-Path $target)) { throw "Missing Windows platform installer: $target" }
& $target @args
