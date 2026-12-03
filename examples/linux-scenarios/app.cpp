// fabd: a small network daemon used to produce Linux core dumps for the triage tests.
//
//   ./fabd <scenario>
//
// Every scenario first starts the threads a real service has (an idle worker pool, pollers,
// a reader blocked on a pipe), then runs one fault. Hangs end with the watchdog calling
// abort() after two seconds, which is how a service that detects a stall leaves a core.
#include <dlfcn.h>
#include <fcntl.h>
#include <pthread.h>
#include <semaphore.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

#include <condition_variable>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

extern "C" uint32_t vendor_checksum(const unsigned char *data, size_t len);
extern "C" int vendor_render(char *out, size_t cap, const char *name, int value);

// ---------------------------------------------------------------- service noise

static std::mutex g_poolLock;
static std::condition_variable g_poolWake;
static std::vector<int> g_jobs;

static void PoolWorker()
{
    for (;;) {
        std::unique_lock<std::mutex> lock(g_poolLock);
        g_poolWake.wait(lock, [] { return !g_jobs.empty(); });
        g_jobs.pop_back();
    }
}

static void StatsPoller()
{
    for (;;) usleep(200 * 1000);
}

static int g_pipe[2];

static void ControlReader()
{
    char buf[64];
    for (;;) {
        if (read(g_pipe[0], buf, sizeof buf) <= 0) usleep(1000);
    }
}

static void StartService(int workers)
{
    if (pipe(g_pipe) != 0) abort();
    for (int i = 0; i < workers; i++) std::thread(PoolWorker).detach();
    for (int i = 0; i < 3; i++) std::thread(StatsPoller).detach();
    std::thread(ControlReader).detach();
}

__attribute__((noinline)) static void WatchdogExpired()
{
    abort();
}

static void Watchdog()
{
    sleep(2);
    WatchdogExpired();
}

static void StartWatchdog()
{
    std::thread(Watchdog).detach();
}

// ---------------------------------------------------------------- frames and cache

static const char g_banner[] =
    "FABNET/2.1 route=EU-WEST-3 stats=on build=2026.11.30-rc4 node=fab-07 tls=on ok";

struct CacheEntry {
    char key[56];
    long hits;
};

static CacheEntry *g_cache[8];
static char *g_frames[8];
size_t g_frameSize = 64;

__attribute__((noinline)) void BuildFrame(char *frame, const char *text)
{
    while ((*frame++ = *text++) != 0) {
    }
}

__attribute__((noinline)) void SendHello(int slot)
{
    BuildFrame(g_frames[slot], g_banner);
}

__attribute__((noinline)) void FillCache(int slot)
{
    g_cache[slot] = (CacheEntry *)malloc(sizeof(CacheEntry));
    snprintf(g_cache[slot]->key, sizeof g_cache[slot]->key, "route-%d", slot);
    g_cache[slot]->hits = slot;
}

__attribute__((noinline)) void TrimCache()
{
    for (int i = 0; i < 8; i++) {
        if (g_cache[i] && g_cache[i]->hits < 100) {
            free(g_cache[i]);
            g_cache[i] = nullptr;
        }
    }
}

static void ScenarioHeapOverrun()
{
    std::thread([] {
        for (int i = 0; i < 4; i++) {
            g_frames[i] = (char *)malloc(g_frameSize);
            FillCache(i);
        }
        for (int i = 0; i < 4; i++) SendHello(i);
        usleep(100 * 1000);
        TrimCache();
    }).join();
}

// ---------------------------------------------------------------- ring buffer

struct Ring {
    unsigned char *data;
    size_t len;
    int generation;
};

Ring *g_ring;

__attribute__((noinline)) void MapRing(size_t len)
{
    g_ring = (Ring *)malloc(sizeof(Ring));
    g_ring->data = (unsigned char *)calloc(1, len);
    g_ring->len = len;
    g_ring->generation = 1;
}

__attribute__((noinline)) void ResetRing()
{
    free(g_ring->data);
    free(g_ring);
}

uint32_t g_ringSum;

__attribute__((noinline)) void PumpRing()
{
    g_ringSum = vendor_checksum(g_ring->data, g_ring->len);
}

static void ScenarioStaleRing()
{
    MapRing(4096);
    std::thread([] { PumpRing(); }).join();
    std::thread([] { ResetRing(); }).join();
    usleep(50 * 1000);
    std::thread([] { PumpRing(); }).join();
}

// ---------------------------------------------------------------- routes and stats

static pthread_mutex_t g_routeLock = PTHREAD_MUTEX_INITIALIZER;
static std::mutex g_statsLock;
static int g_routes, g_published;

__attribute__((noinline)) void UpdateRoutes()
{
    pthread_mutex_lock(&g_routeLock);
    g_routes++;
    usleep(100 * 1000);
    {
        std::lock_guard<std::mutex> stats(g_statsLock);
        g_published = g_routes;
    }
    pthread_mutex_unlock(&g_routeLock);
}

