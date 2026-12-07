/* One normal 48 kHz USB headset output with a single Mi Music client. */
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <resolv.h>

enum { headset = 0x04000000, headphone_mid = 0x1000a101,
       scene_pid = 0x1000a109, auto_pid = 0x1000a113, headset_acdb = 10 };
static _Alignas(16) unsigned char platform[0x100], device[0x530],
    usecase[0x60], stream[0x2290], package[80], route[24];
static unsigned step;
extern void parsed_request(void *, uint32_t *, uint32_t, uint32_t, uint32_t);

static void pointer(void *at, void *value) { memcpy(at, &value, sizeof(value)); }
static void word(void *at, uint32_t value) { memcpy(at, &value, sizeof(value)); }
static void list(unsigned char *head, unsigned char *item) {
    pointer(head, item);
    pointer(head + 8, item);
    pointer(item, head);
    pointer(item + 8, head);
}

static int calibration(const uint32_t *cal, const uint32_t *scene, int len) {
    assert(len == 4 && cal[3] == headset_acdb && cal[9] == headphone_mid);
    printf("cal %u %x %x %u\n", step, cal[9], cal[10], *scene);
    return 0;
}

int transport(const uint32_t *request) {
    unsigned char payload[8];
    assert(request[1] == headset && request[4] == 48000);
    assert(request[5] == headphone_mid && request[6] == headphone_mid);
    assert(request[7] == auto_pid);
    assert(b64_pton((const char *)(request + 9), payload, sizeof(payload)) == 4);
    uint32_t scene;
    memcpy(&scene, payload, sizeof(scene));
    printf("route %u %x %x %x %u\n", step, request[1], request[6], request[7], scene);
    parsed_request(platform, &scene, request[7], request[6], headset_acdb);
    return 0;
}

int main(int argc, char **argv) {
    pointer(platform, device);
    pointer(platform + 0xe0, calibration);
    list(device + 0x260, usecase);           /* primary playback usecase 0 */
    pointer(usecase + 0x58, stream);
    word(stream + 0x218, 48000);
    list(stream + 0x228, route);
    word(route + 0x10, headset);
    list(stream + 0x2278, package);
    strcpy((char *)package + 0x10, "com.miui.player");
    assert(argc == 4);
    for (step = 0; step < 3; ++step) {
        uint32_t scene = strtoul(argv[step + 1], NULL, 10);
        parsed_request(platform, &scene, scene_pid, headphone_mid, headset_acdb);
        uint32_t automatic;
        memcpy(&automatic, device + 0x528, sizeof(automatic));
        printf("state %u %u %u\n", step, scene, automatic);
    }
    return 0;
}
