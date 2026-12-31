# 韵声插件规范：`lyricSearch` v1

适用：Core ≥ 0.3.54，V2 原生服务插件，Linux x86_64 / aarch64。`protocol: 2` 是服务宿主协议，`lyricSearch.version: 1` 单独标记歌词契约，插件发行版本另计。

| 场景 | 能力 | 输入与输出 |
| --- | --- | --- |
| 在线音源给自己的一条播放记录提供歌词 | `browse.lyrics` | `op: lyrics`，使用该来源的记录，返回 `lrc`；不获得曲库搜索权 |
| 对曲名进行跨平台歌词检索 | `lyricSearch` | `op: lyricSearch`，只收文本和时长，返回 `rows`；不创建音源、不提供播放 |
| 保存、更正共享曲库歌词 | 内置 `lyrics.maintain` | 由 Core 复核管理员权限和曲库版本；查询插件没有写权限 |

**一个 v1 歌词包只声明检索能力。** 同一平台可以有两个独立包，两者不共享登录态、域名或开关。安装歌词包不要求在线音源槽位 `5001`。不要根据包名、显示文字或平台列表推断能力。

## 1. 声明和发现

下面是签名前的 `manifest.json`。示例域名仅用于说明，不提供服务。

```json
{
  "id": "org.example.verse",
  "name": "诗行 / Verse",
  "version": "1.0.0",
  "protocol": 2,
  "request": ["ui"],
  "settings": [],
  "lyricSearch": {
    "version": 1,
    "sources": [
      {"key": "archive", "label": ["曲词档案", "Archive"], "hosts": ["lyrics.example.org"]}
    ]
  }
}
```

- `id` 是稳定的点分标识（至少两段，合计 ≤128 字节，每段匹配 `[a-z][a-zA-Z0-9_-]{0,63}`）。`name`、插件 `version` 是 1–160 字节的非空白纯文本。不要使用 `constructor` 或 `prototype` 作为标识段。
- `request` 固定为 `["ui"]`，`settings` 固定为空数组。不得同时声明 `browse`、`editor`、`autoHosts`、播放控制或其他能力。Core 根据清单生成设置，Web 不执行插件代码。原生歌词版本选择页不是新的 worker 能力。
- `sources` 含 1–16 项，按清单顺序显示。`key` 在包内唯一，匹配 `[a-z][a-z0-9_-]{0,31}`；保留 `enabled`、`auto`、`extra`、`lrclib`、`constructor`、`prototype`。改名、翻译或排序时保留 `key`，更换服务商时必须换键。
- `label` 为 `[中文, English]`，每项 1–160 UTF-8 字节，非空白，不含控制符或分隔串 ` / `。`hosts` 含 1–8 个互异的精确小写 ASCII 域名，包含搜索和歌词正文所需域名。禁止通配符、IP、端口、协议、路径及自动域名授权。
- 清单不接受未知字段或未知能力版本。官方市场用签名目录校验目标架构的归档摘要，歌词发行标识保留 `lyrics` / `lyrics-*` 前缀；安装仍须核对真实清单。市场收录需要独立审核，遵循协议不会自动上架。
- 运维自签：把 `worker` 的 SHA-256 小写十六进制写入 `sha256`，对最终清单原始字节做 Ed25519 离线签名。`YUNN_SERVICE_DIR` 指向绝对目录，其下 `<id>/` 放普通文件 `manifest.json`（≤32 KiB）、`manifest.sig`（64 字节原始签名）、`worker`（≤64 MiB）；`YUNN_SERVICE_KEY` 只放十六进制公钥。每个部署目录最多 32 项。重启后加载。**原生程序是受信代码**；验签不是操作系统隔离。只签署审核过的程序，在读取输入前限制系统调用和资源，禁止自行联网、读写曲库或启动其他程序。

### 附加歌词源的原生选择页

`tech.yunn.lyrics` 0.1.0 是无页服务，仍可按原规则验证。**从 0.1.1 起，官方发行包要求 Core ≥ 0.3.70**，桌面和 Android 客户端 ≥ 0.3.66 支持随插件更新的歌词版本选择页。页面只使用宿主给出的候选和选择操作，不获得网络、播放或曲库写入权限。Web 和下述 `lyricSearch` v1 请求、响应均不变。

