/* SPDX-License-Identifier: Apache-2.0 */
/* Process-local implementation of the OHOS config-file locator.
 * Only resolve the SWS inputs observed in the successful factory run. */
extern int strcmp(const char *, const char *);
extern int snprintf(char *, unsigned long, const char *, ...);
char *GetOneCfgFile(const char *key, char *out, unsigned int cap) {
    static const char *const paths[] = {
        "etc/audio/sws/audio_histen_config.xml", "etc/audio/sws/lph_config.prm",
        "etc/audio/sws/sur_config.prm", "etc/audio/sws/teh_config.prm",
        "etc/audio/sws/reb_config.prm", "etc/audio/sws/tws_config.prm",
        "etc/audio/sws/hvs_hrtf_config.prm", "etc/audio/sws/hvs_er_config.prm",
        "etc/audio/sws/hvs_reb_config.prm"
    };
    if (!key || !out || !cap) return 0;
    for (unsigned i=0; i<sizeof(paths)/sizeof(paths[0]); i++) {
        if (!strcmp(key, paths[i])) {
            int n=snprintf(out, cap, "./%s", paths[i]);
            return n>=0 && (unsigned)n<cap ? out : 0;
        }
    }
    return 0;
}
