// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <hardware/audio_effect.h>

#include <atomic>
#include <chrono>
#include <cstdint>

namespace cure_endpoint {
constexpr int32_t kEvidence = 0x53484301;
constexpr int32_t kGeneration = 0x53484302;
using Clock = std::chrono::steady_clock;
constexpr auto kLease = std::chrono::seconds(3);

// Android native-endian words. The route controller resolves category and CoD
// for this exact address on the single selected MEDIA output.
struct Evidence {
  uint32_t version, generation, outputs, internalType;
  uint32_t category, deviceClass, addressHi24, addressLo24;
};
static_assert(sizeof(Evidence) == 32);

inline uint32_t nextGeneration() {
  static std::atomic<uint32_t> serial{0};
  uint32_t value;
  do {
    value = serial.fetch_add(1, std::memory_order_relaxed) + 1;
  } while (!value);
  return value;
}

inline bool valid(const Evidence& e, uint32_t generation) {
  if (e.version != 1 || e.generation != generation || e.outputs != 1 ||
      e.internalType != AUDIO_DEVICE_OUT_BLUETOOTH_A2DP ||
      e.addressHi24 > 0xffffff || e.addressLo24 > 0xffffff ||
      (!e.addressHi24 && !e.addressLo24) ||
      (e.addressHi24 == 0xffffff && e.addressLo24 == 0xffffff) ||
      (e.addressHi24 == 0x020000 && !e.addressLo24))
    return false;
  // Explicit headphone category, or UNKNOWN with positive Bluetooth evidence.
  // Reject conflicting or ambiguous classifications. Zero means CoD
  // unavailable.
  bool headsetClass = e.deviceClass == 0x0404 || e.deviceClass == 0x0418;
  return (e.category == 3 && (!e.deviceClass || headsetClass)) ||
         (e.category == 0 && headsetClass);
}
}  // namespace cure_endpoint
