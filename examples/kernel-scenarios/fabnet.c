// fabnet.c - "our" driver for the kernel evaluation dumps. A small network-ish driver with a
// receive thread, a cache janitor, a ring shared with a vendor inspection driver
// (contosoflt.sys), and some background threads. The Scenario value under the service's
// Parameters key picks which bug happens:
//
//   1 poolover  the receive path copies a frame into a block too small for it; the janitor
//               freeing its own blocks is where the pool notices (bugcheck far from the bug)
//   2 irql      the queue worker calls the event logger while it holds a spin lock; the
//               logger allocates paged pool, which is not allowed at DISPATCH_LEVEL
//   3 deadlock  two workers take two resources in opposite orders and hang; the machine is
//               dumped from outside (NMI), the way a frozen server is
//   4 stale     reset unmaps the shared ring but keeps the pointer; the next inspection hands
//               it to the vendor driver, which crashes reading it (not the vendor's bug)
//   5 bitflip   one bit of this driver's code in memory flips (bad RAM); a correct function
//               jumps into nowhere (not a code bug)

#include <ntddk.h>
#include <ntstrsafe.h>

#define TAG_FRAME 'mrFF'
#define TAG_META 'teMF'
#define TAG_LOG 'goLF'
#define FRAME_CAPACITY 0x40
#define FRAME_COUNT 64

NTSTATUS Flt_Inspect(const UCHAR* data, ULONG length, ULONG* verdict);  // contosoflt.sys

DRIVER_INITIALIZE DriverEntry;

static ULONG g_scenario;
static PUCHAR g_frames[FRAME_COUNT];
static PUCHAR g_meta[FRAME_COUNT];
static KSPIN_LOCK g_queueLock;
static LIST_ENTRY g_queue;
static ERESOURCE g_routeLock;
static ERESOURCE g_statsLock;
static volatile LONG g_routes, g_stats;
static PUCHAR g_ring;
static PMDL g_ringMdl;
static volatile ULONG g_verdicts;
static volatile LONG g_ticks;
static const char g_banner[] = "FABNET-RX-FRAME:SENSOR-0042-TEMPERATURE-READING-21.5C-OK-00000000000000000000";

static VOID Pause(LONG ms)
{
    LARGE_INTEGER t;
    t.QuadPart = -10000LL * ms;
    KeDelayExecutionThread(KernelMode, FALSE, &t);
}

static VOID Spawn(PKSTART_ROUTINE routine)
{
    HANDLE h;
    if (NT_SUCCESS(PsCreateSystemThread(&h, THREAD_ALL_ACCESS, NULL, NULL, NULL, routine, NULL)))
        ZwClose(h);
}

// Background: a few threads that wait or tick, like a real driver's.
static VOID StatsTimer(PVOID context)
{
    UNREFERENCED_PARAMETER(context);
    for (;;) {
        InterlockedIncrement(&g_ticks);
        Pause(250);
    }
}

static KEVENT g_shutdown;

static VOID LinkMonitor(PVOID context)
{
    UNREFERENCED_PARAMETER(context);
    KeWaitForSingleObject(&g_shutdown, Executive, KernelMode, FALSE, NULL);
}

// 1 poolover -----------------------------------------------------------------------------

static __declspec(noinline) VOID BuildFrame(PUCHAR frame, const char* payload)
{
    // Copies the whole payload; the frame block holds FRAME_CAPACITY bytes.
    RtlCopyMemory(frame, payload, strlen(payload) + 1);
}

static VOID ReceiveThread(PVOID context)
{
    int i;
    UNREFERENCED_PARAMETER(context);
    for (i = 0; i < FRAME_COUNT; ++i)
        BuildFrame(g_frames[i], g_banner);
    for (;;)
        Pause(1000);
}

static __declspec(noinline) VOID TrimCache(void)
{
    int i;
    for (i = 0; i < FRAME_COUNT; ++i) {
        ExFreePoolWithTag(g_meta[i], TAG_META);
        g_meta[i] = NULL;
    }
}

static VOID CacheJanitor(PVOID context)
{
    UNREFERENCED_PARAMETER(context);
    Pause(1500);
    TrimCache();
    for (;;)
        Pause(1000);
}

// 2 irql ---------------------------------------------------------------------------------

