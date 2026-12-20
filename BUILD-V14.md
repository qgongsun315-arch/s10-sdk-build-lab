# 山猫 S10 SDK V14 构建及复测说明

本目录已基于 DeepRoboticsLab/sdk_deploy 的 aebe93a7db39ecfec01af40ba269b8456b733d94 应用 V14 累积补丁。保留 src 下的 drdds、s10_control_core、S10_sdk_deploy 三个相邻目录。许可证见 LICENSE。运行期依赖工作区内的模型和动态库，勿单独移动 install。

## 干净构建

在新的 Linux 本地目录解包，使用 Ubuntu 24.04、ROS 2 Jazzy、GNU Make、GCC/G++、CMake、Python 3、Git、colcon 及上游依赖。在本目录设置四个并行任务，ARM64 执行上游命令。

```bash
source /opt/ros/jazzy/setup.bash
unset CMAKE_GENERATOR CFLAGS CXXFLAGS
export CCACHE_DISABLE=1 PYTHONHASHSEED=123 CMAKE_BUILD_PARALLEL_LEVEL=4 MAKEFLAGS=-j4
colcon build --packages-up-to s10_sdk_deploy --cmake-args -DBUILD_PLATFORM=arm
```

也可在加载 Jazzy 后执行 `bash board-v14.sh`，脚本仅编译并核对安装的可执行文件，按当前架构自动选择 arm 或 x86。不得混用旧版本的头文件、构建目录和控制库。

默认增益位于 `src/S10_sdk_deploy/run_policy/policy_gains.inc`，每腿前三轴 kp 为 80、kd 为 2，轮端保持 0 和 0.8。跑分用的改参副本不能用于实机部署。

## 兼容性和退回选项

- 延续 V13 的传感器策略。关节与 IMU 默认 Best Effort、深度 10，兼容两种发布模式，但允许丢包。如两路发布端都是 Reliable 且需要可靠传输，可在启动前设置 `S10_SENSOR_QOS=reliable`。命令通道、电池和按键 QoS 保持不变。
- 定制进程内通信和非默认节点选项时，在全新工作区向 CMake 参数添加 `-DS10_STOCK_CALLBACKS=ON`。此时走标准 ROS 回调。
- 如需禁用本版的 C/C++ 消息生成合批或相同工具链探测复用，可分别用 `-DDRDDS_BATCH_BINDINGS=OFF`、`-DS10_SHARE_CXX_PROBE=OFF`。后者仅在 Jazzy、GNU 13、CMake 3.28、原生 Linux 和两份匹配的本次构建元数据条件下启用。先用独立目录复测其他配置。
- 严格 JSON 文本解析的精简路径仅用于内置的 nlohmann 3.11.3 Release 默认配置，其他受保护的版本和调试配置回到原库调用。未替换第三方库。

## 验证边界

云端 ARM64 和 x86 离线数据不能代替 RK3588 或 S10 验收。没有在物理机器人上进行运动测试。本轮未验证 Foxy 或 Humble。设备方应在受控条件下先确认固件、QoS、丢包、反馈新鲜度、真实控制周期和手柄退出行为。请勿在运动中的设备上执行编译基准或运行离线探针。
