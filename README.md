# C0BRC · c0-video-remote

C0BRC（CardputerZero Bluetooth Remote Control）是 CardputerZero 专用的蓝牙视频遥控器。
它把自己模拟成 **BLE HID 键盘 + 媒体控制器**，
直接连 iPhone 或 iPad，主机端不需要安装 App。你可以在 c0 上用屏幕下的数字键**手动选择**
正在使用的视频平台，再按固定的实体键发送对应平台的 HID 快捷键。

> **不会自动识别手机前台 App。** iOS/iPadOS 不向普通蓝牙 HID 外设开放当前 App 信息，
> 所以这里采用手动平台配置；这也是 Flipper Zero 一类遥控器的做法。

> 包名仍是 `c0-video-remote`；蓝牙广播名仍是 `C0 Video Remote`，因此已有配对的
> iPhone/iPad 不需要重新配对。只有 APPLaunch 和界面上的显示名改成了 **C0BRC**。

| 抖音配置 | B站配置 | YouTube 配置 | 首次配对 |
|---|---|---|---|
| ![抖音](screenshots/01-douyin.png) | ![B站](screenshots/02-bilibili.png) | ![YouTube](screenshots/03-youtube.png) | ![配对](screenshots/04-pairing.png) |

## 按键

屏幕下方五格和物理键 **4、5、6、7、8** 对齐：

| 数字键 | 作用 |
|---|---|
| `4` | 选择抖音配置（红色） |
| `5` | 选择 B站配置（蓝色） |
| `6` | 选择 YouTube 配置（红色） |
| `7` | 选择通用媒体配置（紫色） |
| `8` | 打开蓝牙连接 / 配对页 |

在主界面：

| 实体键 | 动作 |
|---|---|
| `F` 或方向键 `↑` | 对应平台配置的“前一个”（抖音是上一条；B站、YouTube 是快退） |
| `X` 或方向键 `↓` | 对应平台配置的“后一个”（抖音是下一条；B站、YouTube 是快进） |
| `Space` 或 `Enter` | 播放 / 暂停 |
| `L` | 点赞（没有稳定快捷键的平台会明确显示“不支持”，不会发出随机按键） |
| `B` | 收藏（同上） |
| `A` | 减速（降低一档播放倍速；按当前平台的映射发送） |
| `S` | 加速（提高一档播放倍速；按当前平台的映射发送） |
| 短按 `Esc` | 连接页返回到当前平台；主界面无动作 |
| 长按 `Esc` 1.8 秒 | 退出应用并回到 APPLaunch；长按期间顶部会显示倒计时 |

连接页：`Enter` 开启/重新开启 3 分钟配对窗口；`R` 在蓝牙初始化失败后重试；
`4–7` 直接回到对应平台。配对成功并收到 HID 订阅后会自动返回主界面。

## 默认映射

下面每格写的是**实际通过 BLE 发出的 HID 键**，不是 c0 上的实体键。

| c0 实体键（动作） | 抖音 | B站 | YouTube | 通用 |
|---|---|---|---|---|
| `F`（前一个） | `↑` 上一条 | `←` 后退 5 秒 | `J` 后退 10 秒 | Consumer `Previous` |
| `Space`（播放/暂停） | `Space` | `Space` | `Space` | Consumer `Play/Pause` |
| `X`（后一个） | `↓` 下一条 | `→` 快进 5 秒 | `L` 快进 10 秒 | Consumer `Next` |
| `L`（点赞） | `Z` | — 不支持 | — 不支持 | — 不支持 |
| `B`（收藏） | `C` | — 不支持 | — 不支持 | — 不支持 |
| `A`（减速） | — 不支持 | `Shift+←` | `Shift+,` | — 不支持 |
| `S`（加速） | — 不支持 | `Shift+→` | `Shift+.` | — 不支持 |

### 这些映射的依据与边界

