# Download Policy

下载必须满足：

- `allow_download=true`
- `explicit_download_urls` 非空，或 requested URL 本身被明确作为下载 URL 授权
- URL 匹配 `allowed_domains` 或 `allowed_url_prefixes`
- 输出写入 `ARTIFACT_ROOT`
- 产出 `download-manifest.json`

下载与执行/安装分别判断。`.zip`、`.jar`、`.js`、installer、release package 和 source bundle 不因扩展名被阻断；后续执行或安装按真实风险单独决策。

如果需要 Chrome 登录态下载，使用 foreground-assisted：打开下载 URL，让 Chrome 自己使用登录态下载。Host/adapter 能可靠确定路径时自动 finalize；不能用 cookie/token 构造请求。

## finalize-download

`download-file` 先把同一 `access_id` 的 host-known roots、expected filename 和 before snapshot 注册为当前同进程 trusted issued locator，并只把非权威投影写入 manifest；只有该 locator 之后的新文件唯一且稳定时才自动调用 `finalize-download` 导入 `ARTIFACT_ROOT`。没有当前 registry locator、request digest 或 manifest 投影不一致时拒绝 finalize；没有新候选时保持 pending，预存同名文件不能冒充本次下载；多个同等新候选时返回技术性路径歧义，不把路径选择描述成再次授权。`--downloaded-file` 仅是同一 trusted host 调用中的可选 override：

- 先校验原始 request 的 download policy。
- 被自动定位或显式 override 的 downloaded file 必须存在且是普通文件。
- `downloaded-file` 不得位于 `codex_context`、`.git` 或 skill source。
- 文件复制到 `<ARTIFACT_ROOT>/chrome-access/<access_id>/downloads/`。
- `download-manifest.json` 记录 filename、size、sha256、redacted source basename、source 和 credential export=false；serialized `issued_locator` 不能创建或恢复 authority。
- finalize 成功、歧义、非法路径或 locator 投影不一致等终止结果会消费 locator；旧 manifest、复用 `access_id` 和 replay 均不能再次 finalize。
- 不读取文件正文到 context，不自动执行、安装、上传或解压。
