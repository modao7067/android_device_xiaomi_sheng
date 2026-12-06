#include "oreality.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(int argc, char **argv) {
  if (argc != 5)
    return 2;
  FILE *f = fopen(argv[1], "rb");
  void *hp = malloc(SHENG_OREALITY_HP_BYTES),
       *room = malloc(SHENG_OREALITY_ROOM_BYTES);
  if (!f || !hp ||
      fread(hp, 1, SHENG_OREALITY_HP_BYTES, f) != SHENG_OREALITY_HP_BYTES ||
      fgetc(f) != EOF)
    return 3;
  fclose(f);
  f = fopen(argv[2], "rb");
  if (!f ||
      fread(room, 1, SHENG_OREALITY_ROOM_BYTES, f) !=
          SHENG_OREALITY_ROOM_BYTES ||
      fgetc(f) != EOF)
    return 4;
  fclose(f);
  sheng_oreality *s = NULL;
  if (sheng_oreality_open(&s, hp, SHENG_OREALITY_HP_BYTES, room,
                          SHENG_OREALITY_ROOM_BYTES))
    return 5;
  FILE *source = fopen(argv[3], "rb");
  FILE *dest = fopen(argv[4], "wb");
  if (!source || !dest)
    return 6;
  int32_t in[960], out[960];
  while (1) {
    size_t n = fread(in, 4, 960, source);
    if (!n)
      break;
    if (n != 960)
      return 7;
    if (sheng_oreality_process(s, in, 960, out, 960))
      return 8;
    if (fwrite(out, 4, 960, dest) != 960)
      return 9;
  }
  fclose(source);
  fclose(dest);
  free(hp);
  free(room);
  return sheng_oreality_close(&s) != 0;
}
