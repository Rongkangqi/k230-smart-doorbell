# 门前 · K230 智能门铃

面向 **东山派 DshanPI AIMaix · K230 LPDDR4 · GC2093** 的常供电智能门铃。K230 负责采集、识别、按铃和离线录像。电脑运行家庭网关，手机用同一局域网的浏览器查看和对讲。运行时无需外部 AI API。

[下载 eMMC 镜像](https://github.com/Rongkangqi/k230-smart-doorbell/releases/tag/v0.2.0) · [架构与 API](docs/architecture.md) · [安装与故障处理](docs/operations.md) · [算法与标定](docs/models.md) · [验证记录](docs/verification.md)

> **v0.2.0 是单户局域网试用版。** 已内置 K230 包裹专用模型，支持从 v0.1.0 原地升级。 默认单摄 640×360，目标 10 fps。项目包含端侧、网关、中文 Web 控制台、镜像构建和回归测试。尚未完成量产验证。请在可信内网使用，禁止端口映射到公网。刷入完整镜像会覆盖原有 eMMC 系统和资料。

![门前控制台登录页](docs/console-login.png)

## 已在使用 v0.1.0

已经配对过的 AIMaix 可以通过 USB 更新应用与模型。保留原有配对、设置和录像，**不需要重刷 eMMC**。先备份 .state，关掉占用该串口的终端，保持串口线和 USB 数据线连接，确认串口处于本机 Linux 命令行。在原工程根目录执行以下命令，端口号以设备管理器为准。

```powershell
.\tools\stop.ps1
git pull --ff-only
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pyserial==3.5
.\.venv\Scripts\python.exe -m tools.upgrade --port COM9
.\tools\start.ps1
```

升级工具检查板型应用、配对指纹和传输哈希，先放到临时目录，再停服务切换。运行中请勿拔线。启动检查失败会尝试恢复旧应用，意外断电处理见[运维说明](docs/operations.md)。完成后刷新控制台。新设备请从「第一次部署」开始。

## 包裹功能速查

- 打开「设置 → 包裹与隐私区域」，在实时画面上拖出覆盖门垫的矩形。检测框的底边中心应落在区域内。旧版自定义 YOLO 路径与内置模型格式不同，勿将下载的模型放到数据目录。
- 设置保存后，状态卡显示 K230 专用模型和单次推理耗时。包裹连续稳定约 5 秒后标记待取，默认 30 分钟提醒，取走后约 7 秒确认。强遮挡、低光和移动会延后判定。
- 点击包裹状态卡查看记录。访客、日期和收藏也可单独筛选。旧版“疑似”记录保留原类别。模型及训练说明见[模型卡](docs/models.md)。
- [38 张真实照片与 100 张合成样本的实机结果](docs/verification.md)来自板上回放。真实照片里 44 个框匹配 37 个，14 张负样本中 1 张误报。仍需按实际安装位置试用，不能据此承诺不同家庭的准确率。

## 能做什么

| 能力 | 实现与边界 |
|---|---|
| 按铃 | IO14 低电平触发、去抖、板上双音铃声、音量、静音、跨午夜免打扰、网页测试。物理和测试事件分开 |
| 本地 AI | YOLOv8n KPU 人形、猫狗，区域持续有人时提醒逗留。默认关闭熟人功能，主动登记后使用本地 KPU 检测和 512 维特征比对 |
| 包裹 | 板端专用模型、可视区域、放下与移除、滞留提醒、跨重启恢复。当前按整片区域记录是否待取，不支持逐个包裹追踪 |
| 预览与对讲 | 手机/电脑 HTTPS 预览、目标框、抓拍、全屏、自动低照提亮、收听、按住说话、低音变声。Windows 安装中文桌面语音后可用三条离线快捷回复。单路半双工，不保存麦克风录音 |
| 录像与归档 | 普通事件约 2 秒、包裹放下和移除最多约 10 秒预录，加 4 秒后录，断网本地保存、重连补传、分类、回放、收藏、删除和帧包下载。安装 FFmpeg 可拖动回放、导出 MP4 |
| 隐私 | 隐私模式释放相机并停用收听，按键仍可响铃。可选单矩形遮挡在推理和保存前生效。网关使用随机密码、会话、来源校验和设备证书指纹 |
| 通知 | 页面运行时的事件提示及支持浏览器的桌面通知。关闭页面后不保证提醒，未接入手机厂商离线推送 |
| 硬件扩展 | 可选第二存储介质、双 PIR 和防拆输入。当前板不能验证双摄、180°、红外夜视和电池续航。软件提亮无法代替红外照明 |

## 第一次部署

### 1. 准备电脑和开发板

需要 Windows、Python 3.12、Git、能访问该板的 adb、两条对应的串口与 USB 数据连接。可选 FFmpeg，需包含 libx264。接好 GC2093 和扬声器。下载 Release 中的 `k230-doorbell-aimaix-emmc.img.gz`、`parcel.kmodel` 和 `SHA256SUMS`。专用模型已内置，独立文件供校验和学习使用。校验、解压再核对原始 .img。不要刷到不同内存或载板型号上。

在目标板串口 115200 8N1 中输入以下命令。当前端口号由电脑设备管理器决定。

```sh
sync
reboot_to_upgrade
```

使用 LYNX 的 K230 eMMC 方案写入解压后的 .img。务必在 [烧录步骤](docs/operations.md) 中核对目标端口、介质、镜像哈希和任务完成状态。首次启动等待系统扩容。烧录只需做一次，日常使用直接启动家庭网关。

### 2. USB 配对

从仓库根目录执行。以下命令使用 PowerShell，示例地址要替换为电脑在家庭路由器上的 IPv4。可运行 `ipconfig` 查找。不要填开发板地址、WSL 地址或虚拟机网卡地址。

```powershell
git clone https://github.com/Rongkangqi/k230-smart-doorbell.git
Set-Location k230-smart-doorbell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
adb devices -l
.\.venv\Scripts\python.exe -m cloud.pair --serial 0123456789ABCDEF --lan 192.168.1.20
```

序列号使用 adb 实际列出的值。脚本校验板型，生成证书、设备令牌和随机家庭密码，并重启门铃。**此后 ADB 消失是正常现象**，USB 数据线转为网卡。电脑端应为 192.168.230.2，门铃为 192.168.230.1，独立于家庭 Wi-Fi。配对时省略 `--lan` 则只有本机可访问。手边的板没有可用无线接口时，电脑需要保持 USB 连接。已有独立联网能力的板也可加 `--board-ip 实际地址`，网络本身需先配置好。

### 3. 启动和登录

```powershell
Get-Content .state\admin.txt
.\.venv\Scripts\python.exe -m cloud.main
```

- 电脑打开 [本机控制台](https://127.0.0.1:8443)，同一 Wi-Fi 的手机打开配对输出的第二个 HTTPS 地址。按示例即 `https://192.168.1.20:8443`。
- 首次使用本地自签证书，核对配对输出的 Web 证书 SHA-256。生产使用应换成终端信任的证书。**不要把 .state 发给其他人**，其中包括访问凭据和本地录像。它已被 Git 忽略。
- 点击“测试门铃”，或按板载 IO14。等待约 6 秒，选择动态并回放。收听和按住说话需要浏览器权限。页面右上角可启用通知。
- 下次只需在项目根目录执行 `.\tools\start.ps1` 或 `python -m cloud.main`（在虚拟环境中）。按 Ctrl+C 停止前台程序。Windows 后台运行时可执行 `.\tools\stop.ps1`，仅匹配本目录虚拟环境中的网关。换电脑、换网段、忘记密码、恢复 ADB 和本地数据目录见[运维指南](docs/operations.md)。

## 从源码重新构建

采用[嘉楠官方 K230 Linux SDK](https://github.com/kendryte/k230_linux_sdk)，配合[东山派 AIMaix 板级移植](https://github.com/Rongkangqi/k230_linux_rust)。这一组合已有摄像头、KPU、ALSA 和 eMMC 的板级支持。双系统与电池版的适用性见[技术选型](docs/architecture.md)。控制台和事件层使用 Python，快速按键采样使用 C，板级驱动沿用固定的 Rust/C 移植。

在 WSL Ubuntu 24.04 的 **Linux 文件系统** 中分别准备三个仓库。下例要求已有 Rust 1.88 或更新的 rustup。使用独立构建目录，留足工具链、下载缓存和 Buildroot 编译空间。首轮构建较慢。

```bash
mkdir -p ~/doorbell && cd ~/doorbell
git clone https://github.com/Rongkangqi/k230-smart-doorbell.git app
git clone https://github.com/Rongkangqi/k230_linux_rust.git bsp
git -C bsp checkout 31c8713304a4fc22405388d7044a8ca4ad21d154
git clone https://github.com/kendryte/k230_linux_sdk.git sdk
git -C sdk checkout 7db6f7aa91dc922550f43fc3063317b25f10714e
sudo make -C sdk toolchain_and_depend
sudo apt-get install -y e2fsprogs fdisk
rustup target add riscv64gc-unknown-linux-gnu riscv64imac-unknown-none-elf
export PATH="$HOME/.cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
bash app/firmware/build.sh "$PWD/sdk" "$PWD/bsp" 12
cd app/dist
sha256sum -c SHA256SUMS
```

`build.sh` 固定 SDK 和 BSP 提交并加入 K230 USB 补丁，再构建 Linux、U-Boot、OpenSBI、驱动、nncase、OpenCV 和 rootfs。最后 `package.sh` 重新编译 GPIO 程序，把门铃服务、USB 网卡、模型和自检放进根分区副本，检查分区边界、权限、模型哈希和文件系统。输出在 app/dist。只有门铃应用变化时，可用 `bash app/firmware/package.sh "$PWD/sdk" "$PWD/app/dist"`。编译时间戳和文件系统元数据可引起镜像哈希不同，核对本轮 SHA256SUMS。

## 回归与学习顺序

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .
.\.venv\Scripts\python.exe -m tools.accept --host 127.0.0.1 --audio
```

最后一条需要真实门铃与运行中的网关，在 v0.2.0 会生成一次静音测试事件和短录像，读取约 4 秒麦克风并回送静音，音频不落盘。仅验证视频可省略 --audio。板端推理自检见[运维指南](docs/operations.md)。

并发检查可运行 `python -m tools.soak --seconds 300`，无需保存画面。可选网页验收需本机 Node.js、Playwright 和 Edge，命令为 `node tools/browser_test.cjs`。该脚本通过 HTTPS 连接回环地址，使用本机凭据打开控制台，验证分组、日期、绘制、主题、退出和八种宽度，不发送回复。

1. 先读 [rules.py](edge/rules.py) 和 [规则测试](tests/test_rules.py)，理解时间窗口、误触和冷却。
2. 再看 [vision.py](edge/vision.py)、[设备主循环](edge/core.py)、[按键采样](edge/keys.c) 和 [本地事件库](edge/store.py)。
3. 从 [设备 API](edge/server.py) 跟进 [网关补传](cloud/link.py)、[归档](cloud/archive.py)、[登录和媒体 API](cloud/main.py)。
4. 最后读 [控制台](cloud/static/) 与 [镜像脚本](firmware/)，按[量产前验证清单](docs/architecture.md)逐项验证目标机型。第三方模型和组件的许可应单独核实。
