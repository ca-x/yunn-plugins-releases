# 服务原生扩展页：打包与验签

`netease-v0.2.3`、`lx-v1.2.3`、`mygo-v0.1.2`、`musicnest-v0.1.1`、`radio-v0.2.1` 起要求 **Core ≥ 0.3.69** 和双页。每个标签对应私仓不可移动的提交，版本与 `services/<slug>/{Cargo.toml,manifest.json}` 一致。`lyrics` 无原生页。MusicNest 仍只发布未绑定域名的模板，不签入市场目录。

## 离线构建（不需要任何私钥）

在本公开仓根目录，使用 Rust 1.100.0、已缓存的锁定依赖。私仓是同级的 `../yunn-plugins`。不要把正式密钥放入本机环境、源码目录、Cargo 或插件测试。

```sh
work=$(mktemp -d)
export CARGO_TARGET_DIR="$work/target"
manifest=.github/ci/native-pages/Cargo.toml
services=../yunn-plugins/services
cargo +1.100.0 build --offline --locked --manifest-path "$manifest"
tool="$CARGO_TARGET_DIR/debug/native-pages"
"$tool" dev "$services" "$work/pages"         # 末尾加一个 slug 可只编一个插件
"$tool" verify radio 0.2.1 "$work/pages/radio" "$work/pages/pages.pub"
```

`dev` 每次生成临时开发根，所有请求的页验证通过后才把目录改名为指定输出（新目录或空目录）。仅输出 `pages.pub`（Base64 公钥）及 `<slug>/{desktop,android}.nshpkg`。私钥不落盘。重跑用新目录；即使输入没变，新证书和签名也会改变包摘要。开发包只供显式注入测试公钥的验证环境使用；正式 Core 和客户端不会接受它，**不要替换正式公钥**。

- 输入只有 `services/<slug>/manifest.json` 和 `services/<slug>/native/Page.tsx`。`nsh_bundler::compile_module` 编译单文件；需要默认导出，限宿主模块，不解析本地文件、动态导入或执行页面。`compile SERVICES SLUG VERSION PAGE.js` 只写新文件。
- `id = tech.yunn.<slug>.page`，版本精确等于清单的 `X.Y.Z`。每段为 0–99999 的规范十进制；`build = (X × 100000 + Y) × 100000 + Z + 1`，两个宿主一致。修复必须升版本，不能复用同版本旧包或从头签一份替换它。
- 用 `nsh-package` 制包并校验证书、签名、文件表、宿主 `tech.yunn.desktop` / `tech.yunn.android`、API `1.0`、空权限 `{}`。只允许同一份 JS 源码、同一受限证书；不带字节码、资源、映射或额外运行时要求。每包 ≤ 64 KiB，解压前检查声明的原始总长 ≤ 256 KiB。

## 部署者离线签署

先从可信发布记录核对 `SHA256SUMS`、`REVISION`、架构和许可。用本仓可信工具的 `verify SLUG VERSION DIR` **不加第四个公钥参数**，核对发行包内的两个正式原生页；另核对 `pack.mjs` 的 SHA-256 与本仓对应版本的 [PACK_SHA256](../.github/ci/service.py)。勿把部署者私钥交给未审查的打包脚本。以下分别在已核对的解压目录中执行（Node ≥ 22，`$tool` 是上面编译的绝对路径）：

```sh
"$tool" verify radio 0.2.1 ./radio
node pack.mjs ./worker "$HOME/yunn-service.pem" ./signed --radio --native ./radio

"$tool" verify musicnest 0.1.1 ./musicnest
node pack.mjs ./worker "$HOME/yunn-service.pem" ./signed --musicnest library.example.org --native ./musicnest
```

MusicNest 须改为唯一授权的自托管 HTTPS 域名。其他选择为 `--netease`、`--mygo`，LX 不加选择参数。把 `--native <页包目录>` 放到最后；不传则只签旧式服务包，不扫描同名文件。传入时必须配齐两页。`pack.mjs` 在读部署者 PEM 前只做格式和匹配检查，**不能代替 NSH 验签**。它对实际复制的原始字节按固定顺序计算小写十六进制 SHA-256，把 `native: [桌面摘要, Android 摘要]` 和 `sha256`（worker）一起写进 `manifest.json` 并用部署者 Ed25519 生成 `manifest.sig`。两页、清单、签名、worker 和许可在 `signed/tech.yunn.<slug>/` 同级。使用仓库外权限 0600 的部署者私钥；它不是 NSH 根，不能授权改过的页。

## CI 与恢复

沿用 [service.yml](../.github/workflows/service.yml) 的 `main` 手动入口、`tag`、完整 `revision`、`mode` 和串行锁。仅受信任维护者可改工作流和工具；限制 `service-signing` 只允许受保护 `main`，建议配置人工批准。**无需新增 secret**。

