# 素材检索与署名

V 为 media.py 的绝对路径。在同一项目根执行，联网只发送公开检索词。未获联网授权时使用自备素材。
搜索只返回候选。检查原始页面、署名、许可和预期用途，再用所选 ID 下载。用新目录接收每次登记结果。

```bash
python3 "$V" search-assets 月球 --kind image --limit 5
python3 "$V" fetch-assets 月球 images --kind image --limit 5 --id "$IMAGE_ID"
python3 "$V" search-assets moon --kind video
python3 "$V" fetch-assets moon clips --kind video --id "$VIDEO_ID" --base-assets images/assets.json
```

- 默认图片源为 openverse、wikimedia、nasa，视频源为 wikimedia、internet_archive、nasa。
  用 `--sources wikimedia nasa` 指定优先来源。遇限流或忙错时退避，必要时补查默认源。
- 显式选择 pexels 或 pixabay 时仅读取 PEXELS_API_KEY 或 PIXABAY_API_KEY 环境变量，缺失返回
  unavailable 并尝试默认源。服务商条款不会自动登记为开放许可。
  禁止将密钥传入命令、提示、日志和文件。不要在工作区存放凭据。
- 默认只下载 `downloadable: true` 的候选。当前接受明确的 CC BY、CC0、公版标记，
  NASA 还要求明确来源和整项作品的公版声明。独立核对第三方版权、人物肖像和标识限制。
  检索和下载必须使用相同参数，重复 `--id` 可选多项。程序重新检索，拒绝已失效的 ID 和外部 URL。
- 仅连接允许的 HTTPS 域名，每跳检查公网地址。遇到 nonpublic_address 时保留阻断，换本地素材。
  图片限 20 MiB，视频限 128 MiB。缓存为项目根 .media-cache，下载文件按内容摘要命名。

### 显式选项

遇到 `tun_fake_ip_blocked` 时，先核对当前网络是否使用可信的 TUN Fake-IP 代理。
确认后可给查找和下载命令追加 `--allow-tun-fake-ip`，或仅为该进程设置
`WUYONG_MEDIA_ALLOW_TUN_FAKE_IP=1`。该选项只允许白名单 HTTPS 域名的全部地址落在
`198.18.0.0/15` 内，仍检查每跳域名、证书和 SNI。不要在不明网络中启用。

Pexels、Pixabay 和没有明确公版声明的 NASA 条目会标记
`provider_terms_confirmation_required`。查阅返回的 license_url，确认用户接受相应条款、
用途符合授权后，才可在 fetch-assets 后附加 `--confirm-provider-terms`。
此时台账保留原条款和 `provider_terms_confirmed: true`。缺失或冲突的许可仍会拒绝。

## 登记宿主图片

先由 wuyong-image 按用户要求完成宿主生图或编辑。确认输出和参考图的使用权后，保存
`image_runtime.py receive` 输出的完整 JSON。已有回执可直接执行第二行。

```bash
python3 "$I" receive --request request.json --source-file generated.png > receipt.json
python3 "$V" register-image receipt.json final --id cover --rights-confirmed --base-assets clips/assets.json
```

I 指向 wuyong-image/scripts/image_runtime.py。仅接收 host-imagegen。回执提供文件证据，无法证明调用身份或使用权。
不自动切换付费服务。回执可记录当前工作区内的绝对路径，素材清单只记录相对路径。保留原回执和图片。

每次可省略 `--base-assets` 从空清单开始。用最后一次的 assets.json 校验分镜。
同时交付 credits.json 和 credits.md，保留缓存文件。modifications 记录登记时的处理，
发布前请按成片补充裁切、缩放、混音等改动并复核署名。