__attribute__((noinline)) void PublishStats()
{
    std::lock_guard<std::mutex> stats(g_statsLock);
    usleep(100 * 1000);
    pthread_mutex_lock(&g_routeLock);
    g_published = g_routes;
    pthread_mutex_unlock(&g_routeLock);
}

__attribute__((noinline)) void ReadStats()
{
    std::lock_guard<std::mutex> stats(g_statsLock);
    g_published++;
}

static void ScenarioDeadlock()
{
    std::thread(UpdateRoutes).detach();
    std::thread(PublishStats).detach();
    usleep(300 * 1000);
    for (int i = 0; i < 4; i++) std::thread(ReadStats).detach();
}

// ---------------------------------------------------------------- logging and reload

static pthread_mutex_t g_logLock = PTHREAD_MUTEX_INITIALIZER;
static char g_logLine[256];
static sem_t g_logBusy;
static pthread_t g_mainThread;

__attribute__((noinline)) void LogWrite(const char *what, bool slow)
{
    pthread_mutex_lock(&g_logLock);
    snprintf(g_logLine, sizeof g_logLine, "fabd: %s", what);
    if (slow) {
        sem_post(&g_logBusy);
        usleep(500 * 1000);
    }
    pthread_mutex_unlock(&g_logLock);
}

static void OnReload(int)
{
    LogWrite("reload requested", false);
}

static void ScenarioSignalLock()
{
    sem_init(&g_logBusy, 0, 0);
    g_mainThread = pthread_self();
    struct sigaction sa = {};
    sa.sa_handler = OnReload;
    sigaction(SIGHUP, &sa, nullptr);
    std::thread([] {
        sem_wait(&g_logBusy);
        pthread_kill(g_mainThread, SIGHUP);
    }).detach();
    LogWrite("rotating logs", true);
}

// ---------------------------------------------------------------- timers and plugins

typedef void (*timer_fn)(void *);
struct Timer {
    timer_fn fn;
    void *ctx;
    const char *name;
};
static Timer g_timers[8];
static std::mutex g_timerLock;

extern "C" int RegisterTimer(timer_fn fn, void *ctx, const char *name)
{
    std::lock_guard<std::mutex> lock(g_timerLock);
    for (int i = 0; i < 8; i++) {
        if (!g_timers[i].fn) {
            g_timers[i] = {fn, ctx, name};
            return i;
        }
    }
    return -1;
}

extern "C" void UnregisterTimer(int id)
{
    std::lock_guard<std::mutex> lock(g_timerLock);
    if (id >= 0 && id < 8) g_timers[id] = {};
}

static void HeartbeatTimer(void *) {}

__attribute__((noinline)) void RunTimers()
{
    for (int i = 0; i < 8; i++) {
        Timer t;
        {
            std::lock_guard<std::mutex> lock(g_timerLock);
            t = g_timers[i];
        }
        if (t.fn) t.fn(t.ctx);
    }
}

static void *g_plugin;

__attribute__((noinline)) void LoadPlugins(const char *dir)
{
    std::string path = std::string(dir) + "/plugin.so";
    g_plugin = dlopen(path.c_str(), RTLD_NOW);
    if (!g_plugin) {
        fprintf(stderr, "%s\n", dlerror());
        exit(2);
    }
    auto init = (int (*)())dlsym(g_plugin, "plugin_init");
    init();
}

__attribute__((noinline)) void UnloadPlugins()
{
    auto shutdown = (void (*)())dlsym(g_plugin, "plugin_shutdown");
    shutdown();
    dlclose(g_plugin);
    g_plugin = nullptr;
}

static void ScenarioUnloadedPlugin(const char *dir)
{
    RegisterTimer(HeartbeatTimer, nullptr, "heartbeat");
    LoadPlugins(dir);
    std::thread([] {
        for (;;) {
            RunTimers();
            usleep(50 * 1000);
        }
    }).detach();
    usleep(120 * 1000);
    UnloadPlugins();
    sleep(5);
}

// ---------------------------------------------------------------- billing

__attribute__((noinline)) long RateFor(int plan)
{
    static const long rates[] = {0, 120, 250, 990};
    return rates[plan & 3];
}

__attribute__((noinline)) long ComputeFee(int plan, int units)
{
    long rate = RateFor(plan);
    return rate * units / 100;
}

__attribute__((noinline)) void WarmCaches()
{
    // Touches the hot code pages so the first request does not fault them in.
    unsigned char *p = (unsigned char *)(void *)&ComputeFee;
    for (int i = 0; i < 48; i++) {
        if (p[i] == 0xe8) {
            int fd = open("/proc/self/mem", O_RDWR);
            unsigned char b = p[i + 3] ^ 0x40;
            if (pwrite(fd, &b, 1, (off_t)(uintptr_t)(p + i + 3)) != 1) abort();
            close(fd);
            break;
        }
    }
}

static void ScenarioBitFlip()
{
    WarmCaches();
    std::thread([] {
        long total = 0;
        for (int i = 0; i < 4; i++) total += ComputeFee(i, 10);
        printf("%ld\n", total);
    }).join();
}

