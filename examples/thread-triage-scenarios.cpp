// thread-triage-scenarios.cpp - harder, more realistic processes for evaluating triage_threads.
//
//   thread-triage-scenarios.exe <scenario> [threads]
//
// Every scenario first starts a background shaped like a real service: a private
// thread pool (idle workers), pollers, a timer queue and an I/O completion port
// waiter, with `threads` total background threads (default 40). Then it does one
// of the things below. Crash scenarios crash for real and leave dumping to WER, the
// way a user's crash reaches them. Hang scenarios print "READY <pid>" and block,
// so a debugger can dump them from outside.
//
//   uaf        a worker calls a virtual method on an object whose memory was freed
//   heap       a worker frees the same heap block twice (heap corruption, fail fast)
//   overflow   unbounded recursion in a parser (stack overflow)
//   cppex      an uncaught std::runtime_error from a config loader on a worker
//   nullcall   call through a null function pointer from a callback table
//   abort      a worker calls abort() after detecting a bad state
//   hang       main waits for a worker to finish; the worker waits for an SRW lock
//              that main holds (no critical section, so no cycle on record)
//   spin       a thread spins in a loop holding a critical section; 5 threads queue
//   orphan     a thread exits while owning a critical section; 4 threads queue
//   deadlock3  three threads, three critical sections, a cycle of three
//   cvwait     workers wait on a condition variable nobody will signal; main joins them

#include <windows.h>

#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>
#include <mutex>
#include <condition_variable>

static HANDLE g_never;

// --- background ------------------------------------------------------------------

static DWORD WINAPI PollQueue(void*)
{
    for (;;) {
        Sleep(1000);
    }
}

static DWORD WINAPI CompletionLoop(void* port)
{
    DWORD bytes;
    ULONG_PTR key;
    OVERLAPPED* overlapped;
    for (;;) {
        GetQueuedCompletionStatus(static_cast<HANDLE>(port), &bytes, &key, &overlapped, INFINITE);
    }
}

static DWORD WINAPI WaitForShutdown(void*)
{
    WaitForSingleObject(g_never, INFINITE);
    return 0;
}

static VOID CALLBACK OnTimer(PVOID, BOOLEAN) {}

static void Spawn(LPTHREAD_START_ROUTINE routine, void* arg = nullptr)
{
    HANDLE thread = CreateThread(nullptr, 0, routine, arg, 0, nullptr);
    if (thread) {
        CloseHandle(thread);
    }
}

static void StartBackground(int total)
{
    g_never = CreateEventW(nullptr, TRUE, FALSE, nullptr);
    int pool = total * 6 / 10;
    PTP_POOL tp = CreateThreadpool(nullptr);
    SetThreadpoolThreadMaximum(tp, pool);
    SetThreadpoolThreadMinimum(tp, pool);

    HANDLE port = CreateIoCompletionPort(INVALID_HANDLE_VALUE, nullptr, 0, 0);
    int rest = total - pool;
    for (int i = 0; i < rest; ++i) {
        switch (i % 3) {
        case 0: Spawn(PollQueue); break;
        case 1: Spawn(CompletionLoop, port); break;
        default: Spawn(WaitForShutdown); break;
        }
    }
    HANDLE timer;
    CreateTimerQueueTimer(&timer, nullptr, OnTimer, nullptr, 100000, 100000, 0);
    Sleep(500);
}

// --- crashes ----------------------------------------------------------------------

struct Session {
    virtual ~Session() = default;
    virtual void Close() { closed = true; }
    int id = 7;
    bool closed = false;
};

static Session* g_session;

static __declspec(noinline) void NotifyClosed(Session* session)
{
    session->Close();
}

