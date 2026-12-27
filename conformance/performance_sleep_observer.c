/* Test-only observation of native sleeps. Never changes sleep behavior. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>

static void observe(const char *api, const struct timespec *req, int flags) {
    const char *path = getenv("PY4CL3_HOSTILE_SLEEP_OBSERVATIONS");
    const char *phase = getenv("PY4CL3_HOSTILE_SLEEP_PHASE");
    if (!path || !req) return;
    char line[320];
    int n = snprintf(line, sizeof(line),
        "{\"pid\":%ld,\"api\":\"%s\",\"phase\":\"%s\",\"seconds\":%ld,\"nanos\":%ld,\"flags\":%d}\n",
        (long)getpid(), api, phase ? phase : "unset", (long)req->tv_sec, req->tv_nsec, flags);
    if (n <= 0 || n >= (int)sizeof(line)) return;
    int fd = open(path, O_WRONLY | O_CREAT | O_APPEND, 0600);
    if (fd >= 0) { (void)write(fd, line, (size_t)n); (void)close(fd); }
}
int nanosleep(const struct timespec *req, struct timespec *rem) {
    static int (*next)(const struct timespec *, struct timespec *);
    if (!next) next = dlsym(RTLD_NEXT, "nanosleep");
    observe("nanosleep", req, 0);
    return next(req, rem);
}
int clock_nanosleep(clockid_t clockid, int flags, const struct timespec *req, struct timespec *rem) {
    static int (*next)(clockid_t, int, const struct timespec *, struct timespec *);
    if (!next) next = dlsym(RTLD_NEXT, "clock_nanosleep");
    observe("clock_nanosleep", req, flags);
    return next(clockid, flags, req, rem);
}

