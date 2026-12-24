#include <mach-o/dyld.h>
#include <limits.h>
#include <unistd.h>
#include <stdlib.h>
#include <stdio.h>
#include <libgen.h>

int main(int argc, char **argv) {
    char raw[PATH_MAX], path[PATH_MAX], worker[PATH_MAX];
    uint32_t size = sizeof(raw);
    if (_NSGetExecutablePath(raw, &size) || !realpath(raw, path)) return 1;
#if defined(__arm64__)
    const char *cpu = "arm64";
#else
    const char *cpu = "x86_64";
#endif
    int len = snprintf(worker, sizeof worker, "%s/../Resources/%s/Raadsmap", dirname(path), cpu);
    if (len < 0 || len >= sizeof worker) return 1;
    argv[0] = worker;
    execv(worker, argv);
    perror("Raadsmap");
    return 1;
}
