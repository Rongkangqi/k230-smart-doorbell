# 端侧算法与标定

## 决策依据

- 相机 640×360。先将隐私区清零。KPU 检测输入为 RGB、NCHW、uint8，按长边缩放后在右侧和底部补 114，默认 YOLOv8n 320。使用人、猫、狗类别，各类独立按置信度做 NMS。默认阈值 0.42。约每 200 ms 执行一次检测，预览单独限速到 10 fps。视野固定后再调阈值。
- 人与宠物出现需要持续约 0.4 秒。允许短暂漏检。逗留阈值默认 15 秒。该策略判断区域内持续有人，不能区分连续路过的不同人。连续低亮度 12 秒产生低照或遮挡事件，无法凭单摄确定人为破坏。
- 人脸默认关闭。经本人同意后，在控制台开启、保存，再输入称呼并点击现场登记。仅单人、脸宽至少 42 像素时提取特征。KPU 做五点检测，将关键点拟合到 112×112 模板，第二个 KPU 模型输出归一化的 512 维向量。出现人形且库非空时每约 2 秒比对，当前余弦阈值 0.55，只是开发初值。登记重名会替换。删除模板不会清除历史事件中的称呼，需要另删历史。不要用于身份核验或开门。

## 包裹检测器 parcel-v1

这是独立的**单类别包裹检测网络**。网络接收完整画面，输出中心点、宽高与目标分数。没有把 COCO 的行李类重命名为快递，也没有把地面变化当成模型结果。目标主要是可见的牛皮纸快递袋、纸箱类包裹，无法判断内容、收件人、运单真伪或取件人身份。

