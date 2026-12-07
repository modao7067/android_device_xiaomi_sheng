// SPDX-License-Identifier: Apache-2.0
#include <stdio.h>
#include <unistd.h>

#include <string>
namespace dolby {
enum Port : int { Wired = 3, Bluetooth = 4, Usb = 5 };
class Profile {
   public:
    int getProfileId();
};
class DsContext {
   public:
    int getNumOfProfiles();
    Profile* getSelectedProfile();
    void setSelectedProfile(int);
    std::string getSelectedTuningDevice(Port);
    void setSelectedTuning(Port, std::string, bool);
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
    auto& managerInstance = manager();
    if (managerInstance.init() != 0) _exit(2);
    auto* context = managerInstance.getDsContext();
    if (!context || context->getNumOfProfiles() != 7) _exit(3);
    int original = context->getSelectedProfile()->getProfileId();
    for (auto port : {dolby::Wired, dolby::Bluetooth, dolby::Usb}) {
        const auto baseline = context->getSelectedTuningDevice(port);
        for (int id : {1, 2, 1}) {
            const char* name = id == 1 ? "super_bass" : "super_loudness";
            context->setSelectedProfile(id);
            context->setSelectedTuning(port, name, false);
            auto actual = context->getSelectedTuningDevice(port);
            int selected = context->getSelectedProfile()->getProfileId();
            dprintf(1, "port=%d profile=%d tuning=%s\n", port, selected, actual.c_str());
            if (selected != id || actual != name) _exit(4);
        }
        context->setSelectedTuning(port, baseline, false);
        context->setSelectedProfile(original);
        if (context->getSelectedTuningDevice(port) != baseline ||
            context->getSelectedProfile()->getProfileId() != original)
            _exit(5);
        dprintf(1, "restored port=%d profile=%d tuning=%s\n", port, original, baseline.c_str());
    }
    _exit(0);
}
