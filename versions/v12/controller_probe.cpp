// Offline validation of the hand controller's state checks. No UDP or robot interface is instantiated.
#include <climits>
#include <cstring>
#include <iostream>
#include <stdexcept>
#include <string>
#include "custom_types.h"
using namespace types;
#include "user_command_interface.h"
using namespace interface;
#include "gamepad_interface.hpp"

static void require(bool valid) {
    if (!valid) throw std::runtime_error("controller case failed");
}
int main() {
    MotionStateFeedback fb;
    GamepadInterface pad(RobotName::S10);
    pad.SetMotionStateFeedback(&fb);
    auto send=[&](int type,const json& items,int expect,int command=1048578) {
        json message={{"PatrolDevice",{{"Type",type},{"Command",command},{"Items",items}}}};
        auto text=message.dump();
        DataInfo frame{};
        frame.ip="offline";
        frame.buffer=text.data();
        frame.len=text.size();
        std::string result;
        require(pad.ParseData(frame,result));
        // The upstream axis handler returns no response on success.
        if (type==1048577 && expect==0) {
            require(result.empty());
            return;
        }
        auto response=json::parse(result).at("PatrolDevice");
        require(response.at("Type")==type && response.at("Command")==command);
        require(response.contains("Time") && response.at("Time").is_string());
        if(expect==1) require(response.at("Items").at("ErrorMessage")=="Unknown command");
        require(response.at("Items").at("ErrorCode")==expect);
    };
    auto* state=pad.GetUserCommand();
    const int wait=WaitingForStand, stand=StandingUp, down=LieDown, rl=RLControlMode, damp=JointDamping;
    // Check both sides of every state-dependent key guard.
    struct Case {int from; const char* key; int to;};
    Case cases[]={{wait,"C",stand},{down,"C",stand},{rl,"C",-1},
                  {stand,"A",rl},{wait,"A",-1},{stand,"B",down},{rl,"B",down},
                  {wait,"B",-1},{stand,"D",damp},{down,"D",damp},{wait,"unknown",-1}};
    for(auto& c:cases) {
        fb.UpdateCurrentState(c.from);
        state->target_mode=255;
        send(1048581,{{"KeyList",json::array({std::string("G12_KEY_")+c.key})}},0);
        require(state->target_mode==(c.to<0 ? 255 : c.to));
    }
    send(1048577,{{"X",0.125},{"Y",-0.25},{"Yaw",0.0625}},0);
    require(state->forward_vel_scale==0.125f && state->side_vel_scale==-0.25f && state->turnning_vel_scale==0.0625f);
    send(1048577,{{"X",0.0}},2);
    send(0,json::object(),1);
    send(1048676,json::object(),0,5);
    send(1048676,json::object(),0,5);
    send(1048676,json::object(),1,1048578);
    send(1048577,json::object(),1,5);
    send(1048581,json::object(),1,5);
    fb.UpdateCurrentState(StandingUp);
    send(1048581,{{"KeyList",json::array({"G12_KEY_A","invalid","G12_KEY_D"})}},0);
    require(state->target_mode==JointDamping);
    std::cout<<"PASS heartbeat, mismatched command IDs, envelope fields and ordered keys\n";
    std::cout<<"PASS 11 state/key cases, axis values, missing fields and unknown command\n";
}
