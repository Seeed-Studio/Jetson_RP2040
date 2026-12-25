# J401 RP2040 固件安装与升级

适用于 reServer Industrial J401 v11，RP2040 配备 512 KiB Flash。操作前核对载板版本，保存工作并安排维护窗口。

|当前设备|选择文件|操作|
|---|---|---|
|首次安装或从 V1.5 迁移|Jetson_RP2040_v1.6.uf2|按第 1 节完整烧录|
|已经运行 V1.6 OTA 引导程序|同一签名密钥、Build 更高的 .ota 包|按第 2 至 4 节在线升级|
|需要恢复 V1.5|Jetson_RP2040_v1.5.uf2|按第 1 节重新烧录，之后不再支持 I²C OTA|

## 1. 完整烧录

从 [GitHub Releases](https://github.com/Seeed-Studio/Jetson_RP2040/releases) 下载对应版本的 UF2。在维护电脑上执行 `sha256sum 文件名.uf2`，核对发布页摘要。V1.6 完整镜像会重写引导程序、Recovery、应用槽和启动记录。需要保留原状态时先安排全片备份。

1. 在 Jetson 执行 `sudo sync && sudo systemctl poweroff`，确认系统已安全停机。SSH 断开不足以证明停机。
2. 按载板维修说明进入 **RP2040 BOOTSEL**。在维护电脑确认出现 `RPI-RP2` 存储卷后，把 UF2 复制到该卷，等待写入完成和卷自动退出。Jetson 的 Force Recovery 接口不能代替 RP2040 BOOTSEL。
3. 若载板未引出 RP2040 USB 或无法进入 BOOTSEL，请由维护人员通过 SWD 烧录。不要将 UF2 文件直接作为裸二进制写入 Flash。
4. 恢复正常启动。V1.6 发布镜像首次启动为 A 槽 Build 006，按下一节核对。V1.5 仅检查正常上电及关机功能。

## 2. 在 Jetson 查询设备

使用发布方提供的工具目录，或从 V1.6 源码进入 `tools/`。保留 `rp2040-ctl`、`rp2040_ctl.py`、`ota_client.py` 和 `ota_package.py`。需要 Python 3 和 python3-cryptography。以下命令在工具目录执行，缺少设备权限时使用 sudo。

```bash
./rp2040-ctl version
./rp2040-ctl slots
./rp2040-ctl status
```

默认使用 /dev/i2c-0、7 位地址 0x42。可用 `./rp2040-ctl --bus 0 --addr 0x42 slots` 指定已核实的设备。若无响应，请先核对固件版本、设备权限和总线映射。不要强制访问被驱动占用的地址。

- `running` 表示正在运行，`confirmed` 表示已确认，`pending` 表示候选槽尚未确认。
- `inactive` 仅表示当前没有启动角色。用 `slots -v` 查看详细信息，脚本可用 `./rp2040-ctl --json slots`。
- 比较升级前后的 Build 编号。V1.6 不同构建共用同一版本号。

## 3. 写入备用槽

准备发布方提供的签名升级包和可信的 32 字节公钥 `ota_public.bin`，放在工具目录。V1.6 发布版使用开发密钥，公钥 SHA-256 为 `8ed7761d3e6d6d8b0292ccc4795e70fbfbe9d12a1b38d4ed199dcb7cd89e9e5e`。自有构建请使用自己的公钥。不能把 UF2 改名为 .ota。

确认当前为 normal、运行槽已确认且无 pending。保持供电稳定，只运行一个升级进程。

```bash
./rp2040-ctl upgrade Jetson_RP2040_v1.6.ota
./rp2040-ctl slots
```

看到 **STAGED SUCCESSFULLY (ACTIVATION PENDING)** 表示备用槽已写入并通过校验，原固件仍在运行。若命令失败或中断，先查看 `./rp2040-ctl slots -v` 和 `./rp2040-ctl logs`。不要盲目重试或断电。尚未试运行时，可用 `./rp2040-ctl abort` 取消候选。

## 4. 激活、确认或回退

1. 执行 `sudo sync && sudo systemctl poweroff`，确认停机后整板断电再上电。只重启 Linux 不能激活 RP2040 新固件。
2. 重新登录 Jetson，进入工具目录，执行以下检查。

```bash
./rp2040-ctl slots
./rp2040-ctl version
./rp2040-ctl verify
```

3. 确认处于 trial、运行槽已切换、Build 与目标一致、校验成功且业务正常，再执行 `./rp2040-ctl confirm`。看到 **SUCCESS (CONFIRMED)** 后用 `./rp2040-ctl slots` 确认模式为 normal，新槽同时标有 running 和 confirmed。
4. 试运行异常时不要确认。若 Jetson 仍可操作，执行 `./rp2040-ctl rollback`，再按步骤 1 安全重启。两次试运行均未确认时，下次启动自动回退。固件不会因等待确认超时而切断运行中的 Jetson。确认后不能再用 rollback 切回旧槽。

若处于 Recovery，可按第 3 节安装签名包并按本节激活。若 Jetson 无法启动且无法安全恢复，请联系维护人员。

## 5. 开发者构建

使用 Pico SDK 1.3.0、Arm GNU 10.3.1、CMake、Python 3 和 cryptography。在源码根目录执行，替换 SDK 和密钥路径。密钥为 Ed25519 PEM，必须保存在仓库和输出目录之外。

```bash
export PICO_SDK_PATH=/path/to/pico-sdk
tools/build_ota.sh /secure/path/signing.pem build-ota 6
python3 -B tests/verify_delivery.py build-ota
(cd build-ota && sha256sum -c SHA256SUMS)
```

第三个参数选择 Build 编号。发布新固件必须递增，禁止为不同代码复用同一编号。

|build-ota 产物|用途|
|---|---|
|Jetson_RP2040_v1.6.uf2|完整安装，A 槽预装所选 Build|
|Jetson_RP2040_v1.6.ota|同一 Build 的在线升级包|
|ota_public.bin|随客户端分发的公钥|
|带 _factory 后缀的文件|固定从 Build 001 开始，仅供开发回归|

开发和生产应使用独立密钥。更换签名信任根需要重新完整烧录。请勿将私钥放入发布包。RP2040 的软件验签无法防止通过物理接口重写引导程序。
