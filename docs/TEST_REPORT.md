# J401 V1.6 实测记录

2026-12-25，PC 使用 Asia/Shanghai，Jetson 显示 EST，墙钟存在同步调整，持续时间取 Jetson monotonic。路径相对交付根下的 logs/。未将调试连接事件归因于原始硬件故障。

|状态|验证与实测|证据|
|---|---|---|
|PASS|指定 6069404、SDK 1.3.0，V1.5 与最终版干净构建。两次候选构建 BIN、UF2、去调试 ELF 一致。原始 ELF 调试信息有差异。无新增编译警告|environment.log、base.log、final.log、rebuild.log、elf-compare.log|
|PASS|原理图第 4/10 页、SSH、运行设备树和绑定、定点读确认 3160000.i2c 对应 bus 0。烧录前 0x42 Remote I/O error，之后纯读 JR 01 16|sch.txt、gpio.png、shifter.png、jetson.txt、live.dts、address.log、min-id.log|
|FAIL|映射排查时另对候选 bus 1 的 0x42 纯读一次超时。无写入，不能据此判断空闲。该控制器不用于管理|bus1.log|
|PASS|J-Link V9，VTref 约 3.31 V。两核 TARGETSEL 的 DPIDR 0x0bc12477，负对照无响应。芯片 ID 0x20002927。原始 Flash 窗口两次 512 KiB 读出一致，保留一份，其哈希见清单|check.log、identify.py、chip.log、backup.log、backup.py|
|FAIL|初步 SWD 选择与解析存在无响应、位偏移，后用 dormant 激活、修正采样位置再确认。下载后 500 kHz 批量读回两次遇到 ACK 检查失败，首次在启动前，第二次在运行中。原因未定|dp.log、dormant.log、flash1.log、flash2.log、min-read.bin、full-run.bin|
|PASS|安全停机后最小版下载、启动、读回、100 次组合读取；完整候选下载后以 200 kHz 非缓存读回，覆盖全部 29684 字节，ELF/BIN/UF2 一致，首轮传输测试前后前 32 KiB 相同|off1.log、off2.log、verify1.log、min-repeat.log、verify2.log、images.log、full-slow.bin、post-test.log、post-test.bin|
|PASS|30 分钟共 1800.0715 秒，27338 组版本和完整状态，失败 0、超时 0、应用重试 0。最大采样间隔 107.41 ms，运行时间 47→1847 s，POWER_EN 数字输入及锁存均高，错误计数 0，Jetson boot_id 未变化|initial.log、soak.log、soak-end.log、audit.log、soak-source/|
|PASS|实际 CLI、监视、组合读取与内核占用保护，绑定地址在用户态被拒绝。两个 at24 EEPROM 的内核接口前后 SHA-256 一致|cli.log、monitor.log、eeprom.before、eeprom.after|
|PASS|两轮每轮 13 组随机输入及真实 BIN。首轮 1、4、16、32 KiB 分别 15449、16589、16984、16877 B/s。BIN 1.785 s，16626 B/s，含握手及确认。第二轮原始数据由 PC 复算全部匹配|smoke.log、transfer.log、repeat-transfer.log、random-inputs/、random-audit.log|
|PASS|非法地址、长度、截断、CRC、偏移、乱序、提前 VERIFY、重复包、取消、多次 repeated START、短读、进程 SIGKILL、5 秒超时及恢复。每轮预期增加 13 个错误事件，正常传输增量 0|transfer.log、repeat-transfer.log|
|PASS|安全关机后受控复位，最终版再次开机，JR 身份正确，再做 10000 组读取零失败，计数保持 13|off3.log、warm.log、repeat-status.log、repeat.log|
|PASS|单独连续读版本 10000 次耗时 2.182 s，再连续读 64 字节状态 10000 次耗时 18.680 s，无失败重试|bursts.log|
|PASS|主机 ASan/UBSan 512 KiB 流、32768 个重复包及 100000 个帧变异。只覆盖主机编译的传输模块|host.log|
|BLOCKED|整板物理冷启动 V1.5/V1.6 对照 0 次，未发现可用的自动断电及放电确认装置。需要外接电源控制与现场安全条件|无|
|NOT TESTED|示波器下的短脉冲、故障关断及按键最坏延迟、总线强制拉低与释放、M.2 所有设备并发、其他批次、USB 恢复与回退实烧|无|

## 资源与判断边界

|字节|V1.5|V1.6|
|---|---:|---:|
|Flash BIN|20900|29684|
|SRAM 主区起点至 BSS 末尾，含对齐|21496|30864|
|scratch X|120|120|
|静态 SRAM 合计|21616|30984|
|链接脚本堆占位 / 栈预留|2048 / 2048|2048 / 2048|

参见 base/final 的 .size、.ld、.nm、.dis 及两版 MAP。boot2 前 256 字节一致。scratch X 切换函数均位于 0x2004000c，XOSC 两版均装入 188。stack.log 的单函数编译估计为 IRQ service 40 B、finish 16 B、transfer_process 48 B、SHA 更新主体 352 B、压缩 72 B。未测嵌套中断栈水位。运行时数字采样不能排除间隔内瞬变。测试工具不重试失败事务，无法统计控制器内部硬件重试。

首轮随机输入留在 Jetson 临时目录，受控复位后未能取回。首轮逐项双端摘要仍在 transfer.log，第二轮另存全部输入。长测运行期间仅修正工具显示标签 sys_5v_en 为 gpio6_raw，原脚本留在 soak-source。最小版 id2 记录纯读继续上次指针，最终版读结束回零。baseline/ 为此前已有日志，含自动尝试复位，不能用作本次无干扰实测。DP 脚本会选择调试端口并设置调试电源及 AP 地址，未对运行中的产品进行 halt。下载、启动与受控复位均人为改变现场。

冷启动复核建议每版至少 100 次。每次经授权安全关机，断开全部供电及反灌路径，记录 MCU 电源放电至失电、重新上电、GP13、RESET_N、SSH 到达及启动耗时。两版使用同一供电斜率、温度与外设条件，失败先留现场，不自动重试。调试复位或 Linux reboot 不计入样本。尚无量产放行结论。

## 独立复核（V1.6 板端镜像不变）

在 26d9a08 的基础上按 BUILD.md 固定构建时间重新构建，BIN、UF2 与交付件逐字节一致。复核既有 200 kHz 读回、27338 组长测、两组突发记录、第二轮 15 个摘要及 EEPROM 前后摘要，主机 sanitizer 测试通过。未重新连接 SWD。

通过 SSH 另做版本及 64 字节状态各 10000 次连续读取，耗时 2.062 s 与 18.884 s，未遇到失败。计时器 753→774 s，GP13 的采样及锁存位保持高。使用更新后的工具函数在实板传输 UF2 页，29684 字节 BIN 加 12 字节填充，耗时 1.798 s。两端 SHA-256 均为 a4bd88003c21367a19f162d8de03cd2ca61d2b0567807e7642cfa5d77939a2f2。测试后 ABORT 回到空闲，错误数始终为 13。未刷写或复位。以上为本次复核汇总，原交付日志对应此前测试。冷启动及电源波形仍待验证。
