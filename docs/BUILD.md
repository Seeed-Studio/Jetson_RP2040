# 构建与复核

在 Jetson_RP2040 仓库根执行。SDK 1.3.0 ea79d29cd6e5f124b964b01b76b28846c017e205，pico 默认板型，arm-none-eabi-gcc 10.3.1，CMake 3.22.1。基线与候选用同一工具链。固定编译日期宏为基准提交时间，串口 Build 日期不能充当烧录日期。

    export PICO_SDK_PATH="$(realpath ../J401-XOSC-AB/pico-sdk)"
    export SOURCE_DATE_EPOCH=1798080404
    out=$(mktemp -d)
    git archive 6069404dcc899d25d3d1bdfbd58f386a0eb56246 | tar -x -C "$out"
    cmake -S "$out" -B "$out/base"
    cmake --build "$out/base" -j8
    cmake -S . -B "$out/candidate"
    cmake --build "$out/candidate" -j8
    python3 tests/check_images.py "$out/candidate/Jetson_RP2040"
    arm-none-eabi-size -A "$out/candidate/Jetson_RP2040.elf"
    tests/host.sh

两个版本均保留 SDK 的 TinyUSB 子模块缺失配置警告，工程不用 USB stdio。路径、临时对象名会进入调试信息和 MAP。比较 BIN、UF2 和去调试 ELF。SDK pico 默认容量不能当作实板容量，按 GD25Q40 的 4 Mbit 即 512 KiB 单独检查。

## 启动和资源

基准 6069404 将二级引导后的应用复制到 SRAM。boot2 SPI 分频 2，CRT0 仍有 Flash 依赖。链接脚本覆盖 .text、.data、scratch X 的复制源，采用 0x13 非缓存非分配别名。runtime_init 先暂存 48 个向量，调用改名的 SDK 函数再进 main。XOSC 12 MHz，启动寄存器 188，对应 188×256/12 MHz 约 4.011 ms，仍轮询 STABLE。PLL_SYS 1500 MHz /6 /2，PLL_USB 480 MHz /5 /2。scratch X 的 switch_sys_then_ref 先 SYS 125 MHz 再 REF 12 MHz。上述等待和顺序均保留。新增 SRAM 复制量可能改变上电时间，需冷启动实测。

GP6 初始高、GP13 初始低，GP7/11 上拉，GP9/16 禁内部上下拉，GP14/15/17 沿用输出，ADC26..28 初始化。等待 500 ms 后 ADC0 若低于 1700 则每 10 ms 检查至连续十次满足阈值。ACOK 高时再检查 GP9，允许后置 GP13。按键每 50 ms 检查，GP9 下降沿关电。最后才初始化管理接口。原电源代码在部分回调内已有调试 printf，未新增或修改。新 I2C IRQ 不打印。原启动故障物理根因仍未确定。

依赖来源为 libsodium 1.0.20-RELEASE 的 src/libsodium/crypto_hash/sha256/cp/hash_sha256_cp.c。vendor 保留原许可，替换平台字节序、旋转、清零与上下文声明，单核前台独占上下文。未对本地移植作第三方审计。协议只保留一帧、前一帧、SHA 状态与摘要。
