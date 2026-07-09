# Platform Support

`wuyong-task-wizard` must support macOS, Windows 11, and Linux for installation, self-test, and healthcheck routing.

## Supported Platforms

| Platform | Shell | Install command | Self-test command |
| --- | --- | --- | --- |
| macOS | bash | `bash wuyong-task-wizard/scripts/macos/install.sh` | `bash wuyong-task-wizard/scripts/macos/self-test.sh` |
| Linux | bash | `bash wuyong-task-wizard/scripts/linux/install.sh` | `bash wuyong-task-wizard/scripts/linux/self-test.sh` |
| Windows 11 | PowerShell | `powershell -ExecutionPolicy Bypass -File .\wuyong-task-wizard\scripts\windows\install.ps1` | `powershell -ExecutionPolicy Bypass -File .\wuyong-task-wizard\scripts\windows\self-test.ps1` |

## Command Rules

- If the user says macOS, output bash / `.sh` / `python3` commands.
- If the user says Linux, output bash / `.sh` / `python3` commands.
- If the user says Windows 11, output PowerShell / `.ps1` / `py -3` commands.
- If the user says multiple platforms, output each requested command set with clear labels.
- If the target platform is unknown and a command must be run, ask for platform with Chinese numbered options before execution.
- Do not give POSIX-only commands as the only answer for Windows 11.
- Do not give PowerShell-only commands as the only answer for macOS or Linux.

## Path Rules

- Default install root is `CODEX_HOME` when set.
- macOS fallback is `$HOME/.codex`.
- Linux fallback is `$HOME/.codex`.
- Windows 11 fallback is `$env:USERPROFILE\.codex`, then `$HOME\.codex` if needed.
- Scripts must quote paths and use platform path helpers such as `Join-Path` in PowerShell.
- Documentation and wizard outputs should avoid user-specific absolute paths and drive-specific examples.

## Platform Directory Rules

- macOS scripts live in `scripts/macos/` or `platform/macos/`.
- Linux scripts live in `scripts/linux/` or `platform/linux/`.
- Windows scripts live in `scripts/windows/` or `platform/windows/`.
- Legacy `scripts/install.*`, `scripts/self-test.*`, and root `install.*` files are wrappers only.

## Healthcheck Rules

- `scripts/run_all_checks.py` is the cross-platform healthcheck entry.
- On macOS it runs `.sh` self-tests through bash.
- On Linux it runs `.sh` self-tests through bash.
- On Windows 11 it runs `.ps1` self-tests through PowerShell.
- Temporary install checks must use the platform-native root installer: `platform/macos/install.sh` on macOS, `platform/linux/install.sh` on Linux, and `platform/windows/install.ps1` on Windows 11.
