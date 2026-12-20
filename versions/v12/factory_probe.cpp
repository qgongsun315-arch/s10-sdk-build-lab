// Offline policy replay only: no ROS node, actuators, sockets or motion commands.
#include <unordered_map>
#include <cmath>
#include <cstdio>
#include <stdexcept>
#include "policy_runner_base.hpp"
namespace qw::drivers {
std::shared_ptr<PolicyRunnerBase> make_policy(const std::string& path);
}

int main(int argc, char** argv) {
    if (argc != 3) return 2;
    auto holder = qw::drivers::make_policy(argv[1]);
    auto& policy = *holder;
    policy.OnEnter();
    const bool edited = std::string(argv[2]) == "edited";
    const bool distinct = std::string(argv[2]) == "distinct";
    const float kp[4] = {81.f, 79.f, 83.f, 0.f};
    const float kd[4] = {2.1f, 1.9f, 2.3f, 0.8f};
    RobotBasicState state;
    UserCommand command{};
    for (int step = 0; step < 180; ++step) {
        for(int i = 0; i < 16; ++i) {
            state.joint_pos(i) = 0.1f * std::sin(0.03f * (step+i));
            state.joint_vel(i) = 0.05f * std::cos(0.04f * (step+i));
        }
        state.base_omega(0) = 0.02f * std::sin(0.02f * step);
        command.forward_vel_scale = step > 60 ? 0.1f : 0.f;
        auto action = policy.getRobotAction(state, command);
        const auto mat = action.ConvertToMat();
        if (mat.rows()!=16 || mat.cols()!=5 || !mat.allFinite()) return 3;
        for (int i=0;i<16;++i) {
            const bool wheel = i % 4 == 3;
            const float expectedKp = (distinct ? kp[i%4] : (wheel ? 0.f : (edited?81.f:80.f))) * (step<150?0.2f+0.8f*(step/150.f):1.f);
            const float expectedKd = (distinct ? kd[i%4] : (wheel ? 0.8f : (edited?2.1f:2.f))) * (step<150?1.5f:1.f);
            if(std::abs(action.kp(i)-expectedKp)>0.00003f || std::abs(action.kd(i)-expectedKd)>0.00001f) return 4;
            for(int j=0;j<5;++j) std::printf("%a ",static_cast<double>(mat(i,j)));
            std::puts("");
        }
    }
}
