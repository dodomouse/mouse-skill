# Platform support

只在 admitted Managed Workflow 或 task-resume 需要判断 secure snapshot 平台能力时加载。

公开平台声明从实现和 capability metadata 投影，不在 Wizard 建立第二套表格。Task Context secure snapshot 支持 POSIX anchored storage 和 Windows verified-parent/reparse-safe storage；缺少对应原生安全原语的平台 fail closed。

当前证据入口：Task Context 的 POSIX/Windows self-tests、Task Resume self-test，以及 capability consistency tests。
