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
//
// Harder ones, built so that the thread that shows the symptom is not the thread
// with the bug, or the cause spans several kinds of synchronization:
//
//   chain      a three-way cycle through an SRW lock, an event and a critical section,
//              among many readers queued on the SRW lock and a busy unrelated thread
//   starve     every worker of a small pool runs a task that waits for another task
//              queued to the same pool, so the queued tasks never run
//   race       a reloader thread publishes nullptr while it rebuilds a shared config;
//              a request thread crashes reading through it
//   overrun    a packet builder writes past its heap block and stays alive; a janitor
//              freeing the next block is where the heap notices
//
// Whose module is it: these load DLLs from thread-triage-modules/. codec.dll is a
// vendor's (next to the exe, no symbols), shield.dll another product's hook (from
// Program Files), plugin.dll one of ours.
//
//   vendorov   our code hands the vendor codec a 64-byte buffer and says so; the codec
//              writes past it, and our janitor freeing the next block is where it shows
//   hook       the injected shield.dll redirected our CreateFileW import and crashes in
//              its own filter when our logger opens a file (not our bug)
//   unload     we unload our plugin without it cancelling its thread pool timer; the
//              timer fires into the unloaded DLL
//   stale      housekeeping releases a scratch buffer and leaves the pointer; the
//              uploader hands the stale pointer to the codec, which crashes reading it
//   uafgone    a cleanup thread deletes the session and exits without clearing the
//              pointer; the memory is reused, and a worker later calls through it
//
// Pools and runaway CPU: the place that shows the symptom is far from the bug, or
// there is no bug in the code at all.
//
//   poolcorrupt  an order is written to after it went back to a free-list pool; the
//                write lands on the free-list link, and intake crashes allocating later
//   tpshutdown   shutdown holds the job lock while it waits for the thread pool's job
//                callbacks; the running callback waits for that lock (hang)
//   flagspin     workers busy-wait for a ready flag; the loader failed and returned
//                without setting it or reporting (100% CPU, hang)
//   u8loop       an index pass counts with an 8-bit counter up to 300, so it never
//                ends (100% CPU, hang)
//   bitflip      one bit of the code in memory differs from the file (bad RAM or a
//                patch), and a correct function jumps into nowhere: not a code bug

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
#include <deque>
#include <functional>
#include <future>
#include <memory>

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

// A client session parked deep in a request: long, realistic stacks for big processes.
static __declspec(noinline) int HandleFrame(int depth)
{
    volatile char frame[96];
    frame[0] = static_cast<char>(depth);
    if (depth > 0) {
        int r = HandleFrame(depth - 1);
        return r + frame[0];
    }
    WaitForSingleObject(g_never, INFINITE);
    return frame[0];
}

