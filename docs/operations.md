# 联调、恢复与运维

## 设备生命周期

镜像面向 DshanPI AIMaix、K230 LPDDR4 和 GC2093。官方 SDK 的文件名虽带 sdcard，这里的 MBR 与 eMMC 板型匹配。启动扇区和分区会被覆盖，写入前备份原系统与个人数据。不要给 K230D、不同 DDR 或不同载板直接刷此镜像。

1. 从 [Releases](https://github.com/Rongkangqi/k230-smart-doorbell/releases) 下载同一版的 .img.gz 与 SHA256SUMS。解压前后均比对 SHA-256。Windows 可用 `Get-FileHash`，WSL 在两文件及解压镜像所在目录执行 `sha256sum -c SHA256SUMS`。
2. COM 串口设置 115200、8N1。在确认是目标板的 root 控制台执行 `sync`、`reboot_to_upgrade`。旧系统可能已关机但没有枚举 USB Boot。先确认没有正在执行的写入，再按[厂商 AIMaix 下载模式说明](https://docs.100ask.net/CanaanK230/part1/UpdateEMMCsystem/)，保持 USB 连接，按住 FEL 后短按 RST，松开 RST 再松开 FEL。以设备管理器中的 K230 USB Boot Device 为准。USB 线需支持数据。不要只接串口线。
3. LYNX 本机选择已授权的 K230 eMMC 固定端口。用 `lynx_ports` 核对板型、介质、串口与授权，`lynx_detect` 只应匹配一个目标。向 `lynx_flash` 提交核对后的 port 和解压后的 .img 绝对路径，轮询 `lynx_job` 直到 success，核对返回的镜像 SHA-256。写入时不要拔线。MCP 凭据只在本机配置，不写入工程或 Release。
4. 首次启动自动扩展根分区。通过 ADB 完成 README 的配对步骤。脚本将生成随机高熵密码、独立设备凭据和两份证书，重启后默认切换 USB 网卡。USB 网卡仅分配 192.168.230.2/30，不向电脑下发默认路由。若家庭 LAN 恰好使用同一小段地址，请先统一调整 `firmware/bell-usb` 和 `cloud/pair.py` 的地址规划并重打包。
5. 将主机放在可信局域网。仅对需要访问的网段开放 TCP 8443，勿关闭防火墙或映射公网。手机与电脑连接同一非隔离 Wi-Fi。页面会请求麦克风与通知权限，首次授予后可能需要再按住说话。iOS 或部分浏览器拒绝自签名证书的麦克风访问时，部署由终端信任、包含正确 IP 或域名的证书。替换网关证书要同步更新测试客户端的信任配置。域名访问还要修改 Host 白名单。

## 日常使用

- 关闭网关不会中止板上事件写入。重开 `python -m cloud.main` 即补传。程序监听配对时指定的电脑地址。如果地址改变，先用路由器 DHCP 保留原地址，或更新网关 host 和 Web 证书。不要将 .state 同步到公共云盘。网关进程没有注册为开机任务。
- USB 网卡模式下 ADB 消失属于预期。串口执行 `touch /etc/doorbell/debug; sync; reboot`，下次使用原厂 ADB。调试态若设备配置绑定 USB 网卡地址，设备网络接口会不可用。结束后在串口或 ADB 执行 `rm -f /etc/doorbell/debug; sync; reboot`。仅对物理可信电脑开放调试。重新配对用 `--replace`，会轮换设备密钥和证书，保留已有管理员密码。
- 设备与网关 TLS 凭据各自独立。网关固定板端证书指纹。管理员密码保存在 .state/admin.txt，使用文件权限和磁盘加密保护整个 .state。更换密码时停服务，用密码管理器生成至少 24 位随机 ASCII 字符替换该文件并重启。重启使所有会话失效。测试证书有效期 365 天。备份 .state 时先停止网关并将目录作为敏感数据加密保存。
- 本地默认保存到 `/data/doorbell`。如改用 SD，请先确认真实块设备，在 S95doorbell 之前把有写权限的独立文件系统挂到 `/mnt/doorbell`，重启服务并检查 `/proc/mounts`。服务只在启动时选择目录，路径切换不会迁移人脸或事件库。不可热拔。未发现挂载将回退到 eMMC。不要格式化当前系统盘。
- 可选输入默认未启用。核对原理图、引脚复用、电压和共地后，才可在 `/etc/doorbell/inputs.json` 配置例如 `{"18":"pir","29":"pir","27":"tamper"}`。两路 PIR 按上升沿合并，防拆开关按下降沿触发，分别有 20 秒冷却。上述引脚在 AIMaix 也用于按键，不要直接接入不匹配的电平。未验证外接传感器、覆盖角或低功耗唤醒。

## 诊断表

| 症状 | 从哪里排查 |
|---|---|
| 首次没有 ADB | `adb devices -l`，检查驱动、线缆、USB 口、是否已经配对。只有首次和维护时需要 ADB |
| 网页连不上 | 看网关输出地址，确认电脑 IP、同网段、无线客户端隔离、防火墙。先在电脑打开本机地址 |
| 门铃离线 | Windows 用 `ping 192.168.230.1` 和 `Get-NetIPAddress -IPAddress 192.168.230.2`。串口检查 `ip addr show usb0`、`cat /sys/class/udc/*/state` 与 `tail /tmp/doorbell.log`。换过固件需重新配对 |
| 摄像头异常 | 检查 `/dev/video1`、`/tmp/isp.err.log`、排线方向、镜头遮挡、隐私模式。不要并行运行 SDK 预览程序 |
| 按键不响 | 先确认按键是 IO14，查看网页状态，关闭静音，间隔两秒再按。检查 `gpioinfo`、`cat /proc/asound/cards`、`/tmp/doorbell.log` |
| 语音无声 | 麦克风权限、安全上下文、板端模拟麦、功放、浏览器音量与是否被另一个客户端占用。半双工时说话阶段不播放上行 |
| 想做板端自检 | 维护窗口用串口运行下方命令。自检只用 SDK 样例图片与临时库，不登记真人 |

```sh
/etc/init.d/S95doorbell stop
cd /opt/doorbell
python3 -B board_test.py
/etc/init.d/S95doorbell start
```

## 恢复

保留上一版已验证镜像、SHA256SUMS、网关备份与本机应用数据。回退需重新进入下载模式并写上一版，随后重新配对。跨版本恢复数据库前，先对副本验证表结构兼容性。当前发布没有 A/B 更新或自动回滚。操作系统原始分区、启动扇区和用户资料是不同的备份对象，文件归档不能直接当作磁盘镜像烧录。