static DWORD WINAPI ExpireSessions(void*)
{
    // The object lives in its own pages so freeing it really unmaps them,
    // which is what page heap makes of an ordinary use after free.
    void* memory = VirtualAlloc(nullptr, 4096, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    g_session = new (memory) Session();
    g_session->~Session();
    VirtualFree(memory, 0, MEM_RELEASE);
    Sleep(200);
    NotifyClosed(g_session);
    return 0;
}

static __declspec(noinline) void ReleaseBuffer(char* buffer)
{
    HeapFree(GetProcessHeap(), 0, buffer);
}

static DWORD WINAPI FlushCache(void*)
{
    char* buffer = static_cast<char*>(HeapAlloc(GetProcessHeap(), 0, 256));
    strcpy_s(buffer, 256, "cache entry");
    ReleaseBuffer(buffer);
    Sleep(100);
    ReleaseBuffer(buffer);  // double free
    // Corrupt more if the heap did not notice yet.
    for (int i = 0; i < 64; ++i) {
        char* more = static_cast<char*>(HeapAlloc(GetProcessHeap(), 0, 256));
        memset(more - 16, 0x41, 300);
        HeapFree(GetProcessHeap(), 0, more);
    }
    return 0;
}

static __declspec(noinline) int ParseNode(const char* text, int depth)
{
    volatile char scratch[512];
    scratch[0] = text[0];
    if (text[0] == '[') {
        return ParseNode(text, depth + 1) + scratch[0];  // never consumes the bracket
    }
    return depth;
}

static DWORD WINAPI LoadDocument(void*)
{
    return static_cast<DWORD>(ParseNode("[[[1]]]", 0));
}

static __declspec(noinline) std::string LoadConfig(const char* path)
{
    if (GetFileAttributesA(path) == INVALID_FILE_ATTRIBUTES) {
        throw std::runtime_error(std::string("config file missing: ") + path);
    }
    return path;
}

static DWORD WINAPI StartupTask(void*)
{
    std::string config = LoadConfig("C:\\no-such-dir\\app.ini");
    return static_cast<DWORD>(config.size());
}

typedef void (*Handler)(int);
struct Callbacks {
    Handler onData;
    Handler onClose;
};
static Callbacks g_callbacks = {nullptr, nullptr};

static __declspec(noinline) void Dispatch(const Callbacks& callbacks, int code)
{
    callbacks.onClose(code);
}

static DWORD WINAPI NetworkReader(void*)
{
    Sleep(100);
    Dispatch(g_callbacks, 3);
    return 0;
}

static __declspec(noinline) void CheckInvariant(int value)
{
    if (value != 42) {
        fprintf(stderr, "invariant broken: %d\n", value);
        abort();
    }
}

static DWORD WINAPI Reconcile(void*)
{
    CheckInvariant(41);
    return 0;
}

// --- hangs ------------------------------------------------------------------------

static SRWLOCK g_configLock = SRWLOCK_INIT;
static HANDLE g_workerDone;

static DWORD WINAPI ReloadWorker(void*)
{
    AcquireSRWLockExclusive(&g_configLock);  // main holds it
    ReleaseSRWLockExclusive(&g_configLock);
    SetEvent(g_workerDone);
    return 0;
}

static __declspec(noinline) void ApplySettings()
{
    AcquireSRWLockExclusive(&g_configLock);
    Spawn(ReloadWorker);
    WaitForSingleObject(g_workerDone, INFINITE);  // waits for a worker that waits for us
    ReleaseSRWLockExclusive(&g_configLock);
}

static CRITICAL_SECTION g_statsLock;

static DWORD WINAPI RecomputeStats(void*)
{
    EnterCriticalSection(&g_statsLock);
    volatile unsigned long long x = 0;
    for (;;) {
        x = x * 6364136223846793005ULL + 1442695040888963407ULL;
    }
}

static DWORD WINAPI ReadStats(void*)
{
    Sleep(100);
    EnterCriticalSection(&g_statsLock);
    LeaveCriticalSection(&g_statsLock);
    return 0;
}

static CRITICAL_SECTION g_registryLock;

static DWORD WINAPI RegisterPlugin(void*)
{
    EnterCriticalSection(&g_registryLock);
    return 0;  // exits without leaving
}

static DWORD WINAPI LookupPlugin(void*)
{
    Sleep(300);
    EnterCriticalSection(&g_registryLock);
    LeaveCriticalSection(&g_registryLock);
    return 0;
}

static CRITICAL_SECTION g_locks[3];

static DWORD WINAPI Stage(void* arg)
{
    int i = static_cast<int>(reinterpret_cast<INT_PTR>(arg));
    EnterCriticalSection(&g_locks[i]);
    Sleep(300);
    EnterCriticalSection(&g_locks[(i + 1) % 3]);
    return 0;
}

static std::mutex g_queueMutex;
static std::condition_variable g_queueReady;

static void ConsumeQueue()
{
    std::unique_lock<std::mutex> lock(g_queueMutex);
    g_queueReady.wait(lock);  // nobody notifies
}

static void Ready()
{
    printf("READY %lu\n", GetCurrentProcessId());
    fflush(stdout);
}

int main(int argc, char** argv)
{
    if (argc < 2) {
        fprintf(stderr, "usage: scenarios <scenario> [threads]\n");
        return 2;
    }
    std::string s = argv[1];
    StartBackground(argc > 2 ? atoi(argv[2]) : 40);

    if (s == "uaf") Spawn(ExpireSessions);
    else if (s == "heap") Spawn(FlushCache);
    else if (s == "overflow") Spawn(LoadDocument);
    else if (s == "cppex") Spawn(StartupTask);
    else if (s == "nullcall") Spawn(NetworkReader);
    else if (s == "abort") Spawn(Reconcile);
    else if (s == "hang") {
        g_workerDone = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        Ready();
        ApplySettings();
    }
    else if (s == "spin") {
        InitializeCriticalSection(&g_statsLock);
        Spawn(RecomputeStats);
        for (int i = 0; i < 5; ++i) Spawn(ReadStats);
        Sleep(3000);
        Ready();
    }
    else if (s == "orphan") {
        InitializeCriticalSection(&g_registryLock);
        Spawn(RegisterPlugin);
        for (int i = 0; i < 4; ++i) Spawn(LookupPlugin);
        Sleep(1000);
        Ready();
    }
    else if (s == "deadlock3") {
        for (auto& l : g_locks) InitializeCriticalSection(&l);
        for (INT_PTR i = 0; i < 3; ++i) Spawn(Stage, reinterpret_cast<void*>(i));
        Sleep(1000);
        Ready();
    }
    else if (s == "cvwait") {
        std::vector<std::thread> workers;
        for (int i = 0; i < 4; ++i) workers.emplace_back(ConsumeQueue);
        Sleep(500);
        Ready();
        for (auto& w : workers) w.join();
    }
    else {
        fprintf(stderr, "unknown scenario %s\n", argv[1]);
        return 2;
    }
    Sleep(INFINITE);
    return 0;
}