// ---------------------------------------------------------------- configuration

static volatile int g_configReady;
static int g_configPort;

__attribute__((noinline)) int InitConfig(const char *text)
{
    int port = atoi(text);
    if (port <= 0 || port > 65535) return -1;
    g_configPort = port;
    g_configReady = 1;
    return 0;
}

__attribute__((noinline)) void AcceptLoop()
{
    while (!g_configReady) {
    }
    printf("listening on %d\n", g_configPort);
}

static void ScenarioBusyWait()
{
    std::thread(AcceptLoop).detach();
    std::thread([] { InitConfig("port=8080"); }).join();
}

// ---------------------------------------------------------------- records

static pthread_mutex_t g_dbLock = PTHREAD_MUTEX_INITIALIZER;
static int g_records;

__attribute__((noinline)) int SaveRecord(const char *name)
{
    pthread_mutex_lock(&g_dbLock);
    if (!name || !name[0]) return -1;
    g_records++;
    pthread_mutex_unlock(&g_dbLock);
    return 0;
}

__attribute__((noinline)) void FlushDb()
{
    pthread_mutex_lock(&g_dbLock);
    g_records = 0;
    pthread_mutex_unlock(&g_dbLock);
}

static void ScenarioOrphanedLock()
{
    std::thread([] { SaveRecord("alpha"); SaveRecord(""); }).join();
    usleep(50 * 1000);
    for (int i = 0; i < 3; i++) std::thread(FlushDb).detach();
}

// ---------------------------------------------------------------- sessions

struct Session {
    int fd;
    char user[32];
};
static Session *g_session;

__attribute__((noinline)) void CloseSession()
{
    Session *s = g_session;
    g_session = nullptr;
    close(s->fd);
    free(s);
}

__attribute__((noinline)) void OnDisconnect()
{
    CloseSession();
}

__attribute__((noinline)) int HandleRequest(const char *what)
{
    char line[96];
    vendor_render(line, sizeof line, what, (int)strlen(g_session->user));
    return (int)strlen(line);
}

static void ScenarioNulledSession()
{
    g_session = (Session *)calloc(1, sizeof(Session));
    g_session->fd = dup(1);
    strcpy(g_session->user, "operator");
    std::thread([] { HandleRequest("status"); }).join();
    std::thread(OnDisconnect).join();
    std::thread([] { HandleRequest("stats"); }).join();
}

// ---------------------------------------------------------------- configuration reload

static pthread_mutex_t g_cfgLock = PTHREAD_MUTEX_INITIALIZER;
static char g_cfgText[128] = "port=8080";

__attribute__((noinline)) void ReloadLoop()
{
    for (;;) {
        pthread_mutex_lock(&g_cfgLock);
        usleep(300 * 1000);
        pthread_mutex_unlock(&g_cfgLock);
        usleep(1000);
    }
}

__attribute__((noinline)) int ReadConfig(char *out, size_t cap)
{
    pthread_mutex_lock(&g_cfgLock);
    snprintf(out, cap, "%s", g_cfgText);
    pthread_mutex_unlock(&g_cfgLock);
    return 0;
}

__attribute__((noinline)) void SpawnHelper()
{
    pid_t pid = fork();
    if (pid == 0) {
        StartWatchdog();
        char cfg[128];
        ReadConfig(cfg, sizeof cfg);
        _exit(0);
    }
    int status;
    waitpid(pid, &status, 0);
    _exit(WIFSIGNALED(status) ? 128 + WTERMSIG(status) : 0);
}

static void ScenarioForkLock()
{
    std::thread(ReloadLoop).detach();
    usleep(50 * 1000);
    SpawnHelper();
}

// ---------------------------------------------------------------- main

int main(int argc, char **argv)
{
    if (argc < 2) {
        fprintf(stderr, "usage: fabd <scenario>\n");
        return 2;
    }
    std::string s = argv[1];
    std::string dir = argv[0];
    dir = dir.substr(0, dir.rfind('/') == std::string::npos ? 0 : dir.rfind('/'));
    if (dir.empty()) dir = ".";

    StartService(16);
    bool hang = s == "deadlock" || s == "signal-lock" || s == "busy-wait" || s == "orphaned-lock";
    if (hang) StartWatchdog();

    if (s == "heap-overrun") ScenarioHeapOverrun();
    else if (s == "stale-ring") ScenarioStaleRing();
    else if (s == "deadlock") ScenarioDeadlock();
    else if (s == "signal-lock") ScenarioSignalLock();
    else if (s == "unloaded-plugin") ScenarioUnloadedPlugin(dir.c_str());
    else if (s == "bit-flip") ScenarioBitFlip();
    else if (s == "busy-wait") ScenarioBusyWait();
    else if (s == "orphaned-lock") ScenarioOrphanedLock();
    else if (s == "nulled-session") ScenarioNulledSession();
    else if (s == "fork-lock") ScenarioForkLock();
    else {
        fprintf(stderr, "unknown scenario %s\n", s.c_str());
        return 2;
    }
    sleep(10);
    return 0;
}
