# 韵声插件市场 · Yunn Plugins

[下载最新签名目录](https://github.com/ca-x/yunn-plugins-releases/releases/latest/download/catalog.json) · [所有版本](https://github.com/ca-x/yunn-plugins-releases/releases) · [公钥](catalog.pub) · [校验和](SHA256SUMS)

当前 **v1.0.0** · 目录修订 **1** · 截止 **2027-12-31 00:00 UTC**。8 套播放器外观，共 16 份 v1 只读插件，均随产品包含。主题只声明配色和排版，布局只读播放状态，无第三方 JS、原生动态库或服务器可执行程序。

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
