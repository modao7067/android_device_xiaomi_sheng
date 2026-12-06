/* SPDX-License-Identifier: Apache-2.0 */
/* Only the worker exports these symbols. Preserve the stock parser and bytes. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static void *(*read_xml)(const char *, const char *, int);
static const char xml[] = "etc/audio/audio_hvs_config.xml";
static const char hrtf[] = "etc/audio/hrtfConfig.bin";
static const char reverb[] = "etc/audio/reverbConfig.bin";

int hvs_assets_open(void) {
    if (access(xml, R_OK) || access(hrtf, R_OK) || access(reverb, R_OK)) return -1;
    void *parser = dlopen("libxml2.z.so", RTLD_NOW | RTLD_LOCAL);
    if (!parser) return -1;
    read_xml = dlsym(parser, "xmlReadFile");
    return read_xml ? 0 : -1;
}

void *xmlReadFile(const char *path, const char *encoding, int options) {
    if (path && !strcmp(path, "/vendor/etc/audio/audio_hvs_config.xml")) path = xml;
    return read_xml(path, encoding, options);
}

FILE *fopen(const char *path, const char *mode) {
    FILE *(*open_file)(const char *, const char *) = dlsym(RTLD_NEXT, "fopen");
    if (!strcmp(path, "/vendor/etc/audio/hrtfConfig.bin")) path = hrtf;
    else if (!strcmp(path, "/vendor/etc/audio/reverbConfig.bin")) path = reverb;
    return open_file ? open_file(path, mode) : NULL;
}
