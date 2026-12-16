#include "probe.pb.h"

#include <iostream>
#include <string>

int main() {
    GOOGLE_PROTOBUF_VERIFY_VERSION;
    fleet::Probe message;
    if (!message.ParseFromIstream(&std::cin)) return 1;
    if (message.id() != 150 || message.name() != "igcc") return 2;
    message.set_name("round trip");
    message.set_id(65537);
    std::string encoded;
    if (!message.SerializeToString(&encoded)) return 3;
    fleet::Probe decoded;
    if (!decoded.ParseFromString(encoded) || decoded.name() != message.name()
        || decoded.id() != message.id()) return 4;
    encoded.pop_back();
    if (decoded.ParseFromString(encoded)) return 5;
    std::cout << "protobuf wire format and generated C++ OK\n";
}
