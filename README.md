# 山猫 S10 SDK 编译加速与复测

对应[云深处开源悬赏 2](https://developer.deeprobotics.cn/community/t/2-10-000-s10-sdk/337)。从 [DeepRoboticsLab/sdk_deploy 的 aebe93a7](https://github.com/DeepRoboticsLab/sdk_deploy/tree/aebe93a7db39ecfec01af40ba269b8456b733d94) 独立开发。提供源码补丁、上游许可、复跑程序与离线证据。未在 S10、RK3588 或原生 ARM64 上验证，未获官方验收。建议先在独立工作区复现。

## 测量

以下为 2026 年 12 月 20 日 x86_64 本地实测，单位为秒。记录整个 colcon 命令从启动到退出，含三个包的配置、消息生成、编译、链接与安装。原版只需两个包。原版和候选交错执行，顺序为 ref1、opt1、opt2、ref2、ref3、opt3。每次全量构建从源文件副本开始，目录中没有旧的 build、install 或 log。增量只修改增益值，沿用该轮构建目录。结果取各组三次的中位数，各行占比以未舍入的时间计算。官方全量和增量比例上限分别为 20% 和 10%。

| 轮次 | 原版全量 | 候选全量 | 用时占比 | 原版改参 | 候选改参 | 用时占比 |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 31.791 | 5.890 | 18.53% | 20.941 | 0.642 | 3.07% |
| 2 | 29.183 | 5.605 | 19.21% | 20.941 | 0.640 | 3.06% |
| 3 | 29.392 | 5.601 | 19.06% | 21.229 | 0.612 | 2.89% |
| 中位数 | 29.392 | 5.605 | 19.07% | 20.941 | 0.640 | 3.06% |

本次全量中位数为原版的 19.07%，增量中位数为原版的 3.06%。本机两项中位数均通过比例线。各轮用时有波动，需在目标机器上重新取基线。

测试机器为 Intel Core Ultra 7 255HX，WSL2 内 Linux 文件系统。使用官方 ros:jazzy-ros-base 镜像，GCC 13.3、CMake 3.28.3、Unix Makefiles，主程序 Release、-O3、C++17。容器固定使用逻辑核 0–7，内存上限 8 GiB，禁网，私有 IPC。CCACHE_DISABLE=1、MAKEFLAGS=-j8、CMAKE_BUILD_PARALLEL_LEVEL=8、PYTHONHASHSEED=123。最后一项用来固定生成器输出顺序。未清空操作系统页缓存，WSL 启动、CPU 频率和其他进程会影响绝对秒数。实测使用这两个原始包的全部编译输入，未复制无关的仿真资源、说明及仿真脚本。复跑脚本从官方 Git 提交归档两个完整包。

如需只看日志，解压 evidence.zip 后打开各轮目录的 full.log、inc.log、full-events.txt 和 inc-events.txt。压缩包中另有静态审计、依赖清单及模拟测试记录。补丁 SHA-256 为 `68b413a64aa676f772df617ffe3fb0077a8edbde0f46e125aa36aa961217c880`。初步探索和前版结果未混入本次三对成绩。

## 实现与取舍

- 通过 `s10_control_core` 新包并行编译控制代码与 `drdds`。新包从同一份 .msg 输入生成 13 组本地 C++ 头文件，配合可见性头共 66 个，等待正式消息库生成完毕后可逐项比较。正式 drdds 仍生成全部 20 种消息和 1 种服务及其绑定。CMake 最终把控制库、手柄库和独立增益对象链接到 rl_deploy。
- 两个并行包的编译器启动器用同一构建根目录中的 POSIX 字节锁协调编译槽位，总数取配置时的 CMAKE_BUILD_PARALLEL_LEVEL。生成器、链接器与构建系统进程不占编译槽位。最终链接包在两个上游包完成后运行。两边均使用相同的 CPU 亲和性和并行参数。建议实机复核调度与内存峰值。
- ROSIDL 生成器在一次全量构建内共享 IDL 语法树中间文件，校验文本、语法和解析器版本。解析结果不符时走原解析器。EmPy 在同一进程复用模板解析。保留每个输出源的生成及编译，不带预编译对象，也不复用先前工作区。
- 将 JSON 解析和回复序列化放在一个源文件内，分离手柄、策略、通信、状态机和增益。发布器仍使用原生强类型接口。Jazzy 的五个订阅使用 rclcpp::SubscriptionBase 子类处理 SDK 默认节点。若自定义节点开启进程内通信，需在新的构建目录添加 `-DS10_STOCK_CALLBACKS=ON` 以恢复标准 Node::create_subscription 入口。标准回退配置没有计入上述成绩。其他 ROS 版本和任意自定义节点未验证。
- 测量副本的各腿前三项 kp 从 80 改到 81，kd 从 2 改到 2.1，轮端保持 0 和 0.8。正式补丁保留默认值。原版重编 main.cpp，候选只重编 policy_gains.cpp 并重新链接。每轮核对安装文件与构建文件完全一致及改参前后哈希变化。

## 复现

用新的 Linux 工作目录和包含上述提交的官方 Git 检出目录。准备 ROS 2 Jazzy、CMake、GNU C/C++、binutils、colcon、Git、Python 3 与相应 ROS 依赖。运行前确保没有加载其他工作区中的同名包。使用相同的 Docker 资源限制可更接近本次条件。

~~~bash
source /opt/ros/jazzy/setup.bash
JOBS=8 bash replay.sh /path/to/sdk_deploy
~~~

脚本会在当前目录归档官方源码，创建两份独立副本，向其中一份应用 `S10-build.patch`，跑一对测量并核对文件和推理。每次重跑使用新的目录。构建命令为 `colcon build --packages-up-to s10_sdk_deploy --cmake-args -DBUILD_PLATFORM=x86`，原生 aarch64 自动选 arm。手动应用时，在干净检出目录根执行 `git apply --check /path/to/S10-build.patch` 后再 `git apply /path/to/S10-build.patch`。**复制到测试机时要同时保留 src/drdds、src/S10_sdk_deploy、src/s10_control_core 三个相邻目录**。第三个包读取另外两个的源码，不可单独迁移。

仅在禁网、无设备映射、私有 IPC、只有环回接口的独立 Docker 测试容器中，使用上一步自己的可信构建目录，执行以下额外验证。测试程序会在容器内启动 ROS 节点，所有关节主题都重映射到测试名。没有启动运动循环，驱动构造时的复位发布没有硬件接收者。

~~~bash
python3 transport.py runA runB
python3 statistics_probe.py runA runB
python3 publisher_probe.py runA runB
~~~

## 核查与限制

- 每轮原版和候选的 560 个正式生成文件一致，新增的 66 个私有头文件均与正式头文件字节相同。编译器依赖记录覆盖 213 个 ROSIDL 编译输入及 6 个原有 SDK 源文件。2,193 个第三方文件、模型、接口、320 个头文件、动态依赖和 2,252 个导出符号通过比对。原始审计结果为 REVIEW，唯一差异为新增控制包带来的 31 个安装文件，均在 s10_control_core 下，原有 614 项未移除。
- 第一对构建额外运行 22 项 ROS 默认载荷往返、两帧关节与传感器等模拟输入、统计开关、消息发布与释放、JSON 正反例。真实 ONNX 策略按默认、改参和不对称增益各跑 180 步，每组对比 14,400 个数值。还直接链接本轮静态库和增益对象，复查改参结果与原版一致。
- 合并编译 Fast DDS 类型支持时，每轮出现 28 条重复声明警告，未关闭对应警告。额外启用 -Werror 的环境可能会失败。 如果上游修改消息，需复核私有头清单和联合编译分组。新增包的维护者地址为示例占位符。未覆盖所有借用消息和实时负载，不保证与任意自定义配置兼容。上游手柄路径的共享指针所有权风险仍需独立核查。**不要将跑分副本直接用于真实机器人。**
- 参见 [复测摘要](results.csv) 和 [上游许可](LICENSE-upstream.txt)。若通过 GitHub 下载，先将 evidence.zip 解压到仓库根目录，确保存在 evidence/summary.csv。已解压数据的工具包可直接在根目录运行 `python3 check_evidence.py` 可复算已有记录。
