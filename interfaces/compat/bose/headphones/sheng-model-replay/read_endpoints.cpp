// SPDX-License-Identifier: Apache-2.0
#include <stdio.h>
#include <unistd.h>
#include <vector>

namespace dolby {
enum Port : int { Wired = 3 };
enum Endpoint : int {};
// DatabaseHelper::initParameterNameMap in the pinned sheng service binary.
enum Parameter : int { DialogAmount = 25, IeqAmount = 39, VirtualBass = 77, Volmax = 96 };
class Profile {
  public:
    int getProfileId();
};
class ProfileEndpoint {
  public:
    long getId();
    int getProfileId();
    Endpoint getEndpoint();
    int getSelectedIeqPreset();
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
    if (!context || context->getNumOfProfiles() != 11) _exit(3);
    auto active = [&]() { return context->getSelectedProfile()->getProfileId(); };
    if (active() != 0) _exit(4);
    auto* wired = context->getSelectedProfileEndpoint(dolby::Wired);
    if (!wired || wired->getProfileId() != 0) _exit(5);
    const auto headphone = wired->getEndpoint();
    dprintf(1, "active=%d wired_endpoint=%d\n", active(), int(headphone));
    for (int id : {9, 10}) {
        auto* row = context->getProfileEndpoint(id, headphone);
        if (!row || row->getProfileId() != id || row->getEndpoint() != headphone) _exit(6);
        dprintf(1, "profile=%d row=%ld selected_ieq_preset_id=%d", id, row->getId(),
                row->getSelectedIeqPreset());
        struct Field { dolby::Parameter parameter; const char* name; };
        for (auto field : {Field{dolby::IeqAmount, "ieq_amount"},
                           Field{dolby::DialogAmount, "dialog_enhancer_amount"},
                           Field{dolby::VirtualBass, "virtual_bass_enable"},
                           Field{dolby::Volmax, "volmax_boost"}}) {
            const auto& values = context->getProfileParameter(id, headphone, field.parameter);
            if (values.size() != 1) _exit(7);
            dprintf(1, " %s=%d", field.name, values.front());
        }
        dprintf(1, " active=%d\n", active());
        if (active() != 0) _exit(8);
    }
    _exit(0);
}