- 官方归档的 `lyrics/manifest.json` 是源清单，不填 `native`。同目录必须同时包含 `desktop.nshpkg` 和 `android.nshpkg`（各 ≤64 KiB）。两包共用 ID `tech.yunn.lyrics.page`、插件版本、构建号、模块及签发证书，分别绑定宿主 `tech.yunn.desktop` 和 `tech.yunn.android`，扩展 API `1.0`，`capabilities: {}`。目录签名绑定每个架构的完整归档摘要，不能替代 NSH 验签。
- **只有经官方市场验证的包可提供歌词选择页。** Core 按桌面、Android 顺序计算两页原始字节的 SHA-256，独立核对 NSH 签名、宿主和版本。部署者自签 `--lyrics` 只提供无页服务，不允许 `--native`，也不得手动附加页面或 `native` 字段。详见[原生扩展页打包与验签](https://github.com/ca-x/yunn-plugins-releases/blob/main/docs/native-pages.md)。

## 2. 一次调用

Core 为一个来源启动一次 worker，清空环境，工作目录为 `/`。标准输入和输出是 UTF-8 JSON Lines，每帧一个 JSON 值，以 LF 结尾并立即 flush。stdout 不得输出日志。worker 输出每帧（包括转义及换行）不超过 64 KiB。收到请求、按需与宿主交互、返回一帧结果后立即退出，不等待 EOF。

**Core → worker**：

```json
{"op":"lyricSearch","version":1,"source":"archive","title":"示例曲","artist":"示例艺人","seconds":180}
```

`source` 是当前包内的 `key`。`title` 必填非空白，`artist` 未知时为 `""`，各 ≤256 个 Unicode 标量值，无控制符。`seconds` 为非负整数秒，`0` 表示未知。拒绝未知操作、版本和来源。不得要求文件名、路径、设备 ID、Cookie、令牌或音频。仅把检索所需的最少信息发送给用户所选来源，不记录查询、歌词、完整 URL 或请求帧。

**可选 HTTP 交互**：worker 每输出一帧 `http`，必须先读一帧答复再继续。每次调用最多 4 轮，所有请求限于当前来源的 `hosts`，不能借用同包另一来源的域名。

```json
{"http":{"url":"https://lyrics.example.org/search?title=example","options":{"method":"GET","headers":{"Accept":"application/json"}}}}
```

```json
{"statusCode":200,"headers":{},"body":"{\"hits\":[]}"}
```

- 仅 HTTPS 默认端口、公网 IPv4 解析校验并固定地址；URL ≤8192 字节，不带账号、密码或片段。不跟随重定向，不使用环境代理或登录会话。支持 GET（默认）、POST；POST 使用字符串 `body`、JSON `body` 或对象 `form` 之一。只转发 `Accept`、`Content-Type`、`User-Agent`、`Referer`。不得传递凭据或规避平台限制。
- `body` 为 UTF-8 字符串，转义前 ≤256 KiB。校验状态码和正文格式；`null`、超时、意外 EOF 或无法解析代表失败而非无结果。不得把登录页、付费限制、错误页或纯音乐占位符当作歌词。

**worker → Core**：

```json
{"rows":[{"trackName":"示例曲","artistName":"示例艺人","albumName":"示例专辑","duration":180,"syncedLyrics":"[00:01.00]测试行一\n[00:02.00]测试行二"}]}
```

- 成功时退出码为 0，顶层只有 `rows`（0–2 项）；无匹配返回 `{"rows":[]}`。上游故障、授权错误或无效请求非零退出，不能把故障缓存为空命中。不要自动重试或跨源回退。
- 每项必有非空白 `trackName`、`artistName`，可选 `albumName`，各 ≤256 个 Unicode 标量值，无控制符。可选 `duration` 为上游给出的秒数（1–4294967295，可含小数）。未知时省略，不得用查询时长补齐。
- 必须且只能有 `syncedLyrics`（LRC）或 `plainLyrics`（纯文本）之一。非空白，≤65536 UTF-8 字节，同时满足整帧上限。允许 LF、CR、Tab，不含其他控制符、HTML、URL 或脚本。不可返回 `source`、下载地址或其他字段。任一项不合法会拒绝整批，来源名由 Core 从签名清单取得。

## 3. 设置与运行时语义

- Core 启动和市场安装完成后从已验证清单发现所有来源。以 `lyrics.<id>.enabled` 启用包，再用 `lyrics.<id>.<key>` 单独授权来源；两级均默认关闭。`lyrics.lrclib` 仅控制内置歌词检索。部署策略、歌词维护和联网权限始终优先，非管理员在线检索还需允许自动搜索。没有启用的包或没有可供选择的附加来源时，不展示附加选项。
- 授权绑定完整来源键与精确域名集合，不能按列表位置迁移。升级后域名集合不匹配须重新授权。策略条件写入需携带当前 `version`，每次只修改一项。冲突或保存结果未知时先回读。停用撤销在途结果和内存候选，不删除已保存的歌词，也无法撤回已经发出的请求。
- 每个获准使用的附加源在启动或重新激活时后台检测一次，不轮询。当前 Core 用固定公开曲名、不携带个人曲库内容，验证同名结果和至少三行有效文字。检测限时 7 秒，失败只跳过该来源，插件设置可见 `PROBE_FAILED`，重启或重新启用才重新检测。检测与正式查询共用协议，不得缓存特制的检测答复。内置 LRCLIB 不参加插件启动检测。
- 当前 Core 最多并行 4 个歌词 worker，普通查询每源 3 秒，手动合并窗口最多 7 秒。及时返回已有结果，允许宿主取消进程。手动版本按匹配程度排序、规范化换行并去重，最多 12 个。自动模式先使用本地或曲目原来源歌词，再查已选 LRCLIB，无可靠匹配才查附加源。缺少时长、歌名或艺人不符、已知专辑冲突、时长差超过 3 秒或最佳结果有歧义时不自动采用。选择本次版本不代表保存。

## 4. 发布前核对

1. 离线模拟：零结果、未知时长、LRC 与纯文本、重复项、超限、非零退出、错误响应和取消；坏包或坏行不能影响别的来源。
2. 临时目录验签：换域名、更新、停用、失效与重启，确认旧授权不会放行新域名，未授权不联网。用两个包的同名 `key` 验证隔离。
3. 单独在获准环境跑一次真实宿主链路：用可合法检索的测试曲目验证能搜到且能取到有效正文。只记录来源、状态、条数和耗时，不把正文或凭据放进测试、日志或发布包。
4. 不兼容字段或语义必须升级能力版本并声明最低 Core 版本；旧宿主不会自动降级为在线音源。