| 项目 | 发布配置 |
|---|---|
| 文件 | [parcel.kmodel](../firmware/models/parcel.kmodel)，3,289,232 字节，[校验值](../firmware/models/parcel.sha256) |
| 网络 | TorchVision ResNet-18 至 layer3，步长 16，两个 3×3 卷积和 1×1 单类检测头，初始化自 [IMAGENET1K_V1](https://docs.pytorch.org/vision/0.13/models/generated/torchvision.models.resnet18.html) |
| 输入 | OpenCV resize 到宽 256 高 192，无补边。BGR 转 RGB，uint8 NCHW [1,3,192,256]。模型内按通道减 [123.675,116.28,103.53] 并除 [58.395,57.12,57.375] |
| 输出 | [1,5,12,16]，通道依次为 logit、横纵中心偏移、宽高对数。偏移除 3 并加网格中心，宽高为 64 × exp(对应输出 / 2)。按两个方向分别映射回原始画面 |
| 训练 | 22 轮，每轮 48 批，每批 32，AdamW、余弦学习率、二元 focal 损失与 Smooth L1。33,792 次采样含重复增强，并非独立照片数 |
| 部署 | ONNX opset 11，nncase 与 nncase-kpu 2.11.0，32 个训练输入做 NoClip 训练后量化。输出解码和 NMS 在板端 CPU 运行 |
| 默认决策 | sigmoid 分数 ≥ 0.55，NMS IoU 0.36。持有期间降低 0.12 以减少抖动。模型分数没有做概率校准 |

### 放下、滞留和移除

1. 固定摄像头，打开设置，在画面上拖动绿色矩形覆盖门垫。默认区域为 `0.08,0.55,0.84,0.43`，顺序是左、上、宽、高。**检测框底边中心**必须在区域内。切到隐私遮挡区可另画一块黑色遮罩，保存后对推理和录像生效。更改区域、遮罩或开关会清空待取状态。
2. 人、猫狗仍在附近、画面明显移动或平均亮度过低时，不确认放下和取走。连续稳定约 5 秒，候选框保持空间重叠，触发一次放下。初始视野内已经摆放的包裹也能触发。短时漏检允许约 0.75 秒。约 1 秒未见后，再持续稳定未见 6 秒，才报移除。模型不可用时显示异常，关闭包裹提醒。
3. 默认等待 30 分钟后发一次滞留提醒，0 表示关闭。占用状态和事件封面在同一 SQLite 事务提交。重启后可从已校时的放下时刻继续计算，未校时则从重启开始估算。当前按区域管理一份待取状态，多件包裹不逐件跟踪。移除提醒只表示不再检出。
4. 误报多先缩小地面范围，再把阈值提高到 0.65。漏报多可先把阈值降至 0.45，观察反光、纸袋、外卖盒、阴影和遮挡。自动提亮只作用于显示与录像，无法恢复传感器从未采集的细节。低亮度持续 12 秒会告警。

### 来源与局限

- [Uday Sankar Mukherjee · Box Dataset v4](https://www.kaggle.com/datasets/udaysankarmukherjee/box-dataset)，下载时元数据为 Apache 2.0。读取 ZIP 的 BOX 目录，跳过无标注的照片。类别 0 是包装，1 是面单，2 是标定目标。只保留 0 为正框。训练 79 张，使用上游验证集 24 张。未加载压缩包中的第三方权重和程序。
- [DataCluster Labs · Cardboard Object Detection v1](https://www.kaggle.com/datasets/dataclusterlabs/cardboard-object-detection)，元数据为 CC0。按文件名排序人工挑选 16 张箱体和 16 张干扰物训练，另留 4 张纸箱、10 张干扰物测试，其余不使用。编号见 [dataset.py](../ml/dataset.py)。不分发照片、运单或其他原始数据。
- [程序生成器](../ml/render.py) 随机绘制投影纸箱、面单、胶带和背景。合成评测使用不同随机种子，生成机制相同，不能代替真实样本。照片来源少，存在同物件和相似视角。验证集用于选择工作点。请勿把这里的统计当作独立住户测试、日均误报率或零售承诺。
- TorchVision 代码许可见 [BSD 文本](../ml/TORCHVISION-LICENSE)。训练数据来源、基础权重、SDK 和模型许可须分别审核。数据页面的许可标签本身不足以给出完整商用授权。量产前补足多住户、逆光、夜间、不同距离、白塑料袋、开门取件和遮挡的合规数据，按物件、楼道、日期分组隔离。

## 重现训练与测量

在项目根目录运行。把两个原始 ZIP 放在外部目录 DATA/chunks。下面以 Linux 路径示例。训练实际使用 Windows RTX 3060 Ti，Python 3.8、PyTorch 1.12.1 CUDA 11.3、torchvision 0.13.1、NumPy 1.21.5、opencv-python 4.7.0、ONNX 1.14.1、protobuf 3.20.3。仅在隔离的训练环境使用，网关不依赖这些训练包。固定种子不能保证跨 GPU 逐字节相同。

```bash
export DATA=/path/to/lab
curl -fL https://download.pytorch.org/models/resnet18-f37072fd.pth -o "$DATA/resnet18.pth"
(cd "$DATA/chunks" && sha256sum -c /path/to/repo/ml/datasets.sha256)
python ml/train.py "$DATA/chunks" "$DATA/resnet18.pth" "$DATA/train"
PYTHONPATH=. python ml/benchmark.py "$DATA/train/samples" "$DATA/train/parcel.pth" --save "$DATA/float.json"
```

WSL Ubuntu 24.04 单独使用 Python 3.12 虚拟环境。安装与 [nncase](https://github.com/kendryte/nncase) 2.11 兼容的 .NET Runtime 7.0.20，设置 DOTNET_ROOT 指向含 dotnet 可执行文件的目录。旧版运行时仅供隔离构建。转换完成后先做基准和误报检查，再更新仓库模型文件及校验值。

```bash
export PATH="$DOTNET_ROOT:$PATH"
python -m pip install numpy==1.26.4 nncase==2.11.0 nncase-kpu==2.11.0 onnx==1.16.2
python ml/compile_k230.py "$DATA/train/parcel.onnx" "$DATA/train/calibration.npy" "$DATA/parcel.kmodel"
sha256sum "$DATA/parcel.kmodel"
```

将测试照片目录 samples 和 ml 下 benchmark.py、system_test.py 经维护连接复制到板上 /tmp/eval。不要把测试照片放到对外发布的镜像。串口运行以下命令，暂停实时服务约一分钟。只运行板端自检时可省略 --samples。

```sh
cd /opt/doorbell
(
  set -e
  /etc/init.d/S95doorbell stop
  trap '/etc/init.d/S95doorbell start' EXIT
  python3 -B board_test.py --samples /tmp/eval/samples
  PYTHONPATH=. python3 -B /tmp/eval/benchmark.py /tmp/eval/samples parcel.kmodel
  PYTHONPATH=. python3 -B /tmp/eval/system_test.py /tmp/eval/samples
)
```

旧版自定义模型路径仍专用于单类 YOLO，要求输入为正方形，输出 [1,5,N] 解码框。它会覆盖内置模型，状态为 custom。**不要把本次发布的 parcel.kmodel 拷贝到 /data/doorbell**。内置模型位于 /opt/doorbell/parcel.kmodel，状态为 parcel-v1。