1. `check`：公开仓按 `Cargo.lock` 先构建不含编译器的签名/验包工具。`source-read` 下另一个作业在取私仓前构建编译器，校验提交、编译并用一次性根预签；只对摘要已审查的 `pack.mjs` 用临时部署者密钥做回归。默认由两个独立 Linux 作业跑 worker 测试和构建。合包后验签并逐字节比较架构间的清单和双页。没有正式密钥、Release 或目录更新。公开工作流产物含编译后的代码，不要在页面中放秘密。
2. 同输入 `publish`：先核对公开标签严格递增，重新构建。`sign-pages` 不 checkout，不运行 Cargo 或 JS；只下载经公开构建摘要固定的工具和经编译作业摘要固定的 `page.js`。仅在直接调用工具 `sign` 的步骤注入 `service-signing` 环境的 `NATIVE_PAGES_SIGNING_KEY`。它与 [pages.pub](../pages.pub) 匹配，签发只能用于当前页面 ID 的 600 秒子证书。子私钥只存在于内存中。
3. `assemble`、`publish`、`catalog` 分别验包，不运行包内代码。市场归档用 `<slug>/desktop.nshpkg`、`<slug>/android.nshpkg`，**源清单不填 `native`**；目录签名覆盖两个完整 `.tar.gz` 的摘要，不能代替内层 NSH 验签。可先下载正式 Release 做本地安装测试。带页面的市场插件由 `core-ready` 独立确认最低版本 Core 的两种 Linux 镜像均已公开；失败仅保留 Release，不改市场。仅原有目录签发步骤使用 `SERVICES_SIGNING_KEY`。目录格式和 Latest 不变；MusicNest 不走目录。
4. 出错停止，不覆盖公开标签、Release 或附件。已发布但目录步骤失败时核对原始附件、提交与工作流摘要后重试失败任务，不重签页面。`renew` 只重新验证并续期市场最新已登记的同版本原包，不编译私仓、不签页面，历史无页版本按原规则验。若调整 `pack.mjs`，审查后在公开策略中按适用版本固定新摘要，保留需要续期的旧摘要约束。

### 仅改原生界面时复用旧 Worker（可选，默认关闭）

`reuse_worker` 留空即正常测试、构建两架构，**首批五个原生版本均留空**。后续只有 `netease`、`lx`、`mygo`、`radio` 已有正式原生发行且进入签名目录后才可选用。MusicNest 无市场签名记录，`lyrics` 无原生页，`renew` 只认原包，均不支持复用。

1. 人工确认 Worker 源码、依赖和运行要求无需更新，正常升**唯一的插件版本**并指定新私仓标签和提交。CI 不推断源码是否只改了 UI，复用时不会运行旧 Worker 或构建和测试新 Worker。
2. 从选定旧版成功发布的 `catalog` 作业 `Verify both release packages` 日志复制 `reuse_worker=` 后的值，核对两个 `worker` 的 SHA-256（不是归档的 `SHA256SUMS`）。对 `check`、`publish` 使用完全相同的输入：`X.Y.Z:x86_64=<64位小写十六进制>,aarch64=<64位小写十六进制>`，不带 `v`、空格、URL 或 `latest`。旧版本必须小于新版本。发布说明记录该来源和摘要。
3. 仅公开 `resolve` 作业按需拉取旧包。先用本次公开提交的 `services.pub` 验证未过期的 `services-v2.json`，按同一 ID、slug 和旧版本唯一匹配。只从 `ca-x/yunn-plugins-releases` 对应标签下载两份固定名称的 Linux 归档，解压前校对签名目录摘要。再验两架构的 ELF、Worker 摘要、旧版双页正式签名、清单、`REVISION` 和打包器；只传递 Worker 字节与清单契约摘要，不沿用旧页或旧清单。
4. 两架构分别按新提交打包。新旧清单只忽略顶层 `version`、JSON 对象键序和格式；连展示文案也必须相同。打包、合包、发布和目录签发前均复核契约和各自的 Worker 摘要。新版本仍编译、签署双页并发布完整归档，目录签名覆盖新归档。**任何失败均停止**；若确需重建，先排查原因，再清空选项重新发起 `check`，不会自动回退。

## 回归与工具许可

在仓根沿用上述变量，以下均不需要线上服务。复用测试使用临时 Ed25519 公钥、OpenSSL 验签和合成归档，模拟下载与原生验包器，不访问发行源：

```sh
cargo +1.100.0 test --manifest-path "$manifest" --offline --locked
cargo +1.100.0 test --manifest-path "$manifest" --offline --locked --no-default-features
python3 -B -m unittest discover -s .github/ci -p test_service.py -v
node --test .github/scripts/catalog.test.mjs
export PACK_SHA256=$(cd .github/ci && python3 -B -c 'import service; print(service.PACK_SHA256)')
for slug in netease lx mygo musicnest radio; do
  node .github/scripts/check-operator.mjs "$services" "$slug" "$work/pages/$slug"
done
actionlint
```

工具依赖不进入 worker：`nsh-bundler`、`nsh-package` 0.12.0（Apache-2.0），`oxc` 0.153.0（MIT），`ed25519-dalek` 3（BSD-3-Clause），`anyhow`、`base64`、`hex`、`serde_json`、`tempfile`、`zeroize`（MIT 或 Apache-2.0）。确切版本见 [Cargo.lock](../.github/ci/native-pages/Cargo.lock)。CI 的 checkout、upload-artifact、download-artifact 使用固定提交（MIT）。
