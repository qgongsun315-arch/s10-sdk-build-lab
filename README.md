# 山猫 S10 SDK 编译优化 · V12

本机四路全量编译从 **31.295 秒降至 5.652 秒**，修改 kp、kd 后的增量编译从 **21.239 秒降至 0.316 秒**。按三轮中位耗时相除，全量为原版的 **18.06%**，增量为 **1.49%**。这是 x86_64 离线结果。没有在山猫 S10 实机上计时，V12 未做整套原生 ARM64 验证，未获官方验收。

[累积补丁](S10-build.patch) · [构建说明](BUILD-V12.md) · [逐轮数据](results.csv) · [测试记录](evidence.zip) · [校验清单](SHA256SUMS) · [ARM64 复测步骤](arm_notes.md) · [第八版归档](https://github.com/qgongsun315-arch/s10-sdk-build-lab/tree/72e83cecc6d557904d430e9d51eb1278f7e94801)

本方案基于 [DeepRoboticsLab/sdk_deploy 的 aebe93a7](https://github.com/DeepRoboticsLab/sdk_deploy/tree/aebe93a7db39ecfec01af40ba269b8456b733d94)，由 Codex 辅助开发和验证。采用[上游许可](LICENSE-upstream.txt)。补丁按该提交生成，请勿叠加到其他优化版本上。代码通过补丁提供，原模型和第三方库从官方源码取用。

## 四路实测

2026 年 12 月 20 日在同一环境交错构建。表内单位为秒，占比用未舍入的 V12 用时除以官方原版用时。批次内分别按 V11、V12、原版，原版、V12、V11 和 V12、V11、原版的顺序运行。

|轮次|原版全量|V11 全量|V12 全量|全量占比|原版改参|V11 改参|V12 改参|改参占比|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|1|31.2954|5.8828|5.5518|17.74%|21.1559|0.3475|0.3131|1.48%|
|2|30.9408|5.8076|5.6515|18.27%|21.2392|0.3242|0.3162|1.49%|
|3|31.5425|5.8114|5.8739|18.62%|21.3729|0.3175|0.3521|1.65%|

V12 相对本轮 V11 的全量中位耗时缩短 2.75%，增量缩短 2.49%。第三轮两项均慢于 V11。逐对比值的中位数为 18.27% 和 1.49%。三轮均低于[官方悬赏](https://developer.deeprobotics.cn/community/t/2-10-000-s10-sdk/337)的 20% 与 10% 数值线，另设的 15% 全量目标仍未达到。官方要求在同一台机器人上验证功能和性能。不同并行度、硬件或链接器的数据不可直接比较。

- Intel Core Ultra 7 255HX，WSL2，Ubuntu 24.04，ROS 2 Jazzy，GCC 13.3，CMake 3.28.3，Ninja 1.13.2，GNU gold 1.16。Docker 禁网，逻辑 CPU 0–3，8 GiB 内存。系统非独占，未清空系统页缓存。
- 各侧使用相同的编译器、构建选项和任务上限。设置 CMAKE_BUILD_PARALLEL_LEVEL=4、MAKEFLAGS=-j4、CCACHE_DISABLE=1、PYTHONHASHSEED=123，CFLAGS 和 CXXFLAGS 均为 `-pipe -fuse-ld=gold -ftrack-macro-expansion=0`。控制程序保留 Release、-O3、C++17 和 -fPIC。跨包使用共享编译槽。独立诊断观察到两侧编译器前端进程数峰值均为 4，不计入正式计时。
- 每次新建工作区，计时从启动整个 colcon 命令到退出，含配置、消息生成、编译、链接和安装。随后保留构建目录，仅将各腿前三轴 kp 从 80 改为 81、kd 从 2 改为 2.1，轮端不变。增量只编译 policy_gains.cpp、重新链接及安装。原版修改 s10_policy_runner.hpp，优化版修改 policy_gains.inc。

## 改动和核验范围

1. 累积补丁将策略增益独立编译，控制库和 ROSIDL 生成并行，按头文件依赖合并翻译单元，最终链接前逐个校验两份消息头。Jazzy 四路下沿用控制、手柄、硬件和节点发布器四组布局。
2. V12 用固定命令对分派手柄心跳、摇杆和按键，保留 JSON 库和错误响应。关节索引在初始化时从后向前查找，保留重复名称和缺失名称的行为。四路下减少编译槽等待时的轮询。默认 DDS 关节发布沿用 rclcpp 工厂、注册和生命周期，使用其进程间发送路径。非默认节点和进程内通信请使用 S10_STOCK_CALLBACKS=ON。修改过手柄类的内部布局，必须全新构建。
3. 较早候选全量为 17.26%，审计发现精简 QoS 配置使可执行文件少了 librmw.so 的直接依赖，该候选已弃用。最终版恢复配置逻辑，完整重测。两批结果分开保留在 evidence.zip 的 rejected 和 pairs 目录。
4. 逐轮核对 213 个 ROSIDL 输入、66 个私有头、21 份 IDL 语法树、560 个生成文件、模型和 2,193 个第三方文件。原版 614 项安装内容均保留。通用审计的 REVIEW 仅因新增 31 项控制包文件，附加核验逐项检查了目录范围、依赖、运行路径和实际安装产物。
5. 在隔离容器中验证了默认、统一改参和不同关节参数三组 ONNX 回放，共 43,200 个输出值，与原版相同。另测控制库工厂、手柄、心跳和命令配对、统计、发布与订阅、元数据恢复、消息变更后重编、22 组默认载荷、66 组非默认载荷的双向解码。同一语言下原版与 V12 的 66 组字节均相同。跨语言比较时 C++ 与 Python 有 61 组字节完全相同、66 组字段一致，不能假设不同语言的序列化字节始终相同。另有标准回调配置的编译和载荷互验结果。
6. ARM64 交叉编译后，QEMU 模拟 Cortex-A53、A72、A76 的策略及工厂回放逐字节一致。模拟仅覆盖部分模块。其源码快照与最终版仅 node.cpp 有差异，相关模拟未编译该文件，也未测试 ROS 发布器或 QoS。参见 evidence.zip 中的 qemu/scope-v12.md。未将历史版本的原生 ARM64 成绩归入 V12。

## 获取默认参数工程

准备包含上述提交及其全部文件的官方本地 Git 克隆。以下命令在本仓库根目录执行，输出目录必须不存在且位于所有 Git 工作树之外。Linux 下使用 Python 3.9 或更高版本校验资料。构建依赖见[构建说明](BUILD-V12.md)。

```bash
python3 -B check_evidence.py
bash materialize.sh /path/to/sdk_deploy /path/to/new-S10-V12
source /opt/ros/jazzy/setup.bash
JOBS=4 bash /path/to/new-S10-V12/board.sh
```

## 复测原版和 V12

在单独的禁网 Docker 容器内执行，使用四个固定逻辑 CPU、8 GiB 内存、独立 PID 命名空间且仅有 lo 网卡。准备好 Jazzy 环境、支持 compdb -x 的 Ninja、GNU gold、Git、可信的官方克隆、可写的结果父目录。各个结果目录必须为新路径。工具脚本名保留历史编号，均随本版补丁一同校验。rerun12.sh 复现原版与 V12 的三轮对照，V11 仅作为同场历史参照。

```bash
set -eo pipefail
source /opt/ros/jazzy/setup.bash
JOBS=4 bash rerun12.sh /stock /out/pairs
python3 -B ninja_probes.py /out/pairs/ref1 /out/pairs/opt1 --logs /out/probes
bash wire10.sh /out/pairs/ref1 /out/pairs/opt1 /out/wire
python3 -B cpp_wire10.py /out/pairs/ref1 /out/pairs/opt1 /out/wire /out/cpp
```

脚本不启动机器人控制进程。不要部署改参测试副本。实机仍需确认目标系统与工具链、QoS 和消息时序、控制权与停止行为、控制周期以及运动效果。
