// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <string>

namespace sheng::stylus {
// A directory lock serializes hardware ownership across service lifetimes.
// Only a fully published record is eligible for driver-verified recovery.
class PenLeaseJournal {
  public:
    explicit PenLeaseJournal(const std::string& directory);
    ~PenLeaseJournal();
    bool blocked() const { return blocked_; }
    bool begin(int type);
    int interruptedType() const { return interruptedType_; }
    bool recordLegacyType(int type);
    bool finishRecovery();
    bool finish();
  private:
    bool publish(int type);
    int directory_ = -1;
    int interruptedType_ = -1;
    bool blocked_ = true, owned_ = false;
};
}  // namespace sheng::stylus
