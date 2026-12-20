// Compare the compiled protocol entry to the frozen V13 call to the public parser.
// Build with the same headers, gain object and archive as the SDK's JSON check.
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
#include "json.hpp"
using json = nlohmann::json;
namespace qw::drivers {
bool ParseJson(const char*, int, json&, int&, int&, json&);
std::string dump_reply(const json&);
}
namespace {
bool legacy_parse(const char* buf, int len, json& document, int& type, int& command, json& items) {
    if (!buf || len == 0) return false;

    try {
        document = json::parse(buf, buf + len);

        if (!document.is_object() || !document.contains("PatrolDevice"))
            throw std::runtime_error("No PatrolDevice");

        json& root = document["PatrolDevice"];
        if (!root.is_object()) throw std::runtime_error("PatrolDevice not object");

        if (!root.contains("Items")) throw std::runtime_error("No Items");

        items = root["Items"];

        if (!root.contains("Type") || !root.contains("Command")) throw std::runtime_error("No Type/Command");

        if (!root["Type"].is_number_integer() || !root["Command"].is_number_integer())
            throw std::runtime_error("Type/Command not Int");

        type = root["Type"].get<int>();
        command = root["Command"].get<int>();

    } catch (const json::parse_error& e) {
        std::cerr << "JSON Parse Error: " << e.what() << std::endl;
        return false;
    } catch (const std::exception& e) {
        std::cerr << "JSON Logic Error: " << e.what() << std::endl;
        return false;
    }
    return true;
}
struct ErrorCapture {
    std::ostringstream buffer;
    std::streambuf *saved;
    ErrorCapture(): saved(std::cerr.rdbuf(buffer.rdbuf())) {}
    ~ErrorCapture(){std::cerr.rdbuf(saved);}
};
struct Sample {
    int type = -901, command = -902;
    json document = "document sentinel";
    json items = "items sentinel";
    std::string errors;
    bool success = false;
};
using Parse = decltype(&legacy_parse);
Sample observe(Parse parse,const char* buf, int len) {
    Sample x;
    ErrorCapture sink;
    x.success=parse(buf,len,x.document,x.type,x.command,x.items);
    x.errors=sink.buffer.str();
    return x;
}
int passed=0, accepted=0;
void one(const char* buf,int len) {
    auto ref=observe(legacy_parse,buf,len);
    auto test=observe(qw::drivers::ParseJson,buf,len);
    if(ref.success!=test.success || ref.type!=test.type || ref.command!=test.command ||
       ref.errors!=test.errors || ref.document.dump()!=test.document.dump() ||
       ref.items.dump()!=test.items.dump() || ref.document.type()!=test.document.type() ||
       ref.items.type()!=test.items.type() ||
       ref.document.dump()!=qw::drivers::dump_reply(test.document)) {
        throw std::runtime_error("V13 JSON difference at case "+std::to_string(passed));
    }
    ++passed;
    if(test.success) ++accepted;
}
void one(const std::string& s){one(s.data(),static_cast<int>(s.size()));}
std::string frame(const std::string& item) {
    return R"({"PatrolDevice":{"Type":1048577,"Command":1048578,"Items":)"+item+"}}";
}
void verify_equivalence(){
    one(nullptr,0);
    one(nullptr,8);
    std::vector<std::string> corpus={
        "", "  ", "{}", "[]", "42", "true", "null", "[", "{", "}", "false", "1e999",
        R"({"PatrolDevice":false})", R"({"PatrolDevice":null})",
        R"({"PatrolDevice":{"Type":1,"Command":2}})",
        R"({"PatrolDevice":{"Type":3,"Items":4}})",
        R"({"PatrolDevice":{"Type":1,"Command":false,"Items":[]}})",
        R"({"PatrolDevice":{"Type":1.0,"Command":0,"Items":null}})",
        R"({"PatrolDevice":{"Type":"1","Command":2,"Items":"partially assigned"}})",
        R"({"PatrolDevice":{"Type":-2147483648,"Command":2147483647,"Items":[]}})",
        R"({"PatrolDevice":{"Type":18446744073709551615,"Command":0,"Items":{}}})",
        R"({"PatrolDevice":{"Type":1,"Type":2,"Command":3,"Items":{"X":1,"X":2}}})",
        R"({"PatrolDevice":{"Type":1,"Command":3,"Items":{}}, "PatrolDevice":0})",
        R"({"PatrolDevice":{"Type":0,"Command":0,"Items":{"KeyList":["G12_KEY_A","G12_KEY_D"]}}})",
        R"({"PatrolDevice":{"Type":0,"Command":0,"Items":{"X":0.5, "Y":-0.5, "Yaw":1e-5}}})"
    };
    const std::string good=frame(R"({"X":1.25,"Y":-0.5,"Yaw":0,"KeyList":["A","B"],"nested":[true,false,null,{}]})");
    for(const auto& s:corpus) one(s);
    for(const auto& v:{"[]","{}", "0","null", "false", "-0.0","-5e-324", "1e309",
                       R"("hello")",R"("a\u0000b")",R"("\ud83d\ude00")",R"("\ud800")",
                       R"("\udc00")",R"("\xZZ")","[1,]", "/*x*/ []", "01", "+0"}) one(frame(v));
    one(std::string("\xef\xbb\xbf")+good);
    one(std::string("\xef\xbb")+good);
    one(good+good);
    one(good+"\r\n\t ");
    one(good+std::string("\0ignored",8));
    one(frame(std::string("\"")+char(0xff)+"\""));
    one(frame(std::string(128,'[')+"null"+std::string(128,']')));
    for(int n=0;n<=static_cast<int>(good.size());++n) one(good.data(),n);
    for(std::size_t i=0;i<good.size();++i) {
        for(unsigned code:{0u,10u,34u,43u,45u,48u,58u,92u,127u,128u,255u}) {
            auto mut=good;
            mut[i]=static_cast<char>(code);
            one(mut);
        }
    }
    if(accepted<10 || passed-accepted<100) throw std::runtime_error("Insufficient JSON coverage");
    std::cout << "PASS JSON differential " << passed << " cases (" << accepted
              << " accepted), DOM, outputs, partial state, exact diagnostics and reply serialization\n";
}
}
static bool check(const std::string& s) {
    int type=-1,command=-1;
    json root,items;
    if(!qw::drivers::ParseJson(s.data(),int(s.size()),root,type,command,items)) return false;
    if(type!=16 || command!=20 || items.at("X")!=0.5) throw std::runtime_error("unexpected data");
    return true;
}
int main() {
    verify_equivalence();
    if(!check(R"({"PatrolDevice":{"Type":16,"Command":20,"Items":{"X":0.5}}})")) return 1;
    for (const char* bad:{"{","{}",R"({"PatrolDevice":{"Type":16,"Command":20}})",
            R"({"PatrolDevice":{"Type":"16","Command":20,"Items":{}}})"}) {
        if(check(bad)) return 2;
    }
    std::cout<<"PASS controller JSON: 1 valid payload, 4 rejected as expected\n";
}