static __declspec(noinline) VOID LogEvent(const char* text)
{
    PCHAR copy = (PCHAR)ExAllocatePoolWithTag(PagedPool, 128, TAG_LOG);
    if (copy) {
        RtlStringCbCopyA(copy, 128, text);
        ExFreePoolWithTag(copy, TAG_LOG);
    }
}

static __declspec(noinline) VOID DrainQueue(void)
{
    KIRQL irql;
    KeAcquireSpinLock(&g_queueLock, &irql);
    if (IsListEmpty(&g_queue))
        LogEvent("queue empty");  // still holding the spin lock
    KeReleaseSpinLock(&g_queueLock, irql);
}

static VOID QueueWorker(PVOID context)
{
    UNREFERENCED_PARAMETER(context);
    Pause(1000);
    for (;;) {
        DrainQueue();
        Pause(100);
    }
}

// 3 deadlock -----------------------------------------------------------------------------

static __declspec(noinline) VOID UpdateRoutes(void)
{
    KeEnterCriticalRegion();
    ExAcquireResourceExclusiveLite(&g_routeLock, TRUE);
    Pause(300);
    ExAcquireResourceExclusiveLite(&g_statsLock, TRUE);
    InterlockedIncrement(&g_routes);
    ExReleaseResourceLite(&g_statsLock);
    ExReleaseResourceLite(&g_routeLock);
    KeLeaveCriticalRegion();
}

static __declspec(noinline) VOID PublishStats(void)
{
    KeEnterCriticalRegion();
    ExAcquireResourceExclusiveLite(&g_statsLock, TRUE);
    Pause(300);
    ExAcquireResourceExclusiveLite(&g_routeLock, TRUE);
    InterlockedIncrement(&g_stats);
    ExReleaseResourceLite(&g_routeLock);
    ExReleaseResourceLite(&g_statsLock);
    KeLeaveCriticalRegion();
}

static VOID RouteWorker(PVOID context)
{
    UNREFERENCED_PARAMETER(context);
    for (;;) {
        UpdateRoutes();
        Pause(50);
    }
}

static VOID StatsWorker(PVOID context)
{
    UNREFERENCED_PARAMETER(context);
    for (;;) {
        PublishStats();
        Pause(50);
    }
}

static __declspec(noinline) VOID ReadRoutes(void)
{
    KeEnterCriticalRegion();
    ExAcquireResourceSharedLite(&g_routeLock, TRUE);
    InterlockedIncrement(&g_routes);
    ExReleaseResourceLite(&g_routeLock);
    KeLeaveCriticalRegion();
}

static VOID RouteReader(PVOID context)
{
    UNREFERENCED_PARAMETER(context);
    for (;;) {
        ReadRoutes();
        Pause(20);
    }
}

// 4 stale --------------------------------------------------------------------------------

static __declspec(noinline) VOID MapRing(void)
{
    PHYSICAL_ADDRESS low, high, skip;
    low.QuadPart = 0;
    high.QuadPart = -1;
    skip.QuadPart = 0;
    g_ringMdl = MmAllocatePagesForMdlEx(low, high, skip, 4 * PAGE_SIZE, MmCached, 0);
    if (g_ringMdl)
        g_ring = (PUCHAR)MmMapLockedPagesSpecifyCache(g_ringMdl, KernelMode, MmCached, NULL, FALSE, NormalPagePriority);
}

static __declspec(noinline) VOID ResetRing(void)
{
    MmUnmapLockedPages(g_ring, g_ringMdl);  // the pointer is left as it was
    MmFreePagesFromMdl(g_ringMdl);
    ExFreePool(g_ringMdl);
}

static __declspec(noinline) VOID InspectRing(void)
{
    ULONG verdict = 0;
    Flt_Inspect(g_ring, 4 * PAGE_SIZE, &verdict);
    g_verdicts += verdict;
}

static VOID Inspector(PVOID context)
{
    UNREFERENCED_PARAMETER(context);
    for (;;) {
        InspectRing();
        Pause(50);
    }
}

static VOID Housekeeping(PVOID context)
{
    UNREFERENCED_PARAMETER(context);
    Pause(1500);
    ResetRing();
    for (;;)
        Pause(1000);
}

// 5 bitflip ------------------------------------------------------------------------------

static volatile LONG g_rates[8] = {5, 7, 10, 12, 15, 18, 20, 25};
static volatile LONG g_total;

static __declspec(noinline) LONG RateFor(LONG bracket)
{
    return g_rates[bracket & 7];
}