static DWORD WINAPI ServeClient(void*)
{
    return static_cast<DWORD>(HandleFrame(18));
}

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
        switch (total > 100 ? i % 4 : i % 3) {
        case 0: Spawn(PollQueue); break;
        case 1: Spawn(CompletionLoop, port); break;
        case 2: Spawn(WaitForShutdown); break;
        default: Spawn(ServeClient); break;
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

// --- harder scenarios ----------------------------------------------------------------

static SRWLOCK g_cacheLock = SRWLOCK_INIT;
static CRITICAL_SECTION g_ioLock;
static HANDLE g_journalDone;

static DWORD WINAPI FlushCacheToDisk(void*)
{
    AcquireSRWLockExclusive(&g_cacheLock);
    Sleep(200);
    WaitForSingleObject(g_journalDone, INFINITE);  // waits for the journal while holding the cache
    ReleaseSRWLockExclusive(&g_cacheLock);
    return 0;
}

static DWORD WINAPI WriteJournal(void*)
{
    Sleep(100);
    EnterCriticalSection(&g_ioLock);  // CompactSegments holds it
    SetEvent(g_journalDone);
    LeaveCriticalSection(&g_ioLock);
    return 0;
}

static DWORD WINAPI CompactSegments(void*)
{
    EnterCriticalSection(&g_ioLock);
    Sleep(300);
    AcquireSRWLockShared(&g_cacheLock);  // FlushCacheToDisk holds it
    ReleaseSRWLockShared(&g_cacheLock);
    LeaveCriticalSection(&g_ioLock);
    return 0;
}

static DWORD WINAPI ReadCache(void*)
{
    Sleep(400);
    AcquireSRWLockShared(&g_cacheLock);
    ReleaseSRWLockShared(&g_cacheLock);
    return 0;
}

static DWORD WINAPI CompressBackups(void*)
{
    volatile unsigned long long x = 1;  // busy, unrelated to the hang
    for (;;) {
        x = x * 2862933555777941757ULL + 3037000493ULL;
    }
}

class WorkQueue {
public:
    explicit WorkQueue(int n)
    {
        for (int i = 0; i < n; ++i) {
            workers_.emplace_back([this] { Run(); });
        }
    }
    std::future<int> Submit(std::function<int()> fn)
    {
        auto task = std::make_shared<std::packaged_task<int()>>(std::move(fn));
        std::future<int> result = task->get_future();
        {
            std::lock_guard<std::mutex> lock(mutex_);
            queue_.push_back([task] { (*task)(); });
        }
        ready_.notify_one();
        return result;
    }

private:
    void Run()
    {
        for (;;) {
            std::function<void()> job;
            {
                std::unique_lock<std::mutex> lock(mutex_);
                ready_.wait(lock, [this] { return !queue_.empty(); });
                job = std::move(queue_.front());
                queue_.pop_front();
            }
            job();
        }
    }
    std::mutex mutex_;
    std::condition_variable ready_;
    std::deque<std::function<void()>> queue_;
    std::vector<std::thread> workers_;
};

static WorkQueue* g_pool;

static __declspec(noinline) int LoadThumbnail(int page)
{
    return page * 2;
}

static __declspec(noinline) int RenderPage(int page)
{
    std::future<int> thumb = g_pool->Submit([page] { return LoadThumbnail(page); });
    return thumb.get() + 1;  // waits on the same pool it runs on
}

struct Config {
    int retries;
    char name[32];
    int timeoutMs;
};
static Config* volatile g_config;

static __declspec(noinline) void ReloadConfig(int generation)
{
    Config* old = g_config;
    g_config = nullptr;  // hide the config while it is rebuilt
    Sleep(40);
    Config* fresh = new Config{3, {}, 1000 + generation};
    strcpy_s(fresh->name, "service");
    g_config = fresh;
    delete old;
}

static DWORD WINAPI ConfigWatcher(void*)
{
    for (int generation = 1;; ++generation) {
        Sleep(5);
        ReloadConfig(generation);
    }
}

static __declspec(noinline) int HandleRequest(int id)
{
    return g_config->timeoutMs + id;
}

static DWORD WINAPI RequestLoop(void*)
{
    volatile int sink = 0;
    for (int id = 0;; ++id) {
        sink = sink + HandleRequest(id);
        Sleep(1);
    }
}

static HANDLE g_packetHeap;
static char* g_packet;
static char* g_entry;
static HANDLE g_sent;

static __declspec(noinline) void BuildPacket(const char* payload)
{
    strcpy(g_packet + 8, payload);  // the block holds 48 bytes; the payload is longer
    WaitForSingleObject(g_sent, INFINITE);  // waits for the sender, still alive
}

static DWORD WINAPI PacketWriter(void*)
{
    BuildPacket("HELLO-FROM-PACKET-WRITER-THIS-PAYLOAD-IS-TOO-LONG-0123456789ABCDEF");
    return 0;
}

static DWORD WINAPI CacheJanitor(void*)
{
    Sleep(300);
    HeapFree(g_packetHeap, 0, g_entry);
    for (int i = 0; i < 32; ++i) {
        HeapFree(g_packetHeap, 0, HeapAlloc(g_packetHeap, 0, 48));
    }
    return 0;
}

extern "C" __declspec(dllimport) int Codec_DecodeFrame(const unsigned char* in, int inLen, char* out, int outCap);
extern "C" __declspec(dllimport) unsigned Codec_Checksum(const unsigned char* data, int len);

static HANDLE g_frameHeap;
static char* g_frame;
static char* g_frameMeta;
static const int kFrameCapacity = 64;

static __declspec(noinline) void DecodeIncoming()
{
    unsigned char packet[64];
    memcpy(packet, "SENSOR-0042-TEMPERATURE-READING-21.5C-OK-0000000000000000000000", sizeof(packet));
    Codec_DecodeFrame(packet, sizeof(packet), g_frame, kFrameCapacity);
    WaitForSingleObject(g_never, INFINITE);  // waits for the next packet
}

static DWORD WINAPI SensorReader(void*)
{
    DecodeIncoming();
    return 0;
}

static DWORD WINAPI FrameJanitor(void*)
{
    Sleep(300);
    HeapFree(g_frameHeap, 0, g_frameMeta);
    for (int i = 0; i < 32; ++i) HeapFree(g_frameHeap, 0, HeapAlloc(g_frameHeap, 0, kFrameCapacity));
    return 0;
}

static __declspec(noinline) void OpenLog()
{
    HANDLE f = CreateFileW(L"C:\\ProgramData\\scenarios\\service.log", GENERIC_WRITE, FILE_SHARE_READ, nullptr,
                           OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (f != INVALID_HANDLE_VALUE) CloseHandle(f);
}

static DWORD WINAPI LogWriter(void*)
{
    Sleep(200);
    OpenLog();
    return 0;
}

static unsigned char* g_scratch;
static volatile unsigned g_uploaded;

static __declspec(noinline) void ResetScratch()
{
    VirtualFree(g_scratch, 0, MEM_RELEASE);  // the pointer is left as it was
}

static DWORD WINAPI Housekeeping(void*)
{
    Sleep(200);
    ResetScratch();
    return 0;
}

static __declspec(noinline) void UploadChunk()
{
    g_uploaded = g_uploaded + Codec_Checksum(g_scratch, 4096);
}

static DWORD WINAPI Uploader(void*)
{
    for (;;) {
        UploadChunk();
        Sleep(5);
    }
}

struct UserSession {
    virtual ~UserSession() = default;
    virtual int Touch() { return ++hits; }
    int hits = 0;
    char user[40] = "operator";
};
static UserSession* g_userSession;

static __declspec(noinline) void CloseSession()
{
    delete g_userSession;  // the pointer is not cleared
}

static DWORD WINAPI SessionCleanup(void*)
{
    Sleep(100);
    CloseSession();
    return 0;
}

static __declspec(noinline) int TouchSession()
{
    return g_userSession->Touch();
}

static DWORD WINAPI SessionWorker(void*)
{
    Sleep(400);
    return TouchSession();
}

struct Order {
    unsigned long long state;  // the pool keeps its free-list link here while free
    unsigned long long id;
    char item[48];
};
static const unsigned long long kOrderDone = 0x454E4F44;  // "DONE"
static CRITICAL_SECTION g_poolLock;
static Order* g_poolHead;
static Order g_orderSlots[64];

static __declspec(noinline) Order* AcquireOrder()
{
    EnterCriticalSection(&g_poolLock);
    Order* o = g_poolHead;
    g_poolHead = reinterpret_cast<Order*>(o->state);
    LeaveCriticalSection(&g_poolLock);
    o->state = 0;
    return o;
}

static __declspec(noinline) void ReleaseOrder(Order* o)
{
    EnterCriticalSection(&g_poolLock);
    o->state = reinterpret_cast<unsigned long long>(g_poolHead);
    g_poolHead = o;
    LeaveCriticalSection(&g_poolLock);
}

static __declspec(noinline) void FinishOrder(Order* o)
{
    ReleaseOrder(o);
    o->state = kOrderDone;  // written after the order went back to the pool
}

static DWORD WINAPI OrderWorker(void*)
{
    Order* o = AcquireOrder();
    o->id = 1001;
    strcpy_s(o->item, "widget");
    FinishOrder(o);
    return 0;
}

static DWORD WINAPI OrderIntake(void*)
{
    Sleep(300);
    for (unsigned long long id = 2000;; ++id) {
        Order* o = AcquireOrder();
        o->id = id;
        Sleep(10);
    }
}

static CRITICAL_SECTION g_jobLock;
static PTP_WORK g_jobWork;
static volatile LONG g_jobsDone;

static void CALLBACK ProcessJob(PTP_CALLBACK_INSTANCE, void*, PTP_WORK)
{
    Sleep(200);
    EnterCriticalSection(&g_jobLock);
    ++g_jobsDone;
    LeaveCriticalSection(&g_jobLock);
}

static __declspec(noinline) void StopJobs()
{
    EnterCriticalSection(&g_jobLock);
    WaitForThreadpoolWorkCallbacks(g_jobWork, FALSE);  // waits while holding the lock
    CloseThreadpoolWork(g_jobWork);
    LeaveCriticalSection(&g_jobLock);
}

static volatile bool g_catalogReady;
static volatile long g_prices;

static __declspec(noinline) bool LoadCatalog()
{
    HANDLE f = CreateFileW(L"catalog.dat", GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr);
    if (f == INVALID_HANDLE_VALUE)
        return false;  // neither sets the flag nor tells anyone
    CloseHandle(f);
    g_catalogReady = true;
    return true;
}

static DWORD WINAPI CatalogLoader(void*)
{
    LoadCatalog();
    return 0;
}

static __declspec(noinline) void WaitForCatalog()
{
    while (!g_catalogReady)
        YieldProcessor();
}

static DWORD WINAPI PriceWorker(void*)
{
    WaitForCatalog();
    InterlockedIncrement(&g_prices);
    return 0;
}

static volatile int g_index[512];

static __declspec(noinline) void CompactIndex(int count)
{
    for (unsigned char i = 0; i < count; ++i)
        g_index[i] = g_index[i] / 2;
}

static DWORD WINAPI IndexMaintenance(void*)
{
    CompactIndex(300);
    return 0;
}

static volatile int g_taxTable[8] = {5, 7, 10, 12, 15, 18, 20, 25};

static __declspec(noinline) int RateFor(int bracket)
{
    return g_taxTable[bracket & 7];
}

static __declspec(noinline) int ComputeTax(int amount, int bracket)
{
    return amount * RateFor(bracket) / 100;
}

static volatile int g_taxTotal;

static DWORD WINAPI Billing(void*)
{
    for (int i = 0;; ++i) {
        g_taxTotal = g_taxTotal + ComputeTax(1000 + i, i);
        Sleep(10);
    }
}

// Stands in for a failing memory cell: one bit of a call's displacement in the
// loaded code flips. The source and the file on disk stay correct.
static void PrepareBilling()
{
    unsigned char* code = reinterpret_cast<unsigned char*>(&ComputeTax);
    if (code[0] == 0xE9)  // incremental linking: follow the jump thunk
        code += 5 + *reinterpret_cast<int*>(code + 1);
    unsigned char* target = reinterpret_cast<unsigned char*>(&RateFor);
    for (int i = 0; i < 64; ++i) {
        if (code[i] == 0xE8 && code + i + 5 + *reinterpret_cast<int*>(code + i + 1) == target) {
            DWORD old;
            VirtualProtect(code + i + 3, 1, PAGE_EXECUTE_READWRITE, &old);
            code[i + 3] ^= 0x40;
            VirtualProtect(code + i + 3, 1, old, &old);
            FlushInstructionCache(GetCurrentProcess(), code + i, 5);
            return;
        }
    }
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
    else if (s == "chain") {
        InitializeCriticalSection(&g_ioLock);
        g_journalDone = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        Spawn(CompressBackups);
        Spawn(FlushCacheToDisk);
        Spawn(CompactSegments);
        Spawn(WriteJournal);
        for (int i = 0; i < 12; ++i) Spawn(ReadCache);
        Sleep(1500);
        Ready();
    }
    else if (s == "starve") {
        g_pool = new WorkQueue(4);
        std::vector<std::future<int>> pages;
        for (int i = 0; i < 4; ++i) pages.push_back(g_pool->Submit([i] { return RenderPage(i); }));
        Sleep(500);
        Ready();
        int total = 0;
        for (auto& p : pages) total += p.get();
        printf("%d\n", total);
    }
    else if (s == "race") {
        g_config = new Config{3, {}, 1000};
        Spawn(ConfigWatcher);
        for (int i = 0; i < 3; ++i) Spawn(RequestLoop);
    }
    else if (s == "overrun") {
        g_packetHeap = HeapCreate(0, 0, 0);
        g_sent = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        g_packet = static_cast<char*>(HeapAlloc(g_packetHeap, 0, 48));
        g_entry = static_cast<char*>(HeapAlloc(g_packetHeap, 0, 48));
        Spawn(PacketWriter);
        Spawn(CacheJanitor);
    }
    else if (s == "vendorov") {
        g_frameHeap = HeapCreate(0, 0, 0);
        g_frame = static_cast<char*>(HeapAlloc(g_frameHeap, 0, kFrameCapacity));
        g_frameMeta = static_cast<char*>(HeapAlloc(g_frameHeap, 0, kFrameCapacity));
        Spawn(SensorReader);
        Spawn(FrameJanitor);
    }
    else if (s == "hook") {
        LoadLibraryW(L"C:\\Program Files\\Contoso Shield\\shield.dll");  // as an injector would
        Spawn(LogWriter);
    }
    else if (s == "unload") {
        HMODULE plugin = LoadLibraryW(L"plugin.dll");
        auto start = reinterpret_cast<void (*)()>(GetProcAddress(plugin, "Plugin_Start"));
        auto stop = reinterpret_cast<void (*)()>(GetProcAddress(plugin, "Plugin_Stop"));
        start();
        Sleep(100);
        stop();
        FreeLibrary(plugin);
    }
    else if (s == "stale") {
        g_scratch = static_cast<unsigned char*>(VirtualAlloc(nullptr, 65536, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE));
        Spawn(Uploader);
        Spawn(Housekeeping);
    }
    else if (s == "uafgone") {
        g_userSession = new UserSession();
        Spawn(SessionCleanup);
        Spawn(SessionWorker);
        Sleep(200);
        // Other work reuses the freed memory, the way a busy service would.
        std::vector<char*> reuse;
        for (int i = 0; i < 64; ++i) {
            char* text = new char[sizeof(UserSession)];
            memset(text, 'R', sizeof(UserSession));
            reuse.push_back(text);
        }
    }
    else if (s == "poolcorrupt") {
        InitializeCriticalSection(&g_poolLock);
        for (auto& slot : g_orderSlots) ReleaseOrder(&slot);
        Spawn(OrderWorker);
        Spawn(OrderIntake);
    }
    else if (s == "tpshutdown") {
        InitializeCriticalSection(&g_jobLock);
        g_jobWork = CreateThreadpoolWork(ProcessJob, nullptr, nullptr);
        SubmitThreadpoolWork(g_jobWork);
        Sleep(50);
        Ready();
        StopJobs();
    }
    else if (s == "flagspin") {
        Spawn(CatalogLoader);
        for (int i = 0; i < 3; ++i) Spawn(PriceWorker);
        Sleep(1500);
        Ready();
    }
    else if (s == "u8loop") {
        Spawn(IndexMaintenance);
        Sleep(1500);
        Ready();
    }
    else if (s == "bitflip") {
        PrepareBilling();
        Spawn(Billing);
    }
    else {
        fprintf(stderr, "unknown scenario %s\n", argv[1]);
        return 2;
    }
    Sleep(INFINITE);
    return 0;
}
