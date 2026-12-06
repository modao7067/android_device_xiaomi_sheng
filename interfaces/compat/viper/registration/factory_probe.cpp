// Read-only factory ABI probe. The factory itself discovers the registry and
// loads the libraries.
#include <dlfcn.h>
#include <media/EffectsFactoryApi.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>

static void require(bool ok, const char* stage) {
  if (!ok) {
    fprintf(stderr, "failed: %s\n", stage);
    exit(1);
  }
}
int main(int argc, char** argv) {
  const bool speakerOnly = argc == 2 && !strcmp(argv[1], "speaker-only");
  require(argc == 1 || speakerOnly, "arguments");
  auto* lib = dlopen("libeffects.so", RTLD_NOW | RTLD_LOCAL);
  if (!lib) {
    fprintf(stderr, "%s\n", dlerror());
    return 1;
  }
  auto count = reinterpret_cast<decltype(&EffectQueryNumberEffects)>(
      dlsym(lib, "EffectQueryNumberEffects"));
  auto query = reinterpret_cast<decltype(&EffectQueryEffect)>(
      dlsym(lib, "EffectQueryEffect"));
  auto create =
      reinterpret_cast<decltype(&EffectCreate)>(dlsym(lib, "EffectCreate"));
  auto release =
      reinterpret_cast<decltype(&EffectRelease)>(dlsym(lib, "EffectRelease"));
  require(count && query && create && release, "factory exports");
  const effect_uuid_t ids[] = {{0x1cb8702a,
                                0x68e8,
                                0x4e11,
                                0x9f0a,
                                {0x5d, 0x0c, 0x08, 0xf9, 0xa5, 0xb7}},
                               {0x90380da3,
                                0x8536,
                                0x4744,
                                0xa6a3,
                                {0x57, 0x31, 0x97, 0x0e, 0x64, 0x0f}}};
  unsigned matches[2]{}, total = 0;
  require(count(&total) == 0, "enumerate");
  for (unsigned i = 0; i < total; ++i) {
    effect_descriptor_t d{};
    require(query(i, &d) == 0, "query");
    for (unsigned j = 0; j < 2; ++j)
      if (!memcmp(&ids[j], &d.uuid, sizeof(d.uuid))) {
        ++matches[j];
        effect_handle_t h{};
        require(!create(&ids[j], 1, 1, &h) && h, "create");
        require(!release(h), "release");
        printf("enumerated, created, released %s\n", d.name);
      }
  }
  require(matches[0] == (speakerOnly ? 0u : 1u) && matches[1] == 1,
          "one instance of each descriptor");
}