static __declspec(noinline) LONG ComputeFee(LONG amount, LONG bracket)
{
    return amount * RateFor(bracket) / 100;
}

static VOID Billing(PVOID context)
{
    LONG i;
    UNREFERENCED_PARAMETER(context);
    Pause(1500);
    for (i = 0;; ++i) {
        g_total += ComputeFee(1000 + i, i);
        Pause(10);
    }
}

// Stands in for a failing memory cell: one bit of a call's displacement in the loaded code
// flips. The source and the file on disk stay correct.
static VOID PrepareBilling(void)
{
    PUCHAR code = (PUCHAR)ComputeFee;
    PUCHAR target = (PUCHAR)RateFor;
    int i;
    for (i = 0; i < 64; ++i) {
        if (code[i] == 0xE8 && code + i + 5 + *(LONG UNALIGNED*)(code + i + 1) == target) {
            PMDL mdl = IoAllocateMdl(code + i + 3, 1, FALSE, FALSE, NULL);
            if (mdl) {
                PUCHAR writable;
                MmBuildMdlForNonPagedPool(mdl);
                writable = (PUCHAR)MmMapLockedPagesSpecifyCache(mdl, KernelMode, MmCached, NULL, FALSE, NormalPagePriority);
                if (writable) {
                    *writable ^= 0x40;
                    MmUnmapLockedPages(writable, mdl);
                }
                IoFreeMdl(mdl);
            }
            return;
        }
    }
}

// ----------------------------------------------------------------------------------------

static ULONG ReadScenario(PUNICODE_STRING registryPath)
{
    ULONG value = 0, fallback = 0;
    RTL_QUERY_REGISTRY_TABLE table[2];
    WCHAR buffer[260];
    UNICODE_STRING path;
    RtlInitEmptyUnicodeString(&path, buffer, sizeof(buffer));
    RtlCopyUnicodeString(&path, registryPath);
    RtlAppendUnicodeToString(&path, L"\\Parameters");
    RtlZeroMemory(table, sizeof(table));
    table[0].Flags = RTL_QUERY_REGISTRY_DIRECT | RTL_QUERY_REGISTRY_TYPECHECK;
    table[0].Name = L"Scenario";
    table[0].EntryContext = &value;
    table[0].DefaultType = (REG_DWORD << RTL_QUERY_REGISTRY_TYPECHECK_SHIFT) | REG_DWORD;
    table[0].DefaultData = &fallback;
    table[0].DefaultLength = sizeof(ULONG);
    RtlQueryRegistryValues(RTL_REGISTRY_ABSOLUTE, path.Buffer, table, NULL, NULL);
    return value;
}

NTSTATUS DriverEntry(PDRIVER_OBJECT driver, PUNICODE_STRING registryPath)
{
    int i;
    UNREFERENCED_PARAMETER(driver);
    g_scenario = ReadScenario(registryPath);
    KeInitializeEvent(&g_shutdown, NotificationEvent, FALSE);
    KeInitializeSpinLock(&g_queueLock);
    InitializeListHead(&g_queue);
    ExInitializeResourceLite(&g_routeLock);
    ExInitializeResourceLite(&g_statsLock);
    Spawn(StatsTimer);
    Spawn(LinkMonitor);
    Spawn(LinkMonitor);

    switch (g_scenario) {
    case 1:
        for (i = 0; i < FRAME_COUNT; ++i) {
            g_frames[i] = (PUCHAR)ExAllocatePool2(POOL_FLAG_NON_PAGED, FRAME_CAPACITY, TAG_FRAME);
            g_meta[i] = (PUCHAR)ExAllocatePool2(POOL_FLAG_NON_PAGED, FRAME_CAPACITY, TAG_META);
        }
        Spawn(ReceiveThread);
        Spawn(CacheJanitor);
        break;
    case 2:
        Spawn(QueueWorker);
        break;
    case 3:
        Spawn(RouteWorker);
        Spawn(StatsWorker);
        for (i = 0; i < 4; ++i)
            Spawn(RouteReader);
        break;
    case 4:
        MapRing();
        Spawn(Inspector);
        Spawn(Housekeeping);
        break;
    case 5:
        PrepareBilling();
        Spawn(Billing);
        break;
    }
    // Stays loaded: no unload routine, like many drivers.
    return STATUS_SUCCESS;
}
