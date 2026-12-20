// Optional regression test. No S10 node or device, local synthetic string only.
#include <filesystem>
#include <stdexcept>
#include <cstdlib>
#include <chrono>
#include <rclcpp/rclcpp.hpp>
#include <std_msgs/msg/string.hpp>
#ifdef S10_SPLIT_DRIVERS
#include "sub_keys.hpp"
#endif
using namespace std::chrono_literals;
static void require(bool value, const char* msg) {
    if (!value) throw std::runtime_error(msg);
}
static void run(bool enabled) {
    auto node = std::make_shared<rclcpp::Node>("offline_statistics",
        rclcpp::NodeOptions().enable_topic_statistics(enabled));
    const auto original=node->count_publishers("/s10_private_test/metrics");
    int count=0;
    auto receive = [&](std_msgs::msg::String::SharedPtr value) {
        require(value->data=="s10-test","wrong payload");
        ++count;
    };
#ifdef S10_SPLIT_DRIVERS
    auto sub = qw::drivers::subscribe_keys(node, receive);
#else
    auto sub = node->create_subscription<std_msgs::msg::String>("/GAMEPAD_KEY",10,receive);
#endif
    auto pub = node->create_publisher<std_msgs::msg::String>("/GAMEPAD_KEY",10);
    rclcpp::executors::SingleThreadedExecutor exec;
    exec.add_node(node);
    for(int i=0;i<200 && !pub->get_subscription_count();++i) exec.spin_once(10ms);
    require(pub->get_subscription_count()==1,"subscriber not matched");
    require(sub->get_actual_qos().depth()==10,"depth changed");
    const auto now=node->count_publishers("/s10_private_test/metrics");
    std::cout<<"enabled="<<enabled<<" statistics publishers before="<<original<<" after="<<now<<std::endl;
    require(now==original+size_t(enabled),"statistics publisher count did not change as expected");
    std_msgs::msg::String data;
    data.data="s10-test";
    pub->publish(data);
    for(int i=0;i<200 && count==0;++i) exec.spin_once(10ms);
    require(count==1,"wrong count");
    std::cout<<"PASS statistics="<<enabled<<" depth=10 payloads=1\n";
    exec.remove_node(node);
}
int main() {
    require(std::filesystem::exists("/.dockerenv") && std::getenv("MI9_PRIVATE_PROBE"),"private Docker required");
    for(auto& item:std::filesystem::directory_iterator("/sys/class/net"))
        require(item.path().filename()=="lo","no networking permitted");
    const char* args[]={"probe","--ros-args","-r","/GAMEPAD_KEY:=/s10_private_test/input",
                                          "-r","/statistics:=/s10_private_test/metrics"};
    rclcpp::init(sizeof(args)/sizeof(args[0]),args);
    run(false);
    run(true);
    rclcpp::shutdown();
}
