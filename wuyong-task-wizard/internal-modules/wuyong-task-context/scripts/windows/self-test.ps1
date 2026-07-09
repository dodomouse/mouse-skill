$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$skillDir = Split-Path -Parent (Split-Path -Parent $scriptDir)

function Invoke-Python3 {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$PythonArguments
    )

    $pythonCommand = $null
    $pythonPrefix = @()

    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        & $pyLauncher.Source -3 -c "import sys; raise SystemExit(0 if sys.version_info[0] == 3 else 1)"
        if ($LASTEXITCODE -eq 0) {
            $pythonCommand = $pyLauncher.Source
            $pythonPrefix = @("-3")
        }
    }

    if (-not $pythonCommand) {
        $python = Get-Command python -ErrorAction SilentlyContinue
        if ($python) {
            & $python.Source -c "import sys; raise SystemExit(0 if sys.version_info[0] == 3 else 1)"
            if ($LASTEXITCODE -eq 0) {
                $pythonCommand = $python.Source
            }
        }
    }

    if (-not $pythonCommand) {
        throw "Python 3 is required but neither 'py -3' nor 'python' is available."
    }

    & $pythonCommand @pythonPrefix @PythonArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Python command failed with exit code ${LASTEXITCODE}: $($PythonArguments -join ' ')"
    }
}

$required = @(
    "MODULE.md", "VERSION", "README.md", "references\README.md", "templates\README.md",
    "scripts\tool.py", "scripts\install.sh", "scripts\install.ps1", "scripts\self-test.sh", "scripts\self-test.ps1",
    "scripts\macos\install.sh", "scripts\macos\self-test.sh", "scripts\linux\install.sh", "scripts\linux\self-test.sh",
    "scripts\windows\install.ps1", "scripts\windows\self-test.ps1"
)
foreach ($relative in $required) {
    if (-not (Test-Path (Join-Path $skillDir $relative))) { throw "Missing $relative" }
}
$skill = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "MODULE.md")
if ($skill -notmatch "(?m)^name:\s+wuyong-task-context\s*$") { throw "Missing matching frontmatter name" }
$readme = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "README.md")
$storage = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "references\storage-layout.md")
$toolPath = Join-Path $skillDir "scripts\tool.py"
$installPs1 = Get-Content -Raw -Encoding UTF8 (Join-Path $skillDir "scripts\windows\install.ps1")
$searchText = $skill + "`n" + $readme + "`n" + $storage
foreach ($pattern in @("TASK_CONTEXT_ROOT", "wuyong-task-context", "resume", "wuyong-context-task", '$env:USERPROFILE', '$env:CODEX_HOME', "list", "preflight", "delete", "restore", "self-improving")) {
    if (-not $searchText.Contains($pattern)) { throw "task context docs missing $pattern" }
}
$toolCheck = @'
import sys
from pathlib import Path

path = Path(sys.argv[1])
patterns = [
    'os.environ.get(',
    'USERPROFILE',
    'HOME',
    'Path.home()',
    'CUSTOM_TASK_CONTEXT_DIRNAME',
    'root-defaults',
    'command_preflight',
    'show_runtime_roots',
    'delete_task',
    'restore_task',
    'self_improving_preflight',
    'forbidden_loads',
    'current_system_time',
]
text = path.read_text(encoding='utf-8', errors='replace')
missing = [pattern for pattern in patterns if pattern not in text]
if missing:
    print('tool.py missing ' + ', '.join(missing), file=sys.stderr)
    raise SystemExit(1)
'@
Invoke-Python3 -PythonArguments @("-c", $toolCheck, $toolPath)
foreach ($pattern in @('$env:CODEX_HOME', '$env:USERPROFILE', '$HOME', "Join-Path")) {
    if (-not $installPs1.Contains($pattern)) { throw "install.ps1 missing $pattern" }
}
foreach ($pattern in @("TASK_CONTEXT_ROOT", "wuyong-task-context", "resume")) {
    if (-not $skill.Contains($pattern)) { throw "MODULE.md missing $pattern" }
}
Write-Host "wuyong-task-context self-test passed."
