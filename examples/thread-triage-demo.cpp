// thread-triage-demo.cpp
//
// A process shaped like a real service, for exercising triage_threads: dozens
// of threads, most of them idle, a few that matter. It writes its own dump, the
// way an application with a crash handler does, and exits.
//
//   thread-triage-demo.exe deadlock <dump-path>   two threads deadlock on two
//                                                 critical sections, dump after 2 s
//   thread-triage-demo.exe crash <dump-path>      a worker dereferences null
//
// A third argument "full" writes a full-memory dump instead of a small one.
//
// Either way the process also has:
//   - 24 idle thread pool workers (a private pool with a 24-thread minimum)
//   - 6 threads parked on an SRW lock that a seventh holds while it waits
//     forever on an event (an SRW lock records no owner)
//   - 4 pollers sleeping in a loop
//
// Build from a Developer Command Prompt (or examples/build.ps1):
//   cl /nologo /Zi /Od /MT /EHsc thread-triage-demo.cpp /link dbghelp.lib

#include <windows.h>
#include <dbghelp.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>

#pragma comment(lib, "dbghelp.lib")

static wchar_t g_dumpPath[MAX_PATH];

static CRITICAL_SECTION g_accountsLock;
static CRITICAL_SECTION g_ledgerLock;
static SRWLOCK g_cacheLock = SRWLOCK_INIT;
static HANDLE g_never;  // never signalled

// Small by default: stacks, module data sections (where the critical sections
// and ntdll's lock list live), handles and thread times. "full" adds all memory.
static MINIDUMP_TYPE g_dumpType = static_cast<MINIDUMP_TYPE>(
    MiniDumpWithDataSegs | MiniDumpWithHandleData | MiniDumpWithThreadInfo |
    MiniDumpWithUnloadedModules);

static bool WriteDump(EXCEPTION_POINTERS* exception)
{
    HANDLE file = CreateFileW(g_dumpPath, GENERIC_WRITE, 0, nullptr, CREATE_ALWAYS,
                              FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE) {
        return false;
    }
    MINIDUMP_EXCEPTION_INFORMATION info = {};
    info.ThreadId = GetCurrentThreadId();
    info.ExceptionPointers = exception;
    info.ClientPointers = FALSE;
    BOOL ok = MiniDumpWriteDump(GetCurrentProcess(), GetCurrentProcessId(), file, g_dumpType,
                                exception ? &info : nullptr, nullptr, nullptr);
    CloseHandle(file);
    return ok == TRUE;
}

static LONG WINAPI CrashHandler(EXCEPTION_POINTERS* exception)
{
    WriteDump(exception);
    TerminateProcess(GetCurrentProcess(), 1);
    return EXCEPTION_EXECUTE_HANDLER;
}

// --- background threads -----------------------------------------------------

static DWORD WINAPI RefreshCache(void*)
{
    AcquireSRWLockExclusive(&g_cacheLock);
    WaitForSingleObject(g_never, INFINITE);  // holds the lock forever
    ReleaseSRWLockExclusive(&g_cacheLock);
    return 0;
}

static DWORD WINAPI ReadCache(void*)
{
    Sleep(200);  // let RefreshCache take the lock first
    AcquireSRWLockShared(&g_cacheLock);
    ReleaseSRWLockShared(&g_cacheLock);
    return 0;
}

static DWORD WINAPI PollQueue(void*)
{
    for (;;) {
        Sleep(1000);
    }
}

// --- deadlock -----------------------------------------------------------------

static DWORD WINAPI TransferFunds(void*)
{
    EnterCriticalSection(&g_accountsLock);
    Sleep(300);
    EnterCriticalSection(&g_ledgerLock);  // ledger is held by AuditLedger
    LeaveCriticalSection(&g_ledgerLock);
    LeaveCriticalSection(&g_accountsLock);
    return 0;
}

static DWORD WINAPI AuditLedger(void*)
{
    EnterCriticalSection(&g_ledgerLock);
    Sleep(300);
    EnterCriticalSection(&g_accountsLock);  // accounts is held by TransferFunds
    LeaveCriticalSection(&g_accountsLock);
    LeaveCriticalSection(&g_ledgerLock);
    return 0;
}

// --- crash --------------------------------------------------------------------

struct Record {
    int id;
    char name[16];
};

static __declspec(noinline) int ParseRecord(const Record* record)
{
    return record->id + static_cast<int>(strlen(record->name));
}

static DWORD WINAPI ImportRecords(void*)
{
    Sleep(500);  // let the other threads settle first
    const Record* missing = nullptr;
    return static_cast<DWORD>(ParseRecord(missing));
}

// -----------------------------------------------------------------------------

static void Spawn(LPTHREAD_START_ROUTINE routine)
{
    HANDLE thread = CreateThread(nullptr, 0, routine, nullptr, 0, nullptr);
    if (thread) {
        CloseHandle(thread);
    }
}

int wmain(int argc, wchar_t** argv)
{
    if (argc < 3 || (wcscmp(argv[1], L"deadlock") != 0 && wcscmp(argv[1], L"crash") != 0)) {
        fwprintf(stderr, L"usage: %s deadlock|crash <dump-path> [full]\n", argv[0]);
        return 2;
    }
    wcsncpy_s(g_dumpPath, argv[2], _TRUNCATE);
    if (argc > 3 && wcscmp(argv[3], L"full") == 0) {
        g_dumpType = static_cast<MINIDUMP_TYPE>(g_dumpType | MiniDumpWithFullMemory);
    }
    SetUnhandledExceptionFilter(CrashHandler);

    InitializeCriticalSection(&g_accountsLock);
    InitializeCriticalSection(&g_ledgerLock);
    g_never = CreateEventW(nullptr, TRUE, FALSE, nullptr);

    PTP_POOL pool = CreateThreadpool(nullptr);
    SetThreadpoolThreadMaximum(pool, 24);
    SetThreadpoolThreadMinimum(pool, 24);

    Spawn(RefreshCache);
    for (int i = 0; i < 6; ++i) {
        Spawn(ReadCache);
    }
    for (int i = 0; i < 4; ++i) {
        Spawn(PollQueue);
    }

    if (wcscmp(argv[1], L"deadlock") == 0) {
        Spawn(TransferFunds);
        Spawn(AuditLedger);
        Sleep(2000);
        return WriteDump(nullptr) ? 0 : 1;
    }

    Spawn(ImportRecords);
    Sleep(INFINITE);
    return 0;
}
