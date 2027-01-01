# 韵声插件市场 · Yunn Plugins

[下载 v1 主题目录](https://github.com/ca-x/yunn-plugins-releases/releases/latest/download/catalog.json) · [可下载的发行包](https://github.com/ca-x/yunn-plugins-releases/releases) · [公钥](catalog.pub) · [校验和](SHA256SUMS)

**安装或更新插件**：请在 Core 的「插件管理 → 插件市场 → 官方目录」选择「全部」，点「检查插件更新」。[服务插件](services-v2.json)和[音效包](effects-v1.json)分别签发；GitHub 的 Latest 仅指 v1 主题目录。

旧版发行包可能已归档。已安装的服务插件仍用本地原包和签名目录中的历史摘要验包。旧下载地址失效时，请刷新目录后下载当前版本；需要离线恢复时，请保留同一时点的安装包、目录和数据备份。

## v1 只读主题与布局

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

## 韵声音效 · 预设与原生选择页

[韵声音效](https://github.com/ca-x/yunn-plugins-releases/releases?q=effects-v) · 0.1.2 起需 Core ≥ 0.3.70、CherryStore ≥ 0.5.3、桌面或 Android ≥ 0.3.66。一个 `.yne` 同时携带原加密静态数据和双端签名选择页，不含 Worker。

- 管理员打开「插件管理 → 插件市场 → 官方目录 → 音效」，点「下载并安装 → 已安装 · 去配置」。后续用「检查插件更新」读取 `effects-v1.json`，不需为兼容的预设更新重发 Core。
- 手动安装：下载 `yunn.effects.yne`，核对同页 `SHA256SUMS`，用「从本地安装」验证并安装。
- 首次安装默认停用。到「已安装 → 韵声音效 → 设置」启用。配对的桌面端在「声音效果 → 音效」中可试听预设（0.1.2 沿用 18 个预设），不覆盖本机曲线。需要具备相应权益的旗舰版商店授权和 Core 联网验证，离线证书需先明确同意联网。

**自动上架**：包内携带签名加密封套，不需要逐包更新商店或 Core。按[签发说明](docs/native-pages.md)用 `effects-page.yml` 正式发布 `effects-vX.Y.Z`，附 `yunn.effects.yne` 和 `SHA256SUMS`。工作流显式调度 `main` 的 [effects.yml](.github/workflows/effects.yml)，每日 UTC 03:41 也会对账（含机器人发布或漏掉的事件）。无需手填版本、摘要或编辑 [effects-v1.json](effects-v1.json)。工作流按版本号选最高正式版，校验 GitHub 附件摘要、校验表、[发布者签名](publisher.pub)、标签和修订号，再由独立[市场签名](services.pub)签发索引。缺包、同修订异内容或降级时保留原目录，不改旧附件或 `services-v2.json`。不接触解密密钥。距到期不超过 30 天时自动续签，平时同版不重复提交。可在 `main` 手动运行此工作流立即对账，不需参数。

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

## V2 插件：在线音源、歌词与播放器主题

服务插件按 `插件名-vX.Y.Z` 独立发版，v1 定时任务会跳过这些标签，服务发布不改变 Latest。支持 Linux x86_64 / aarch64。在线音源需要旗舰版槽位 5001；**附加歌词源、歌词效果和播放器主题都不需要该槽位**。

**新一批在线音源请先升级到 Core ≥ 0.3.69。** 自下表所列版本起，两个 Linux 架构的发行包都必须附带同一对桌面和 Android 签名原生扩展页。见[本机构建、验签、部署者打包和 CI 签发说明](docs/native-pages.md)。历史服务包不补页。两款歌词插件分别安装，需 Core ≥ 0.3.70。附加歌词源的原生页面需客户端 ≥ 0.3.66。

| 源码标签 | 插件 ID | 最低 Core | 分发方式 |
| --- | --- | --- | --- |
| `lx-v*` | `tech.yunn.lx` | 1.2.3 起需 0.3.69 | 官方市场 · 洛雪 · LX |
| `mygo-v*` | `tech.yunn.mygo` | 0.1.2 起需 0.3.69 | 官方市场 · MyGo Music；离线打包加 `--mygo` |
| `netease-v*` | `tech.yunn.netease` | 0.2.3 起需 0.3.69 | 官方市场 · 网易云音乐 / NetEase Cloud Music |
| `radio-v*` | `tech.yunn.radio` | 0.2.1 起需 0.3.69 | 官方市场 · 世界电台 / Radio Browser；离线打包加 `--radio` |
| `players-v*` | `tech.yunn.players` | 0.3.71 | 官方市场 · 播放器主题 / Player themes；纯页面，无 Worker |
| `lyricstyles-v*` | `tech.yunn.lyricstyles` | 0.3.70 | 官方市场 · 歌词效果 / Lyric styles；纯页面，无 Worker |
| `lyrics-v*` | `tech.yunn.lyrics` | 0.1.1 起需 0.3.70 | 官方市场 · 附加歌词源 / Additional lyric sources；离线打包加 `--lyrics` |
| `musicnest-v*` | `tech.yunn.musicnest` | 0.1.1 起需 0.3.69 | **仅通用发行模板，部署者签署，不进官方市场** |

**播放器主题 0.1.0** 和 **歌词效果 0.1.1** 由管理员按需安装。桌面和 Android 客户端 ≥ 0.3.67 可在播放页切换八款主题，或在「播放选项 → 歌词效果」选择八款效果。桌面歌词可跟随播放器或单独选择。插件不可用时保留默认封面和经典列表；Web 播放器不执行原生页。

**附加歌词源 0.1.1** 可从网易云音乐、QQ 音乐、酷我音乐和酷狗音乐搜索曲库歌曲的歌词候选，不提供音频播放，也不需要安装网易云音乐播放插件。安装不等于授权。管理员需在 Core 的资料维护设置中允许联网和歌词查询，启用「附加歌词源」，再逐个选择来源。Core 将歌名、艺人和时长交给插件，搜索词可能发送到所选平台。来源的域名集合变化后须重新确认。

内置来源未找到可靠歌词时，Core 可向已授权且可用的附加源补查；原生候选页可手动切换版本。`lyrics-v0.1.1` 包内的说明和许可见 `lyrics/README.md`。离线打包时 `--lyrics` 不接收域名或 `--no-lyrics`。发行清单使用协议 2、`request: ["ui"]`、空 `settings` 和 [歌词检索协议 `lyricSearch` v1](docs/lyric-search-v1.md)，不得声明 `browse`、`editor` 或 `autoHosts`。CI 除检查通用协议外，还会逐项核对[发行配置](.github/ci/service-profiles.json)中四个来源的键、双语名称和精确域名列表。

**网易云音乐 0.2.3** 支持向配对客户端共享云盘、喜欢的音乐和创建、收藏的歌单，默认关闭。可匿名使用，也可由管理员在插件设置中扫码登录。启用前核对并允许播放域名（可按音源自动批准清单中列出的域名）。默认仅保留在 Core 内存，最多 24 小时。Core 0.3.59 起，更新音源后可在扫码前勾选「保持登录」，平台允许时加密保存，最长 30 天，退出、停用或修改来源即失效；共享该来源的用户可按平台当次授权播放。登录不保证可播，不支持试听或 DRM。包内的 `netease/README.md` 包含许可和配置说明。

**世界电台 0.2.3** 在「广播」浏览热门台、按地区、语言、标签、最低码率筛选，支持排序和共享收藏。搜索词会发送给 Radio Browser 主目录 `de1.api.radio-browser.info`，主目录不可用时可能发给备用目录 `fi1.api.radio-browser.info`。浏览和搜索不需要开放任意域名。收听时，管理员需单独开启「自动允许公网 HTTPS 播放请求」；这项权限不限于两个目录域名，请只对可信来源开启。原生客户端自动选择直连或 Core 中转，支持未加密 MP3/AAC-LC HLS；明文 HTTP 需管理员额外授权。目录状态可能滞后。

0.2.3 配合客户端 ≥ 0.3.66，当前音源的搜索结果或收藏列表为空时仍能操作正在收听的电台。此次仅更新页面，固定复用 0.2.2 的双架构 Worker。官方市场安装无需自行打包。仅部署者离线签署时，核对 `SHA256SUMS`、`REVISION` 和 `radio/README.md` 后，在解压目录用 Node ≥ 22 执行 `node pack.mjs ./worker "$HOME/yunn-service.pem" ./signed --radio`。私钥须为仓库外权限 0600 的部署者 Ed25519 密钥，不能用于官方目录。`--radio` 不接收域名或 `--no-lyrics`。

**MusicNest** 的 `browse.hosts` 和 `host` 选项均留空，模板不能直接安装。下载匹配架构的 Release，核对 `SHA256SUMS`、`REVISION` 和包内说明后，由部署者在解压目录执行 `node pack.mjs ./worker "$HOME/yunn-service.pem" ./signed --musicnest library.example.org --native ./musicnest`（先独立验签）。示例域名须替换为唯一获授权的 HTTPS 反代域名，反代只允许获授权 Core 访问。使用仓库外、权限 0600 的部署者 Ed25519 私钥；变更域名须重新签署。服务许可见 `musicnest/THIRD-PARTY.txt`。工作流不接收域名或部署者密钥。

在本仓库 `main` 手动运行 [service.yml](https://github.com/ca-x/yunn-plugins-releases/actions/workflows/service.yml)，填写私有源码 `tag`（如 `radio-v0.2.3`、`lyrics-v0.1.1` 或 `netease-v0.2.3`）及其对应的完整 40 位提交 `revision`：

1. 先跑 `check`。有 Worker 时用 `rust:1.100-bookworm` 和锁定依赖测试、构建双架构 worker（纯页面插件不含 Worker 和打包脚本），检查清单、许可、打包工具和源码提交，原生页只用临时开发根签名，不创建 Release 或签发目录。网易云音乐和 MusicNest 的 `browse.lyrics: true` 只表示可为该音源的曲目返回歌词，与独立的 `lyricSearch` 不同。不得使用离线兼容选项 `--no-lyrics` 构建市场包。
2. 核对结果后使用相同输入跑 `publish`。带原生页的市场插件先重新构建、独立签发原生页、校验并创建 Release，允许先下载做安装测试，随后在上架前匿名检查最低版本 Core 的 Linux amd64、arm64 两个镜像。其他插件在构建前核对相应前置条件。MusicNest 到此结束；其余服务须通过下述独立签发才在市场生效。
3. `renew` 仅供市场插件续期；MusicNest 会在进入签名环境前被拒绝。

歌词效果发版示例（在私有源码仓库中运行，确保远端不可移动标签已就绪）：

```sh
tag=lyricstyles-v$(node -p 'require("./services/lyricstyles/manifest.json").version')
revision=$(git rev-parse --verify "refs/tags/$tag^{commit}")
gh workflow run service.yml -R ca-x/yunn-plugins-releases --ref main -f tag="$tag" -f revision="$revision" -f mode=check
```

命令只提交任务，不等待运行结果。仅对尚未发布的新标签，在 `check` 成功、两份包和最低 Core 双架构镜像均已核对后，沿用同一 `revision`：

```sh
gh workflow run service.yml -R ca-x/yunn-plugins-releases --ref main -f tag="$tag" -f revision="$revision" -f mode=publish
```

服务流水线本地验证（模拟镜像清单、合成包和临时目录内的一次性测试密钥，不需要线上服务或正式私钥）：

```sh
actionlint
python3 -B -m unittest discover -s .github/ci -p test_service.py -v
node --test .github/scripts/catalog.test.mjs
```

## 原生服务目录（独立签发）

Core ≥ 0.3.45 使用[自动更新的签名目录](services-v2.json)，收录 [LX 正式版](https://github.com/ca-x/yunn-plugins-releases/releases?q=lx-v)。重新导入 JS 并启用后可直接选平台搜索，不再导入歌单。播放需另行批准域名。安装 [MyGo Music](https://github.com/ca-x/yunn-plugins-releases/releases?q=mygo-v) 等插件前，先核对上表的最低 Core 版本。

Core 0.3.45–0.3.51 严格校验 `yunn.services.v1`，条目只能含 `id`、`name`、`slug`、`version`、`digests`。增加 `min_version` 会导致整份目录被拒绝。最低版本只用于发行检查和说明，`browse.lyrics` 和 `lyricSearch` 只在包内清单声明。旧 Core 可刷新目录、安装兼容插件，但会在验包时拒绝不认识的能力。

Core 0.3.44 内置[服务公钥](services.pub)与首份[签名目录](services.json)。修订 1 收录 [LX 1.1.0](https://github.com/ca-x/yunn-plugins-releases/releases/tag/lx-v1.1.0)（Linux x86_64、aarch64），保留 1.0.0 的摘要供重启验包，2027-12-28 00:00 UTC 到期。管理员在官方市场选择「在线音源 → 检查音源插件更新」，确认后再安装。需旗舰版槽位 5001，升级后重新导入并审批来源。包内没有音源。

`services.json` 中的 `signature` 为 Ed25519 十六进制签名，消息是 `payload` 字符串原始 UTF-8 字节，不重排 JSON。公钥以 Core 内置值为准，不在线更换。每次发布提升修订，保留历史条目并追加新版本。过期后停止新安装，已安装包仍会在启动时核验。构建成功不代表获准分发，主题发布流程和密钥均不能授权原生程序。

市场插件发布后，独立签名任务重新下载两个包，核对构建摘要、Release 摘要、源码提交及清单，只更新 `services-v2.json`。各插件按 ID 独立递增版本，目录保留全部历史摘要。`renew` 仅允许以所选插件的最新标签、原提交和相同的两个包续期，不构建、不追加版本。失败后重试失败任务，禁止移动标签或覆盖正式包。签名使用限 main 分支的 `service-signing` 环境，构建任务无法读取签名密钥，签名任务不执行包内代码。管理员仍需确认安装。

归档旧版前，先核对当前市场、Core 内置及独立目录各自提供的版本、最新自托管模板、代理测速校验文件，以及音效 `dataTag` 和复用的 Worker。保留这些发行包。对其余版本，先备份 Release 元数据、原始附件和摘要，复验后仅移除 Release，不删除或移动 Git 标签，不改写签名历史。
