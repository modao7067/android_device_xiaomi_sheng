/* SPDX-License-Identifier: Apache-2.0 */
#include "direct.h"
#include <stdio.h>
int main(void) {
    struct sheng_histen_direct *s = NULL;
    int rc = sheng_histen_direct_open(&s);
    fprintf(stderr, "open=%d\n", rc);
    unsigned blocks = 0;
    float buf[480];
    while (!rc) {
        size_t n = fread(buf, 1, sizeof(buf), stdin);
        if (!n && feof(stdin)) break;
        if (n != sizeof(buf)) { rc = 2; break; }
        rc = sheng_histen_direct_process(s, buf, buf);
        if (!rc && fwrite(buf, 1, sizeof(buf), stdout) != sizeof(buf)) rc = 3;
        if (!rc) ++blocks;
    }
    if (fflush(stdout)) rc = 4;
    fprintf(stderr, "blocks=%u frames=%u rc=%d\n", blocks, blocks * 240, rc);
    sheng_histen_direct_close(s);
    return rc != 0;
}
