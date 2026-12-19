# 从按键到手机

## 为什么选这个 SDK

需求基线取自[小米智能门铃 4 Pro](https://www.mi.com/shop/buy/detail?product_id=10050009)、[功能报道](https://www.ithome.com/0/869/540.htm)和项目提供的两张功能图。工程不包含小米的代码、界面、图标或云端协议。以常供电、单户、单机、局域网为当前边界。

| 方案 | 适用条件 | 本板取舍 |
|---|---|---|
| [Kendryte Linux SDK](https://github.com/kendryte/k230_linux_sdk/tree/7db6f7aa91dc922550f43fc3063317b25f10714e) | V4L2、ALSA、Linux 文件系统、KPU 和 TLS 共存 | 已有 AIMaix LPDDR4、GC2093、显示和音频适配，可复用成熟驱动并验证断线恢复。采用此方案 |
| [Linux + RT-Smart](https://github.com/kendryte/k230_sdk) | 大核承担确定性采集，小核管理网络，适合对唤醒时延有严格要求的产品 | 双系统需额外验证内存切分、两侧 IPC、此载板传感器及休眠恢复。电池版值得单独测功耗再决策 |
| [CanMV](https://github.com/kendryte/canmv_k230) | 快速传感器验证 | 本项目更依赖 Linux 驱动、守护、存储事务及运维工具 |

## 边界与数据流

```mermaid
flowchart LR
  subgraph K[K230]
    G[IO14 / 可选 PIR 和防拆] --> D[Device]
    V[GC2093] --> M[隐私矩形] --> AI[板端 KPU 人宠与包裹双模型]
    AI --> P[Policy] --> D
    M --> J[JPEG 环形缓存] --> D
    D --> S[(本地 SQLite)]
    A[ALSA] <--> API[设备 TLS 服务]
    S <--> API
    D <--> API
  end
  subgraph H[家庭网关]
    L[Link] --> DB[(家庭事件库)]
    L <--> W[鉴权与媒体 API]
    DB --> W
  end
  API <-->|USB 网卡或已有网卡| L
  W <-->|HTTPS 与 WSS| B[手机 / PC]
```

- **领域层**。规则只接收单调时间、标签和场景信号。阈值和冷却可在没有相机的 CI 中复现。KPU 由一个推理循环持有，登记请求排队，HTTP 线程不并行调用 nncase。
- **应用层**。设备处理采集、隐私、事件和按铃。服务未配对时不监听网络，物理门铃仍工作。摄像头获取失败时清掉旧图并重试。单帧处理卡住超过 30 秒时，独立看门狗退出进程，启动脚本延迟重启。该机制无法解除内核不可中断阻塞。
- **适配器**。libgpiod 持续读 IO14，采样间隔 10 ms，4 次相同电平才切换状态。按住上电先等释放，门铃另有 2 秒抑制。按键和 KPU 解耦。参考[百问网按键接线](https://docs.100ask.net/CanaanK230/part9/AIMaixKeyGuide/)。
- **家庭服务**。单进程 aiohttp 管理会话、媒体请求、归档和设备 TLS 客户端。浏览器从不获得设备密钥。默认网关不把内网数据转交第三方。FFmpeg 在用户回放或导出时按需编码，推理仍在门铃。
- **交互层**。只有打开预览的客户端请求画面，多端共享短时缓存。音频采用 16 kHz 单声道 S16LE，80 ms 一包。板上与 48 kHz 双声道 ALSA 转换，单路收听，按住发言时暂时停止网页扬声器回放。低音为本地简易处理，不能用来匿名化。

## 交付语义

1. `Store.begin` 先用随机 128 位事件 ID 提交元数据和封面。时钟来自网关时间相对板上单调时间的偏移。未校时事件保留运行秒数，网页展示网关接收时间。
2. 环形缓存最多约 10 秒 JPEG。放下和移除取 10 秒预录，其他事件取约 2 秒，命中后继续 4 秒。帧时间编码在 ZIP 文件名中。隐私模式下仅记录按铃元数据。运行时改变设置会提前封存当前片段，防止遮挡前后的帧混用。
3. `Store.finish` 一次事务写入帧包并标为就绪。突然掉电时，下次启动从已提交的封面重建单帧包。每次最多拉 8 条，网关收到封面即可告警。视频准备好后再写入，成功提交后才 ACK。丢失确认会重传，主键保证重试不新增事件。
4. 断线退避 1 至 12 秒。删除请求在网关落库形成删除队列，重连后先删端侧再拉新事件。收藏仅作用于家庭网关。设备本地默认保留最多 400 条或约 512 MiB 媒体，先清已同步旧项，再清未同步旧项。长时间断网仍会丢失最旧记录。网关默认保留 30 天、最多 2000 条非收藏事件，收藏需要手动删除。SQLite 可复用空页，删除后文件不一定立即缩小。

## API 速查

管理请求需同时满足登录会话、Host 白名单和同源 Origin。端侧内部 API 仅供网关使用。网页请求不传设备令牌。

| 方法与路径 | 请求或结果 |
|---|---|
| POST /api/login、/api/logout | `{"password":"…"}`，成功设置 Secure、HttpOnly、SameSite=Strict 会话，8 小时有效。每来源每分钟最多 6 次失败 |
| GET /api/state | online、last、device、events。支持 kind、before、group、since、until，按 seq 向前每页 40 条。group 可为 visitors、deliveries 或 pinned，时间为起含末不含的 Unix 秒。summary 独立返回最近 24 小时接收计数与最新事件 |
| GET /api/live | 脱敏 JPEG。未就绪或隐私时 204 |
| GET /api/photo/{id}、/api/replay/{id} | 事件封面和按帧间隔播放的 MJPEG |
| GET /api/clip/{id}、/api/video/{id} | 原帧 ZIP、按平均帧率转出的无声 H.264 MP4 |
| POST /api/reply | id 固定为 leave、wait 或 contact。Windows 本机合成 PCM，发往门铃。隐私模式下拒绝 |
| POST /api/ring | 空对象正常响铃，silent 为 true 可做静音测试，测试事件始终标记 test，物理按键为 button |
| POST /api/pin、/api/delete | `{"id":"…"}`，切换收藏或删除双端记录 |
| POST /api/configure | 局部更新 armed、muted、privacy、threshold、linger、mask、zone、face、enhance、quiet、quiet_start、quiet_end、utc_offset、volume、parcel_enabled、parcel_threshold、remind |
| POST /api/enroll、/api/forget | `{"name":"昵称"}`，登记或删除本地模板 |
| WSS /api/audio | 二进制 PCM，单次约 5 分钟，网页退到后台时主动关闭 |

## 量产前的验证门槛

| 风险 | 需要的工作和证据 |
|---|---|
| 图像及检测 | 按楼道、日夜、逆光、距离、拥挤与遮挡分层采集获授权数据。按地点和日期切分，分别统计召回率、每户每天误报、事件延迟 P50/P95 和长时间稳定性 |
| 包裹与熟人 | 增加纸箱、软袋、反光地砖、换鞋、阴影、取件遮挡负例。评估识别拒真与认假。没有活体检测，禁止将熟人提示接到门锁授权 |
| 音视频 | 实测回声、声压、按键到响铃、首帧、弱网抖动、连续通话、温升和存储写放大。当前未提供双向全双工回声消除或连续录像 |
| 断电、升级与供应链 | 断电写入矩阵、看门狗复位、分区回滚、签名 OTA、启动校验、设备唯一密钥与吊销、禁用调试口、依赖清单、漏洞和第三方模型许可复核 |
| 隐私与云 | 评审本地数据加密、敏感信息保留期、居民告知和同意、导出与撤销。外网需要独立账户、权限、审计、推送和可信域名。不要对公网转发此测试服务 |
| 整机 | 双摄标定、红外切换和眼安全、PIR 覆盖、功耗曲线、热设计、防水、EMC、无线与电池合规。开发板无法直接给出这些结果 |

有关模型来源见 [Kendryte 示例](https://github.com/kendryte/k230_linux_sdk/tree/7db6f7aa91dc922550f43fc3063317b25f10714e/buildroot-overlay/package/ai_demo)。SDK 许可随镜像附在 /opt/doorbell/KENDRYTE-LICENSE。内核、Buildroot 包、板级移植、模型和数据分别遵循各自条款，发布前请逐项核对。尤其要核实 [Ultralytics 许可说明](https://www.ultralytics.com/license) 和人脸模型来源。本工程不提供第三方模型的商业授权。
