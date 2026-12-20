// Isolated test of the publisher factory and DDS type support.
// No robot, device, real network, state machine or motion loop.
#include <filesystem>
#include <cstdlib>
#include <chrono>
#include <iostream>
#include <stdexcept>
#include <rclcpp/rclcpp.hpp>
#include <drdds/msg/joints_data_cmd.hpp>
#ifdef S10_SPLIT_DRIVERS
#include "joint_publisher.hpp"
#endif
using namespace std::chrono_literals;
static void must(bool flag,const char* name) {
    if(!flag) throw std::runtime_error(name);
}
#if RCLCPP_VERSION_MAJOR == 28 && defined(S10_SPLIT_DRIVERS) && !defined(S10_STOCK_CALLBACKS)
namespace qw::drivers {
rclcpp::QoS configure_publisher_qos(
    const rclcpp::QosOverridingOptions& options,
    std::shared_ptr<rclcpp::node_interfaces::NodeParametersInterface> parameters,
    const std::string& topic, const rclcpp::QoS& qos);
}
#endif
static void check() {
    rclcpp::NodeOptions options;
    options.append_parameter_override("qos_overrides./s10_probe.publisher.depth", int64_t(17));
    auto n=std::make_shared<rclcpp::Node>("s10_override_probe",options);
    const rclcpp::QosOverridingOptions cfg({rclcpp::QosPolicyKind::Depth});
#if RCLCPP_VERSION_MAJOR == 28 && defined(S10_SPLIT_DRIVERS) && !defined(S10_STOCK_CALLBACKS)
    auto result=qw::drivers::configure_publisher_qos(
        cfg,n->get_node_parameters_interface(),"/s10_probe",rclcpp::QoS(10));
#else
    auto result=rclcpp::detail::declare_qos_parameters(
        cfg,*n,"/s10_probe",rclcpp::QoS(10),rclcpp::detail::PublisherQosParametersTraits{});
#endif
    must(result.depth()==17, "QoS override depth");
    std::cout<<"PASS publisher depth override 10 -> 17"<<std::endl;
    using Msg=drdds::msg::JointsDataCmd;
    const std::string local="/s10_private_test/unconnected_output";
    auto node=std::make_shared<rclcpp::Node>("isolated_publish_test");
    auto sink=std::make_shared<rclcpp::Node>("isolated_echo_test");
    must(!node->count_subscribers("/JOINTS_CMD"),"unexpected external topic");
    Msg sent;
    sent.header.frame_id=732;
    int seen=0;
    auto sub=sink->create_subscription<Msg>(local,10,[&](Msg::SharedPtr m){
        must(*m==sent,"payload mismatch");
        ++seen;
    });
    rclcpp::executors::SingleThreadedExecutor exec;
    exec.add_node(sink);
#ifdef S10_SPLIT_DRIVERS
    auto pub=qw::drivers::make_joint_publisher(node);
#else
    auto pub=node->create_publisher<Msg>("/JOINTS_CMD",10);
#endif
    for(int i=0;i<200 && sub->get_publisher_count()!=1;++i) exec.spin_once(10ms);
    must(sub->get_publisher_count()==1,"publisher missing");
    must(node->count_publishers(local)==1 && node->count_publishers("/JOINTS_CMD")==0,"topic remap failed");
#ifdef S10_SPLIT_DRIVERS
    qw::drivers::publish_joint_command(pub,sent);
#else
    pub->publish(sent);
#endif
    for(int i=0;i<200 && seen==0;++i) exec.spin_once(10ms);
    must(seen==1,"delivery failure");
    pub.reset();
    for(int i=0;i<200 && sub->get_publisher_count();++i) exec.spin_once(10ms);
    must(sub->get_publisher_count()==0,"publisher still alive");
    exec.remove_node(sink);
    std::cout<<"PASS private remap, one synthetic frame, payload equality, publisher teardown"<<std::endl;
}
int main(){
    must(std::filesystem::exists("/.dockerenv") && std::getenv("MI9_PRIVATE_PROBE"),"private container required");
    for(auto& dev:std::filesystem::directory_iterator("/sys/class/net"))
        must(dev.path().filename()=="lo","loopback only");
    const char* av[]={"probe","--ros-args","-r","/JOINTS_CMD:=/s10_private_test/unconnected_output"};
    rclcpp::init(4,av);check();rclcpp::shutdown();
}
