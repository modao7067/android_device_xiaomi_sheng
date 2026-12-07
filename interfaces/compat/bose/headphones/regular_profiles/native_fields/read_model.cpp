// SPDX-License-Identifier: Apache-2.0
// Read the stock model independently of the AudioEffect command adapter.
#include <stdio.h>
#include <unistd.h>
#include <vector>

namespace dolby {
enum Port : int {};
enum Endpoint : int {};
enum Parameter : int { IeqAmount = 39, VolmaxBoost = 96 };
class Profile {
  public:
    int getProfileId();
};
class ProfileEndpoint {
  public:
    long getId();
    Endpoint getEndpoint();
};
class DsContext {
  public:
    int getNumOfProfiles();
    Profile* getSelectedProfile();
    ProfileEndpoint* getSelectedProfileEndpoint(Port);
    ProfileEndpoint* getProfileEndpoint(int, Endpoint);
    const std::vector<int>& getProfileParameter(int, Endpoint, Parameter);
};
class DsContextManager {
  public:
    int init();
    DsContext* getDsContext();
};
}  // namespace dolby
extern dolby::DsContextManager& manager() asm(
    "_ZN7android9SingletonIN5dolby16DsContextManagerEE11getInstanceEv");

extern "C" void _start() {
    auto& instance = manager();
    if (instance.init() != 0) _exit(2);
    auto* context = instance.getDsContext();
    if (!context || context->getNumOfProfiles() != 9 ||
        context->getSelectedProfile()->getProfileId() != 0) _exit(3);
    for (int port : {0, 1, 3}) {
        auto* selected = context->getSelectedProfileEndpoint(static_cast<dolby::Port>(port));
        if (!selected) _exit(4);
        auto endpoint = selected->getEndpoint();
        auto* row = context->getProfileEndpoint(2, endpoint);
        if (!row) _exit(5);
        auto& ieq = context->getProfileParameter(2, endpoint, dolby::IeqAmount);
        auto& boost = context->getProfileParameter(2, endpoint, dolby::VolmaxBoost);
        if (ieq.size() != 1 || boost.size() != 1) _exit(6);
        dprintf(1, "%d %ld %d %d\n", port, row->getId(), ieq.front(), boost.front());
    }
    _exit(0);
}
