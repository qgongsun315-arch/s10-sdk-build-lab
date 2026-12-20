# V12 原生 ARM64 离线核验

这个入口用于在一台实体 Linux ARM64 主机上对比原版和 V12。它不拉取镜像、不安装依赖、不接入设备，也不执行 `rl_deploy`。容器内的通信探针使用回环网络和合成载荷。脚本提供的是复测方法。只有一次完整运行留下的记录才可作为该主机上的测量数据。

## 运行前

- 从物理宿主机启动。需要 Bash、Python 3.9 或更新版本、本机 Docker Engine、默认的本地 Docker 套接字和 runc。选择有足够空闲内存、四个可用逻辑 CPU 和足够磁盘空间的离线测试主机。不要在承担控制任务的设备上跑基准。
- 提前准备本地 `ros:jazzy-ros-base` 的 Linux ARM64 镜像。其他已备好依赖的 Jazzy ARM64 镜像可用 `ARM_IMAGE` 指定。镜像中需已有 ROS 2 开发环境、colcon、CMake、原生 GCC/G++ 及 aarch64-linux-gnu-g++、binutils、Git、Python 和 SDK 的构建与测试依赖。
- 需要支持 `ninja -t compdb -x` 的本机 ARM64 Ninja。镜像中没有时，使用 `ARM_NINJA` 指向宿主机准备好的可执行文件。不要传入 x86 工具。若需外部 ARM64 GNU gold，可用 `ARM_GOLD` 指向与镜像兼容的 `ld.gold`。脚本核查工具架构、哈希及编译器实际找到的链接器。外部工具以只读文件挂载，不会自动安装或补齐动态库。
- 本地 Git 仓库需包含上游提交 `aebe93a7db39ecfec01af40ba269b8456b733d94` 及其完整对象。使用独立、可信、无凭据的完整检出，避免引用挂载范围外对象的 worktree 或部分克隆。验证包和 Git 仓库只读挂载。输出目录必须尚未存在、父目录可写，且位于两个输入目录之外。

## 命令

在解压后的验证包根目录运行。若镜像已有原生 Ninja，可去掉第一行的变量。

```bash
ARM_NINJA=/opt/offline/arm64/ninja \
  bash arm_native.sh /opt/offline/sdk_deploy /data/s10-arm-run1
```

默认选择四个可用 CPU。能够识别 RK3588 且 CPU 4–7 都可用时，优先选四个大核。否则取当前亲和范围中的前四个逻辑 CPU。默认内存上限为 6144 MiB，最多可设 8192 MiB。为两侧使用同一组 CPU 和同一个链接配置。若要指定四个 CPU 以及系统默认链接器，可使用以下命令。

```bash
ARM_CPUS=4,5,6,7 ARM_MEM_MIB=6144 LINK_PROFILE=default \
  ARM_NINJA=/opt/offline/arm64/ninja \
  bash arm_native.sh /opt/offline/sdk_deploy /data/s10-arm-run2
```

`LINK_PROFILE=auto` 在开始前检测 gold，找不到时选系统默认链接器。`gold` 要求找得到并能使用 GNU gold。若已选的配置失败，保留该轮日志，另用新目录重测。默认链接方案沿用验证包的 default 编译选项，不能把不同配置的耗时拼成一个比值。

## 证据链与结果

1. `host.json` 记录宿主内核、ARM CPU 标识、设备树或 DMI、启动 ID 的摘要、CPU 选择、内存上限、Docker 引擎架构、本地镜像 ID 和补丁摘要。拒绝 x86、WSL、容器内发起的宿主检查和已识别的 QEMU 或虚拟机。没有硬件标识时也会停止。
2. Docker 固定镜像 ID，禁用拉取和外部网络，使用私有 IPC、只读根文件系统及独立输出挂载，不透传硬件设备。容器检查本轮内核启动摘要、CPU 型号与亲和范围、内存 cgroup、dpkg 架构、编译器目标和 ELF 机器类型，写入 `container.json`。
3. `rerun12.sh` 在 `pairs/` 做三组干净全量和实际改参增量。每组有独立构建树、计时、静态审计和安装核对。其后在第一对执行策略、JSON、控制器、统计、发布和订阅探针，以及 Python 和 C++ 的 66 份载荷互验。失败时先看 `rerun.log`、`probes.log`、`wire.log`、`cpp_wire.log` 中最后生成的日志。
4. 全部检查通过后，宿主机复核六个已安装程序、消息类型支持库及随附 ARM 推理库的 ELF 机器类型，检查实际使用的参数、已安装文件哈希和跨版本载荷，生成 `native-report.json`。报告同时列出各对比例和两侧中位耗时之比。全量与增量分别按 20% 和 10% 统计达线轮数。证据完整与速度达线是两个独立结果。

保留完整输出目录、相同验证包和原始日志。在可信的保存副本上可只读复核，不需要 Docker，也不重新编译。

```bash
bash arm_native.sh --check /data/s10-arm-run1
```

若未生成最终报告，不能把残留的部分计时当成完整复测。计时工作区中的增益已经修改，不能用于设备部署。

## 局限

这些检查可以发现常见的架构错配和仿真环境。它们无法抵抗刻意伪造的宿主机信息，也没有硬件签名。受限系统可能因缺少设备树、CPU 字段或 cgroup 访问权限而被保守拒绝。四个逻辑 CPU 不保证物理独占，负载、温度、频率和文件系统仍会影响计时。报告未验证传感器、执行器、整机控制周期或运动安全。通用 ARM64 主机、独立 RK3588 开发板和 S10 本体应分别标注，最终由主办方验收。
