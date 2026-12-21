# 骆驼投屏 (Camel Cast)

一个轻量、低延迟、**打开即自动连接**的局域网投屏应用，包含 **Windows 电脑服务器端** 和 **安卓应用端（兼容手机、平板、安卓电视）**。

## 核心特性

- **开箱即用 · 自动发现与自动连接**
  - 电脑服务器端启动后，**自动开启等待连接**，无需手动点击“开始投屏”。
  - 安卓客户端和电脑处于同一局域网 / Wi-Fi 时，打开安卓应用即**自动搜索并连接电脑**，连上后自动开始投屏。
- **局域网自动检测升级（OTA）**
  - 当前安卓客户端版本：`v1.1`（`version.json` 管理）。
  - 电脑端内置 HTTP 升级服务（端口 `19823`），安卓端连接时自动比对 `android_client\version.json`；发现新版本后弹窗提示，点击「立即升级」自动下载并拉起安装。
- **实时真实鼠标指针**
  - 无论在镜像主屏还是副屏扩展模式下，画面均会实时叠加电脑真实鼠标位置，支持多屏及 DPI 缩放。
- **手指缩放与拖动查看**
  - 安卓端支持双指捏合放大/缩小（`1.0×`–`5.0×`）、放大后单指拖动查看细节、双击快速切换 `1.0×`/`2.5×`。
- **实时画面 + 电脑声音同步传输**
  - 单屏电脑默认投射主屏实时画面，并通过 **WASAPI 回环** 同步传输电脑系统声音（浏览器视频、音乐、游戏声音等）。
- **副屏扩展模式（把安卓端当作第二块显示器）**
  - 电脑端可一键切换 **镜像模式（主屏）** / **副屏扩展模式（第 2 块屏幕）**。
  - 安卓端轻触屏幕（或电视遥控器按 OK/菜单键）也可远程一键切换主屏/副屏、开关声音、切换画面比例。
- **零依赖离线 APK**
  - 已内置编译并签名好的安装包：`android_client\CamelCast.apk`（支持 Android 7.0+）。

---

## 快速使用

### 1. 启动电脑服务器端
双击根目录下的：
```text
启动骆驼投屏服务端.bat
```
或者命令行运行：
```bash
python pc_server\server_app.py
```
> 首次启动如果系统弹出防火墙提示，请勾选“专用网络”并点击**允许访问**；也可以点击界面上的 **「一键放行防火墙」** 按钮（需要管理员权限）。

### 2. 安装并打开安卓应用
将 `android_client\CamelCast.apk` 安装到安卓手机、平板或安卓电视上。
（如果电脑已通过 USB 连接设备并开启调试，也可直接执行：`adb install -r android_client\CamelCast.apk`）

打开 **骆驼投屏** 安卓应用，只要与电脑在同一个局域网，几秒内即会**自动连接并显示电脑实时画面与声音**！

> 若路由器开启了 AP 隔离导致自动发现失败，可在安卓端点击 **「手动输入电脑 IP」**，输入电脑服务器端顶部显示的局域网 IP 即可连接。

---

## 副屏扩展模式说明

- **如果电脑已连接 2 块及以上显示器**（物理副屏或已安装的虚拟显示器）：
  直接选择 **「副屏扩展模式（将安卓端作为第二块显示器）」**，安卓端会立即显示第 2 块屏幕内容，把电脑窗口拖到副屏即可。
- **如果电脑只有 1 块显示器**：
  系统默认使用镜像主屏模式。若希望在单屏电脑上虚拟出第二块显示器：
  1. 安装开源免费的 Windows 虚拟显示器驱动（如 **Virtual Display Driver / IddSampleDriver**）。
  2. 在「骆驼投屏」电脑端点击 **「系统显示设置」**，选择 **「扩展这些显示器」**。
  3. 回到「骆驼投屏」点击 **「重新检测显示器」**，切换为 **「副屏扩展模式」** 即可。

---

## 目录结构

```text
├── pc_server/
│   ├── protocol.py         # 局域网发现与音视频封包协议
│   ├── capture.py          # 高速屏幕采集、真实鼠标叠加与 JPEG 编码
│   ├── audio_capture.py    # Windows WASAPI 回环系统声音采集
│   ├── update_server.py    # HTTP 版本检测与 APK 自动升级服务 (端口 19823)
│   ├── virtual_display.py  # 多显示器/虚拟副屏检测与系统助手
│   ├── server_core.py      # UDP 自动发现 + TCP 画面/控制/音频 + HTTP 升级服务
│   ├── server_app.py       # 电脑端桌面 GUI（支持 --headless）
│   └── requirements.txt    # Python 依赖清单
├── android_client/
│   ├── version.json        # 安卓端版本号与更新日志（打包脚本自动同步）
│   ├── AndroidManifest.xml
│   ├── res/                # 图标与界面资源
│   ├── src/com/camelcast/client/
│   │   ├── Protocol.java
│   │   ├── DiscoveryClient.java
│   │   ├── CastClient.java
│   │   ├── ApkFileProvider.java
│   │   ├── ApkUpdater.java
│   │   ├── VideoView.java  # 支持双指缩放、拖动与双击放大
│   │   └── MainActivity.java
│   ├── build_apk.ps1       # 一键离线打包签名脚本
│   └── CamelCast.apk       # 已打包签名的安卓安装包
├── 启动骆驼投屏服务端.bat
├── verify_server.py        # 端到端协议与流媒体自检脚本
└── README.md
```

## 发布新版本安卓客户端
1. 修改 `android_client\version.json`，将 `version_code` 加 1，更新 `version_name` 和 `changelog`。
2. 运行打包脚本（自动同步版本号到 Manifest 并使用固定签名密钥打包）：
```powershell
powershell -ExecutionPolicy Bypass -File "android_client\build_apk.ps1"
```
3. 重启（或保持运行）电脑端，安卓客户端连接后即会自动提示升级并下载最新 APK。