- **抖音**：iPad 外接键盘的 `↑/↓` 切换视频、`Space` 暂停、`Z` 点赞、`C` 收藏，来自社区实测汇总
  （例如 [抖音蓝牙遥控项目](https://github.com/richardrren/douyin-bluetooth-remote) 的键盘使用帖）。
  不同历史版本曾有其他收藏快捷键说法，所以把收藏键做成了可覆盖配置。
- **B站**：iPad HD 的外接键盘说明支持 `Space` 暂停/播放、左右键快退快进 5 秒、上下键音量。
  2026-12-25 真机测试反馈：B站 iPad 的按键行为与抖音完全不同。`Q` 点赞、`E` 收藏只是 B站
  桌面/web 端的快捷键，不能假定 iPad App 支持；v0.2.0 已把这两项默认禁用（界面显示“不支持”），
  不再向 B站 iPad 发送 `Q/E`。`Shift+←/→` 是桌面版倍速快捷键，当前作为可覆盖默认值，**仍需按你的
  iPad App 版本实测**。
- **YouTube**：官方 App 的 iPad 键盘播放快捷键包含 `Space` 播放/暂停、`J/L` 前后跳 10 秒。
  没找到可靠的视频“点赞/收藏”快捷键；桌面网页版的 `Shift+P/N` 上一条/下一条在 iPad App 里
  也不保证可用，故未作为默认值。`Shift+,` / `Shift+.`（即 `<` / `>`）是 YouTube 官方文档的
  减速/加速快捷键，已作为 `A` / `S` 的默认映射；iPad App 上是否同样生效需实测。
  YouTube 的按键行为本轮尚未在真机上验收。
- **通用**：只使用标准 HID Consumer Control（上一首 / 播放暂停 / 下一首），适合支持系统媒体键的播放器。
  它不代表能切换任意视频 App 的视频。
- **抖音倍速**：没有找到可靠的 iPad 外接键盘倍速快捷键，所以 `A/S` 默认显示“不支持”；
  如你测出了某个组合键，可写入 `profiles.json` 的 `speed_down` / `speed_up`。

快捷键会随 App 版本和地区变化。应用界面右上角会显示实际发出的 HID 键；按 `L` / `B` 时如果该平台
不支持，会显示本地提示而不会发送任何键。默认“不支持”的动作不会被伪造为成功。

界面上每个动作磁贴左上角是 **c0 的实体键**，右上角带 `→` 的才是 **通过 BLE 发给 iPad 的快捷键**。
另外，如果某个动作发出的是单个字母、而该字母不是 c0 的动作键（例如抖音的 `Z` 点赞、`C` 收藏），
`v0.2.0` 也允许直接在 c0 上按那个字母触发同一动作；实体动作键始终优先。

## 安装

把整个 `c0-video-remote` 目录（至少包含 `dist/` 下的 `.deb`）传到 c0 后安装
（Architecture: all，无交叉编译产物）：

```bash
sudo apt install --no-install-recommends ./c0-video-remote_0.2.2_all.deb
systemctl --user restart APPLaunch
```

想要更跟手的响应，安装后再执行一次（只需做一次；BlueZ 升级后可能重置）：

```bash
sudo setcap cap_net_admin,cap_net_raw+ep /usr/bin/hcitool
```

然后在 APPLaunch 里打开「C0BRC」。`.deb` 会安装：

| 路径 | 内容 |
|---|---|
| `/usr/share/APPLaunch/bin/c0-video-remote` | 前台启动器（退出后恢复 APPLaunch） |
| `/usr/share/APPLaunch/share/c0-video-remote/` | Python 源码和版本 |
| `/usr/share/APPLaunch/applications/c0-video-remote.desktop` | APPLaunch 菜单项 |
| `/usr/share/APPLaunch/share/images/c0-video-remote*.png` | 100/80/256 图标 |
| `/usr/share/doc/c0-video-remote/` | 说明、许可证和第三方声明 |

运行时依赖：`python3`、`python3-pil`、`python3-dbus`、`python3-gi`、`bluez`、`fonts-noto-cjk`。
不需要 root、不需要常驻服务、不访问网络；配对由 BlueZ 保存，不写系统蓝牙配置目录。

### 低延迟优化（v0.2.2）

iPad 是 BLE Central，连接间隔由它决定；不请求时通常是 30–50ms。应用在每次 HID 通道就绪后，
会于后台调用 BlueZ 自带的 `hcitool lecup`，请求 **15ms 间隔、latency 0、6 秒超时**。
实测 iPad 接受该请求，HCI 日志确认间隔降为 15ms；c0 的按键保持/释放间隔也从 40/30ms
降到 22/18ms，输入轮询从 30ms 降到 15ms。

- 没有给 `hcitool` 上述文件能力时，应用照常工作，只是保持默认间隔，日志会提示执行 setcap。
- 如想临时关闭低延迟请求：`C0BRC_BT_TUNE=0`。
- 若打开「设置 → 辅助功能 → 键盘与输入 → 全键盘控制」，方向键会被系统拿去移动焦点，
  在抖音里可能表现为翻错页或卡在过渡页；使用本应用时请关闭它。

## 首次配对与连接

1. 确认 c0 系统蓝牙已开启；打开「C0BRC」。
2. 首次启动且没有已配对设备时，应用会自动打开连接页并进入 3 分钟配对窗口。
   如果错过窗口，按 `8` 到连接页，再按 `Enter`；或再次按 `8`（未连接且未在配对时）。
3. 在 iPhone / iPad 打开 **设置 → 蓝牙**，选择 **C0 Video Remote**。
4. 手机和 c0 会显示六位配对码；c0 自动确认，只需在手机上点“配对/确认”。
5. 状态变成 **已连接** 后回到主界面，按 `4–7` 选当前视频 App，再按实体动作键。

说明：

- 配对页显示设备名 `C0 Video Remote`、配对码和倒计时；状态来自 BlueZ 的 `Device1` / HID 通知订阅。
- 应用必须在前台；退出（长按 Esc 1.8 秒）或崩溃时会撤销 GATT 应用并断开本次新建的 HID 主机。
  配对关系仍留在 BlueZ 中，下次打开可直接重连。
- **按单台主机设计**：换手机/平板前，先在旧设备蓝牙设置中“忽略此设备”再重新配对。
  当前版本未做多主机切换 UI。
- 如果连接后按键无反应：检查右上角是否显示“已连接”，并确认手机蓝牙设置里该设备已连接；
  必要时重启应用（长按 Esc，再重新打开）。日志在 `/tmp/c0-video-remote.log`。

## 自定义快捷键（可选）

在 c0 上创建 `~/.config/c0-video-remote/profiles.json`（UTF-8 JSON）。只写需要覆盖的动作，
其余沿用内置映射；改完重启应用即可（不改 `.deb`）。

```json
{
  "douyin": {"favorite": "S"},
  "bilibili": {"speed_up": "SHIFT+RIGHT", "speed_down": "SHIFT+LEFT"},
  "youtube": {"like": "NONE", "favorite": "NONE"}
}
```

支持的动作名：`previous`、`next`、`play_pause`、`like`、`favorite`、`speed_down`、`speed_up`。
支持的值为：

- 字母/数字键：`A`–`Z`、`0`–`9`；命名键：`UP`、`DOWN`、`LEFT`、`RIGHT`、`SPACE`、`ENTER`、
  `TAB`、`ESC`、`BACKSPACE`、`HOME`、`END`、`PAGEUP`、`PAGEDOWN`、`DELETE`、`INSERT` 等（完整表见
  `src/hid.py` 的 `KEY_USAGES`）。
- 组合键：`SHIFT+N`、`CTRL+ALT+DELETE`、`CMD+Q` 等；`CMD` 等同左 GUI 修饰位。
  标点也可以直接写：`SHIFT+.`、`SHIFT+,`、`SHIFT+LEFT`、`SHIFT+RIGHT`。
- Consumer Control：`PLAY_PAUSE`、`CONSUMER_PREV`、`CONSUMER_NEXT`、`CONSUMER_VOLUME_UP`、
  `CONSUMER_VOLUME_DOWN`、`CONSUMER_MUTE`。
- `NONE` 或 `null`：禁用该动作，界面会显示“不支持”。

未知平台/动作、无效键名会写入日志并忽略该条；配置文件读不了时使用默认映射。
上次选择的平台保存在 `~/.config/c0-video-remote/settings.json`；成功连接过的
HID 主机地址记在 `hosts.json`，用来判断首次启动是否需要自动打开配对窗口。

## 开发与验证

这个目录可在 Windows/Linux 上用普通 Python 开发，不依赖设备：

```bash
python -m unittest discover -s tests -v       # HID/配置/UI 纯逻辑测试
python tools/make_icon.py                     # assets/images/icon*.png
python tools/render_previews.py               # screenshots/*.png（320×170）
python build_deb.py                           # dist/c0-video-remote_0.2.2_all.deb
python tools/check_package.py dist/c0-video-remote_0.2.2_all.deb
```

`app-builder.json` 的 `store` 段已填写上架文案、分类、作者和分享码 `C0RC`，公开源码仓库为
<https://github.com/BrathonBai/C0BRC>。v0.2.1 已通过开发者中心的自动检查并提交审核；
v0.2.2 的低延迟修复需要重新提交商店包后才会上架。

代码结构：

| 文件 | 职责 |
|---|---|
| `src/hid.py` | HID 报告描述符、键名解析、键盘/Consumer 报告负载 |
| `src/model.py` | 默认平台映射、覆盖加载、按键状态机、配对/连接 UI 状态 |
| `src/ui.py` | 320×170 界面（Pillow 矢量绘制） |
| `src/device.py` | c0 framebuffer/evdev/字体 |
| `src/ble_hid.py` | BlueZ D-Bus GATT 外设、LE 广播、DisplayYesNo 配对代理、报告发送 |
| `src/bt_tune.py` | 连接建立后请求 15ms 低延迟 BLE 参数（hcitool lecup） |
| `src/app.py` | 主循环、实体键、Esc 长按退出、BLE 重连/重试 |

`src/ble_hid.py` 的 GATT/D-Bus 结构参考了商店中已工作的 CPZ Cat 与 Pocket Keyboard
（见 [NOTICE](NOTICE) 和 `third_party/`）。

### 真机验证记录（2026-12-25）

- v0.2.2：HCI 日志确认 `hcitool lecup` 请求后 iPad 接受 **Connection interval 15.00ms、
  latency 0、supervision timeout 6000ms**；应用日志确认自动发送了该请求。按键保持/间隔
  由 40/30ms 调到 22/18ms，输入轮询由 30ms 调到 15ms。另经用户确认，开启 iPad 的
  「全键盘控制」时抖音方向键会跳错页或卡在过渡页，关闭后恢复正常翻页。
- v0.2.1 把 App 显示名、界面标题和 APPLaunch 菜单改为 **C0BRC**；包名、配置目录和蓝牙广播名
  保持不变，升级后 iPad 自动重连，无需重新配对。
- c0（Debian 13，BlueZ 5.82）上安装 v0.1.0，应用成功启动；BlueZ 日志确认
  DisplayYesNo agent、HID GATT（0x1812）和 LE 广播注册成功。
- 使用 c0 的实体键盘路径注入测试键，验证了平台切换、未连接提示、配对页与开始配对、
  长按 Esc 退出，以及退出后 APPLaunch 恢复。测试用的虚拟键盘服务不属于交付包。
- **iPhone/iPad 侧实测**：与 `Brathon的iPad` 成功配对，手机/CDR 侧自动确认六位配对码，
  键盘和媒体两个 HID 报告通道都开始通知；日志确认 `X` 等键成功发送。设备地址与名称保存在
  c0 的 `hosts.json`。
- **B站仍未验收**：用户反馈 B站 iPad 的按键逻辑与抖音不同；因此 v0.2.0 已撤掉未经证实的
  `Q/E` 默认映射。B站的倍速快捷键、YouTube iPad 倍速键，以及 B站“上一条/下一条”是否能用键盘
  实现，仍需进一步实测（可分析对应 IPA 或由用户操作录屏确认）。

## 许可

本项目代码 MIT；第三方部分及其许可证见 [NOTICE](NOTICE) 与 `third_party/`。
