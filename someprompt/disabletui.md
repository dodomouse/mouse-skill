你现在要处理一个 Codex CLI 本地配置问题：永久屏蔽 Codex TUI 的 transcript overlay，避免用户误触 Ctrl+T 后进入 / TRANSCRIPT / 页面导致任务中断。

强制要求：
1. 必须使用已安装的 wuyong-habit skill。
2. 必须按 wuyong-habit 要求输出阶段进度、总耗时、北京时间。
3. 这是本地配置修复任务，不要修改任何项目源码仓库。
4. 只允许修改 Codex 用户配置文件：
   - 如果环境变量 CODEX_HOME 存在，则配置路径为 $CODEX_HOME/config.toml
   - 否则配置路径为 ~/.codex/config.toml
5. 修改前必须备份原配置文件。
6. 修改必须幂等：重复执行不会产生重复的 [tui.keymap.global] 表，也不会破坏原有配置。
7. 保留原配置文件中的其他内容、注释和格式，尽量只做最小修改。
8. 不要自动启动交互式 codex，避免嵌套 Codex 会话。
9. 如果遇到解析失败、权限问题、文件损坏等情况，不能强行覆盖，必须保留现场、输出原因和恢复建议。

背景：
Codex CLI TUI 中 transcript overlay 默认由 Ctrl+T 触发。目标是在 Codex 配置中加入或修改：

[tui.keymap.global]
open_transcript = []

这表示解绑 open_transcript 动作，从而屏蔽 Ctrl+T 打开 transcript overlay。

执行步骤：

一、环境检查
1. 输出当前系统信息：
   - uname -a
   - whoami
   - echo "$SHELL"
   - echo "$CODEX_HOME"
   - command -v codex
   - codex --version
2. 判断配置文件路径：
   - 如果 CODEX_HOME 非空，使用 "$CODEX_HOME/config.toml"
   - 否则使用 "$HOME/.codex/config.toml"
3. 确保配置目录存在。

二、备份配置
1. 如果配置文件已经存在，复制为：
   config.toml.bak-YYYYMMDD-HHMMSS
2. 如果配置文件不存在，创建新的空配置文件，但也要在报告中说明“原配置不存在”。

三、幂等修改配置
使用 Python 脚本完成最小化 patch，要求：
1. 如果已存在 [tui.keymap.global]：
   - 如果里面已有 open_transcript = ...，替换为 open_transcript = []
   - 如果没有 open_transcript，则在该表内追加 open_transcript = []
2. 如果不存在 [tui.keymap.global]：
   - 在文件末尾追加：

     [tui.keymap.global]
     open_transcript = []

3. 不要删除其他配置。
4. 不要重复追加多个 [tui.keymap.global]。
5. 不要修改 [tui.keymap.composer] 等其他 keymap，除非只是读取验证。

建议使用如下逻辑实现，但可以按实际情况优化：

python3 <<'PY'
from pathlib import Path
from datetime import datetime
import os
import re
import sys
import shutil
import tomllib

codex_home = os.environ.get("CODEX_HOME")
if codex_home:
    config_path = Path(codex_home).expanduser() / "config.toml"
else:
    config_path = Path.home() / ".codex" / "config.toml"

config_path.parent.mkdir(parents=True, exist_ok=True)

original_exists = config_path.exists()
text = config_path.read_text(encoding="utf-8") if original_exists else ""

backup_path = None
if original_exists:
    backup_path = config_path.with_name(
        config_path.name + ".bak-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    )
    shutil.copy2(config_path, backup_path)

table_pat = re.compile(r'(?ms)^(\[tui\.keymap\.global\]\s*)(.*?)(?=^\[|\Z)')

def patch_table(match):
    head = match.group(1)
    body = match.group(2)
    if re.search(r'(?m)^\s*open_transcript\s*=', body):
        body = re.sub(
            r'(?m)^\s*open_transcript\s*=.*$',
            'open_transcript = []',
            body,
            count=1,
        )
    else:
        if body and not body.endswith("\n"):
            body += "\n"
        body += "open_transcript = []\n"
    return head + body

if table_pat.search(text):
    new_text = table_pat.sub(patch_table, text, count=1)
else:
    new_text = text
    if new_text and not new_text.endswith("\n"):
        new_text += "\n"
    new_text += "\n[tui.keymap.global]\nopen_transcript = []\n"

# 写入前先用 tomllib 验证新 TOML 有效性
try:
    parsed = tomllib.loads(new_text)
except Exception as e:
    print(f"[ERROR] patched config is invalid TOML: {e}", file=sys.stderr)
    if backup_path:
        print(f"[INFO] backup preserved at: {backup_path}", file=sys.stderr)
    sys.exit(2)

value = (
    parsed
    .get("tui", {})
    .get("keymap", {})
    .get("global", {})
    .get("open_transcript", "__MISSING__")
)

if value != []:
    print(f"[ERROR] validation failed: open_transcript is {value!r}, expected []", file=sys.stderr)
    sys.exit(3)

config_path.write_text(new_text, encoding="utf-8")

print(f"CONFIG_PATH={config_path}")
print(f"ORIGINAL_EXISTS={original_exists}")
print(f"BACKUP_PATH={backup_path if backup_path else ''}")
print("PATCH_RESULT=open_transcript disabled")
PY

四、验证
1. 使用 Python tomllib 再次读取最终配置文件，确认：
   - TOML 语法有效
   - tui.keymap.global.open_transcript 的值是空数组 []
2. 输出最终配置中与 TUI keymap 有关的片段，可以用：
   - sed / awk
   - 或 Python 提取
3. 执行：
   - codex --version
   - codex --help >/tmp/codex-help-check.txt
   确认 codex 命令仍可正常运行。
4. 不要启动交互式 codex。

五、输出报告
在终端输出一份简短报告，必须包含：
1. 是否完成。
2. 实际修改的配置文件路径。
3. 备份文件路径。
4. 最终生效配置片段：

   [tui.keymap.global]
   open_transcript = []

5. 验证命令和结果。
6. 明确提醒：
   - 已经运行中的 Codex 会话通常需要退出并重新进入才会加载新配置。
   - 如果当前任务需要继续，可在原目录执行 codex resume --last。
   - 之后按 Ctrl+T 应该不会再进入 transcript overlay。
7. 如果失败：
   - 不要隐藏错误。
   - 输出失败原因。
   - 输出是否已生成备份。
   - 输出手工恢复命令，例如 cp <backup> <config>。

六、完成标准
只有满足以下条件才算完成：
1. 配置文件 TOML 语法有效。
2. open_transcript 已经等于 []。
3. 原配置已备份，或原配置不存在时已说明。
4. 未修改任何项目源码。
5. 输出了配置路径、备份路径、验证结果和重启 Codex 的说明。
