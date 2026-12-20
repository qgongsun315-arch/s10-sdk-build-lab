#include <iostream>
#include <stdexcept>
#include "json.hpp"
using json = nlohmann::json;
namespace qw::drivers {
bool ParseJson(const char*, int, json&, int&, int&, json&);
}
static bool check(const std::string& s) {
    int type=-1,command=-1;
    json root,items;
    if(!qw::drivers::ParseJson(s.data(),int(s.size()),root,type,command,items)) return false;
    if(type!=16 || command!=20 || items.at("X")!=0.5) throw std::runtime_error("unexpected data");
    return true;
}
int main() {
    if(!check(R"({"PatrolDevice":{"Type":16,"Command":20,"Items":{"X":0.5}}})")) return 1;
    for (const char* bad:{"{","{}",R"({"PatrolDevice":{"Type":16,"Command":20}})",
            R"({"PatrolDevice":{"Type":"16","Command":20,"Items":{}}})"}) {
        if(check(bad)) return 2;
    }
    std::cout<<"PASS controller JSON: 1 valid payload, 4 rejected as expected\n";
}
