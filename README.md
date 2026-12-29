# 韵声插件市场 · Yunn Plugins

[下载最新签名目录](https://github.com/ca-x/yunn-plugins-releases/releases/latest/download/catalog.json) · [所有版本](https://github.com/ca-x/yunn-plugins-releases/releases) · [公钥](catalog.pub) · [校验和](SHA256SUMS)

当前版本、修订号、源码提交与摘要见 [market.json](market.json)，当前有效清单以签名 [catalog.json](catalog.json) 为准。

首发 **v1.0.0** · 目录修订 **1** · 截止 **2027-12-31 00:00 UTC**。8 套播放器外观，共 16 份 v1 只读插件，均随产品包含。主题只声明配色和排版，布局只读播放状态，无第三方 JS、原生动态库或服务器可执行程序。

| 播放器 | 主题 | 正在播放布局 |
| --- | --- | --- |
| 黑胶唱机 | [tech.yunn.vinyl.theme](packages/tech.yunn.vinyl.theme/1.0.0/manifest.json) | [tech.yunn.vinyl.layout](packages/tech.yunn.vinyl.layout/1.0.0/manifest.json) |
| 磁带卡座 | [tech.yunn.cassette.theme](packages/tech.yunn.cassette.theme/1.0.0/manifest.json) | [tech.yunn.cassette.layout](packages/tech.yunn.cassette.layout/1.0.0/manifest.json) |
| 彩色黑胶 | [tech.yunn.soft-static.theme](packages/tech.yunn.soft-static.theme/1.0.0/manifest.json) | [tech.yunn.soft-static.layout](packages/tech.yunn.soft-static.layout/1.0.0/manifest.json) |
| 黑胶唱片室 | [tech.yunn.vinyl-collection.theme](packages/tech.yunn.vinyl-collection.theme/1.0.0/manifest.json) | [tech.yunn.vinyl-collection.layout](packages/tech.yunn.vinyl-collection.layout/1.0.0/manifest.json) |
| 唱片封套 | [tech.yunn.album-slide.theme](packages/tech.yunn.album-slide.theme/1.0.0/manifest.json) | [tech.yunn.album-slide.layout](packages/tech.yunn.album-slide.layout/1.0.0/manifest.json) |
| 棱镜光谱 | [tech.yunn.prism.theme](packages/tech.yunn.prism.theme/1.0.0/manifest.json) | [tech.yunn.prism.layout](packages/tech.yunn.prism.layout/1.0.0/manifest.json) |
| iPod | [tech.yunn.ipod.theme](packages/tech.yunn.ipod.theme/1.0.0/manifest.json) | [tech.yunn.ipod.layout](packages/tech.yunn.ipod.layout/1.0.0/manifest.json) |
| 锤子唱机 | [tech.yunn.smartisan.theme](packages/tech.yunn.smartisan.theme/1.0.0/manifest.json) | [tech.yunn.smartisan.layout](packages/tech.yunn.smartisan.layout/1.0.0/manifest.json) |

## 如何使用

1. 使用支持相应渲染器的播放器：内置主题在播放页直接切换，无需配置市场。锤子唱机的 Web 渲染器从 Core 0.3.36 提供；旧版原生客户端需要更新程序才能支持，下载布局不会安装渲染器。
2. 若需向已配对设备分发，管理员须先通过可信渠道独立核对目录 Ed25519 公钥，再在 Core TOML **顶层**配置并重启：

```toml
plugin_catalog_key = "331f3b7f93b780bfe121fdb6ab70ce871855a143c37370c88267ae39bca6fc1b"
```

3. 打开「Core 管理 → 插件管理 → 插件市场」，获取官方目录，或手动导入本页 `catalog.json`，再核对发布者、能力和摘要，逐个批准。导入不是批准，批准也不会替用户切换主题。新修订会清除旧审批，过期停止分发。下载失败可重试或用离线文件。
4. `packages/` 按 ID、版本提供相同的清单和分离签名。发布者公钥 `d207e5cf509114d811b3999288fc26ed8d6aecd21e43435e84e88e7cca10c533` 不可用作目录根。下载后在根目录运行 `sha256sum -c SHA256SUMS` 可检查文件一致性，但不能代替签名验证。

歌词、封面和资料维护由随 Core 构建的 `tech.yunn.metadata` 扩展提供，需在「已安装」中授权，不在可下载 UI 目录中。

## 构建与发布

[GitHub Actions](https://github.com/ca-x/yunn-plugins-releases/actions/workflows/build.yml) 只在本公开仓库 `main` 运行。每 15 分钟检查一次私有源码仓库 `ca-x/yunn-plugins` 的正式 `vX.Y.Z` 标签，按版本从小到大每次发布一个。GitHub 调度可能延迟。手动运行默认 `check`，仅重建、验签和打包，不写市场。`publish` 可指定未发布标签和预期源码提交；`v1.0.0` 仅支持回放校验。

- `source-read` 环境只允许 `main` 分支；`SRC_DEPLOY_KEY` 是仅可读取插件源仓库的独立 Deploy Key。构建锁定标签对应提交，运行 Rust 和 Node 构建，不缓存、不上传源码或构建日志。目录及发布者的签名私钥不进入 GitHub。仅 `publish` 任务使用内置令牌写本仓库。
- 对照离线签发的目录逐字节核验全部重建清单、两级签名、有效期和版本。仅输出公开清单和分离签名、根公钥、目录、校验表和离线 ZIP。旧包路径保留，当前 ZIP 和 SHA256SUMS 只包含本版目录对应文件。`market.json` 仅用于发行对账，不是信任根。
- `main` 和同名公开标签原子推送成功即对 Core 生效。之后补齐草稿的四份附件，核对 GitHub SHA-256 再公开。若中断，下一轮先按 `market.json` 固定的源码提交恢复；同名异内容、异常草稿或标签移动会停止，须人工核对。已发布版本不覆盖，内容修正须重新签发更高修订。不要移动标签或回退 `main`。

本地检查：`actionlint` 和 `python3 -B -m unittest discover -s .github/ci -v`。发行使用 GitHub 托管 Linux 环境的 Git、GitHub CLI、Python 3、OpenSSL 3、Rust/Cargo 和 Node.js，使用固定提交的 `actions/checkout`（MIT）；不向插件包添加运行时依赖。

## V2 在线音源

`lx-v*`（洛雪 · LX）和 `mygo-v*`（MyGo Music）是独立的服务插件标签。v1 市场的定时任务会跳过它们，服务发布不改变 Latest。仅在本仓库 `main` 手动运行 [service.yml](https://github.com/ca-x/yunn-plugins-releases/actions/workflows/service.yml)，填写私有源码标签 `tag` 和对应的完整提交 `revision`，先用 `check` 核对 Linux x86_64、aarch64 两个包。每个包只包含所选服务的 worker、清单、许可、源码提交和离线打包说明及工具。MyGo 需要 Core ≥ 0.3.49，离线打包时在 `pack.mjs` 的参数末尾加 `--mygo`。

## 原生音源目录（独立签发）

Core ≥ 0.3.45 使用[自动更新的签名目录](services-v2.json)，收录 [LX 正式版](https://github.com/ca-x/yunn-plugins-releases/releases?q=lx-v)。重新导入 JS 并启用后可直接选平台搜索，不再导入歌单。播放需另行批准域名。安装 [MyGo Music](https://github.com/ca-x/yunn-plugins-releases/releases?q=mygo-v) 前须升级至 Core ≥ 0.3.49；旧版即使看到条目也无法识别新清单。

Core 0.3.44 内置[服务公钥](services.pub)与首份[签名目录](services.json)。修订 1 收录 [LX 1.1.0](https://github.com/ca-x/yunn-plugins-releases/releases/tag/lx-v1.1.0)（Linux x86_64、aarch64），保留 1.0.0 供重启验包，2027-12-28 00:00 UTC 到期。管理员在官方市场选择「在线音源 → 检查音源插件更新」，确认后再安装。需旗舰版槽位 5001，升级后重新导入并审批来源。包内没有音源。

`services.json` 中的 `signature` 为 Ed25519 十六进制签名，消息是 `payload` 字符串原始 UTF-8 字节，不重排 JSON。公钥以 Core 内置值为准，不在线更换。每次发布提升修订，保留历史条目并追加新版本。过期后停止新安装，已安装包仍会在启动时核验。构建成功不代表获准分发，主题发布流程和密钥均不能授权原生程序。

`service.yml` 的 `publish` 在双架构发布成功后自动核对构建摘要、Release 摘要、源码提交及清单，独立签名任务只更新 `services-v2.json`。各插件按 ID 独立递增版本，保留全部历史。`check` 不发布；`renew` 仅允许以所选插件的最新标签、原提交和相同的两个包续期，不构建、不追加版本。失败后重试失败任务，禁止移动标签或覆盖正式包。签名使用限 main 分支的 `service-signing` 环境，构建任务无法读取签名密钥。管理员仍需确认安装。
