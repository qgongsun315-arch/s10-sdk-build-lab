// Offline integration probe only. Never run on a robot or on a shared network.
#include <filesystem>
#include <stdexcept>
#include <cstdlib>
#include "basic_function.hpp"
#include "robot_interface.h"
#include "user_command_interface.h"
#include "drdds/msg/steer.hpp"
#include "drdds/msg/imu_data.hpp"
#include "drdds/msg/battery_data.hpp"
#include "drdds/msg/joints_data.hpp"
#include "std_msgs/msg/string.hpp"
using namespace interface;
#ifdef S10_SPLIT_DRIVERS
#include "s10_drivers.h"
#else
#include "hardware/s10_interface.hpp"
#include "dds_command_interface.hpp"
#endif
using namespace std::chrono_literals;
namespace fs = std::filesystem;
static void check(bool ok, const char* what) {
    if (!ok) throw std::runtime_error(what);
}
static void run(bool imu_lossy, bool joint_lossy, bool expect_incompatible) {
    MotionStateFeedback feedback;
#ifdef S10_SPLIT_DRIVERS
    auto robot = qw::drivers::make_robot();
    auto cmd = qw::drivers::make_command(RobotName::S10);
    qw::drivers::attach_node(cmd, robot);
#else
    auto robot = std::make_shared<S10Interface>("S10");
    auto cmd = std::make_shared<DdsCommandInterface>(RobotName::S10);
    cmd->SetNode(robot->get_node());
#endif
    cmd->SetMotionStateFeedback(&feedback);
    cmd->Start();
    auto node = robot->get_node();
    check(node->count_publishers("/s10_private_test/JOINTS_CMD") == 1, "command remap failed");
    check(node->count_subscribers("/s10_private_test/JOINTS_CMD") == 0, "unexpected consumer");
    auto imu_qos = rclcpp::QoS(10);
    auto joint_qos = rclcpp::QoS(10);
    if (imu_lossy) imu_qos.best_effort();
    if (joint_lossy) joint_qos.best_effort();
    auto p1 = node->create_publisher<drdds::msg::ImuData>("/IMU_DATA", imu_qos);
    auto p2 = node->create_publisher<drdds::msg::BatteryData>("/BATTERY_DATA", 10);
    auto p3 = node->create_publisher<drdds::msg::JointsData>("/JOINTS_DATA", joint_qos);
    auto p4 = node->create_publisher<drdds::msg::Steer>("/STEER", 10);
    auto p5 = node->create_publisher<std_msgs::msg::String>("/GAMEPAD_KEY", 10);
    rclcpp::executors::SingleThreadedExecutor exec;
    exec.add_node(node);
    auto matched=[&](){return p1->get_subscription_count()==1 && p2->get_subscription_count()==1 &&
        p3->get_subscription_count()==1 && p4->get_subscription_count()==1 && p5->get_subscription_count()==1;};
    for (int i=0;i<200 && !matched();++i) exec.spin_once(10ms);
    if (expect_incompatible) {
        check(p1->get_subscription_count()==0 && p3->get_subscription_count()==0 &&
              p2->get_subscription_count()==1 && p4->get_subscription_count()==1 &&
              p5->get_subscription_count()==1, "unexpected QoS negative control");
        cmd->Stop();
        exec.remove_node(node);
        std::cout << "PASS negative control: both Best Effort streams unmatched; all three controls matched" << std::endl;
        return;
    }
    check(matched(), "subscriptions missing");
    for(int t=1;t<=2;t++) {
        drdds::msg::ImuData imu;
        imu.header.stamp.sec=20+t;
        imu.data.roll=45*t; imu.data.acc_x=0.5*t; imu.data.omega_z=-0.25*t;
        drdds::msg::BatteryData battery;
        battery.data.resize(2); battery.data[0].battery_level=70+t;
        drdds::msg::JointsData joints;
        joints.header.stamp.sec=10+t;
        for(int i=0;i<16;i++){
            auto& v=joints.data.joints_data[i];
            v.status_word=100*t+i; v.motion_temp=i+t; v.driver_temp=i+2*t;
            v.velocity=i+t;
        }
        drdds::msg::Steer steer;
        steer.data.x=t*0.125f; steer.data.y=-t*0.25f; steer.data.yaw=t*0.0625f;
        std_msgs::msg::String key;
        key.data=t==1?"G20_KEY_R2":"G12_KEY_D";
        auto u=cmd->GetUserCommand();
        u->target_mode=0;
        for(int n=0;n<5;++n) {
            p1->publish(imu);p2->publish(battery);p3->publish(joints);p4->publish(steer);p5->publish(key);
            std::this_thread::sleep_for(15ms);
            exec.spin_some();
        }
        check(robot->GetBatteryData().at(0)==70+t, "battery");
        check(robot->GetDriverStatusWord().at(15)==100*t+15, "joints");
        check(robot->GetInterfaceTimeStamp()==10+t, "joint timestamp");
        for(int i=0;i<16;++i){
            check(robot->GetDriverStatusWord().at(i)==100*t+i, "joint status");
            check(robot->GetMotorTemperture()[i]==i+t && robot->GetDriverTemperture()[i]==i+2*t,"temperatures");
            check(std::abs(robot->GetJointVelocity()[i])==i+t,"joint velocity");
        }
        check(robot->GetImuTimestamp()==20+t && robot->GetImuAcc()[0]==0.5*t &&
            robot->GetImuOmega()[2]==-0.25*t && std::abs(robot->GetImuRpy()[0]-M_PI*t/4.)<0.00001,"IMU");
        check(u->forward_vel_scale==steer.data.x && u->side_vel_scale==steer.data.y &&
            u->turnning_vel_scale==steer.data.yaw, "steering");
        check(u->target_mode==uint8_t(RobotMotionState::JointDamping), "key");
        std::cout<<"PASS frame "<<t<<" IMU battery 16 joints steering "<<key.data<<std::endl;
    }
    cmd->Stop();
    auto u=cmd->GetUserCommand();
    check(!u->forward_vel_scale && !u->side_vel_scale && !u->turnning_vel_scale,"stop");
    exec.remove_node(node);
    std::cout<<"PASS stop and private command remap"<<std::endl;
}
int main() {
    check(fs::exists("/.dockerenv") && std::getenv("MI9_PRIVATE_PROBE"),"private test container required");
    for(const auto& dev: fs::directory_iterator("/sys/class/net"))
        check(dev.path().filename()=="lo","network must be disabled");
    const char* av[]={"probe","--ros-args",
        "-r","/JOINTS_CMD:=/s10_private_test/JOINTS_CMD",
        "-r","/JOINTS_DATA:=/s10_private_test/JOINTS_DATA",
        "-r","/IMU_DATA:=/s10_private_test/IMU_DATA",
        "-r","/BATTERY_DATA:=/s10_private_test/BATTERY_DATA",
        "-r","/STEER:=/s10_private_test/STEER",
        "-r","/GAMEPAD_KEY:=/s10_private_test/GAMEPAD_KEY"};
    rclcpp::init(sizeof(av)/sizeof(av[0]),av);
    const char *mode=std::getenv("S10_TEST_PUBLISHERS");
    std::string profile=mode?mode:"reliable";
    check(profile=="reliable" || profile=="both" || profile=="imu" ||
          profile=="joint" || profile=="negative","bad publisher profile");
    bool neg=profile=="negative";
    std::cout << "publishers=" << profile << std::endl;
    run(profile=="imu" || profile=="both" || neg,
        profile=="joint" || profile=="both" || neg,neg);
    rclcpp::shutdown();
}
