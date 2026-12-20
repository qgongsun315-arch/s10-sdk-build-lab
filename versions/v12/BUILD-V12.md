# 山猫 S10 SDK V12 构建说明

本目录基于 DeepRoboticsLab/sdk_deploy 的 aebe93a7db39ecfec01af40ba269b8456b733d94。许可证见 LICENSE。src 下的 S10_sdk_deploy、s10_control_core 和 drdds 必须位于同一级。请从一个全新目录开始，避免旧对象复用不同的类布局或宏。

## 编译

在 Linux 本地磁盘上使用具备上游依赖、编译工具、colcon、Python 3、Ninja 和 GNU gold 的 ROS 2 Jazzy 环境。进入含有 board.sh 的目录。

```bash
source /opt/ros/jazzy/setup.bash
JOBS=4 bash board.sh
```

脚本只构建和核对安装文件。x86_64 对应 x86，aarch64 和 arm64 对应 arm。没有 gold 时可在新目录用 `LINK_PROFILE=default JOBS=4 bash board.sh`，需要两侧都改用相同配置重新计时。原工作区中的动态库、模型和相对路径需要保留。

## 配置

- Jazzy 初次配置的 CMAKE_BUILD_PARALLEL_LEVEL 在 1–4 间，默认选择四路分组，需要 CMake 3.18 以上并开启 S10_COMPACT_UNITY。可通过 CMake 选项 -DS10_FOUR_WAY=OFF 禁用。
- 优化路径针对 Jazzy 的 rclcpp 28、默认节点、无进程内通信、默认发布选项。自定义进程内通信、QoS 覆盖或其他节点设置时，在独立的新工作区使用标准回调。例如在 x86 上执行下列命令，在原生 ARM64 上把 x86 换为 arm。

```bash
source /opt/ros/jazzy/setup.bash
CMAKE_GENERATOR=Ninja CMAKE_BUILD_PARALLEL_LEVEL=4 colcon build --packages-up-to s10_sdk_deploy --cmake-args -DBUILD_PLATFORM=x86 -DS10_STOCK_CALLBACKS=ON
```

- 默认增益在 `src/S10_sdk_deploy/run_policy/policy_gains.inc`，每腿前三轴 kp 为 80、kd 为 2，轮端为 0 和 0.8。跑分脚本会改动测试副本，禁止用改参副本部署。
- 离线验证不能说明真实机器人运动安全。未做 S10 本机验证。实机复核须由设备方在受控条件下完成，先核查目标系统、模型、动态库、接口、状态反馈、控制权、停止行为和控制周期。
