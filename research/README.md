# B站 iPad 键盘行为分析资料

用于核对《哔哩哔哩 HD》iPad 版到底注册了哪些外接键盘快捷键（播放、倍速、
上一/下一个视频、点赞、收藏）。

可以把导出的 IPA 放在本目录，例如：

- `bilibili-hd.ipa`（解密后的 `.app` / `.ipa` 最好；导出的未加密 Payload 目录也可）
- 一个 `version.txt`，写明 B站版本号（App 设置 → 关于）和 iPadOS 版本

注意：直接从 App Store 用 iMazing 等工具下载的 IPA 通常带 FairPlay 加密，
可读取 `Info.plist`/资源，但无法直接静态反汇编 UIKit 快捷键代码；越狱设备或
TrollStore/TrollFools、frida-ios-dump 一类工具导出的解密 IPA 才能完整分析。
如果只有加密 IPA，也可以先放进来，我会先确认哪些部分可读。

这个目录只是分析资料，不会被打进 `.deb` 安装包。
