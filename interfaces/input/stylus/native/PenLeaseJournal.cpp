// SPDX-License-Identifier: Apache-2.0
#include "PenLeaseJournal.h"
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <cstdio>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

namespace sheng::stylus {
namespace {
constexpr char kFocus[] = "sheng-stylus-connection-intent-v2 3\n";
constexpr char kPro[] = "sheng-stylus-connection-intent-v2 8\n";
constexpr char kLegacy[] = "sheng-stylus-connection-intent-v1\n";
}
PenLeaseJournal::PenLeaseJournal(const std::string& directory) {
    directory_ = open(directory.c_str(), O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (directory_ < 0 || flock(directory_, LOCK_EX | LOCK_NB) < 0) return;
    const int fd = openat(directory_, "lease", O_RDONLY | O_NONBLOCK | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0) { blocked_ = errno != ENOENT; return; }
    struct stat st{};
    char text[64];
    if (fstat(fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_nlink == 1 && st.st_size >= 0 && static_cast<size_t>(st.st_size) < sizeof(text)) {
        const ssize_t n = read(fd, text, sizeof(text));
        if (n == sizeof(kFocus)-1 && !memcmp(text, kFocus, n)) interruptedType_ = 3;
        if (n == sizeof(kPro)-1 && !memcmp(text, kPro, n)) interruptedType_ = 8;
        if (n == sizeof(kLegacy)-1 && !memcmp(text, kLegacy, n)) interruptedType_ = 0;
    }
    close(fd);
}
PenLeaseJournal::~PenLeaseJournal() { if (directory_ >= 0) close(directory_); }
bool PenLeaseJournal::begin(int type) {
    if ((type != 3 && type != 8) || blocked_ || owned_) return false;
    owned_ = publish(type);
    blocked_ = !owned_;
    return owned_;
}
bool PenLeaseJournal::recordLegacyType(int type) {
    if (interruptedType_ != 0 || (type != 3 && type != 8) || !publish(type)) return false;
    interruptedType_ = type;
    return true;
}
bool PenLeaseJournal::publish(int type) {
    const int fd = openat(directory_, "lease.next", O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW | O_CLOEXEC, 0600);
    if (fd < 0) return false;
    const char* record = type == 3 ? kFocus : kPro;
    const ssize_t size = strlen(record);
    bool saved = write(fd, record, size) == size && fsync(fd) == 0;
    close(fd);
    if (saved) saved = renameat(directory_, "lease.next", directory_, "lease") == 0 && fsync(directory_) == 0;
    return saved;
}
bool PenLeaseJournal::finish() {
    if (!owned_) return !blocked_;
    if (unlinkat(directory_, "lease", 0) != 0 || fsync(directory_) != 0) {
        blocked_ = true; return false;
    }
    owned_ = false;
    return true;
}
bool PenLeaseJournal::finishRecovery() {
    if (interruptedType_ < 0) return false;
    owned_ = true;
    if (!finish()) return false;
    interruptedType_ = -1;
    blocked_ = false;
    return true;
}
}  // namespace sheng::stylus
