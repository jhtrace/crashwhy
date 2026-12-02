// plugin.cpp - one of the application's own plugins, built with symbols. It
// flushes statistics on a thread pool timer, and Plugin_Stop forgets to cancel
// the timer, so the host unloads it while the timer can still fire.
#include <windows.h>

static PTP_TIMER g_flushTimer;
static volatile LONG g_flushes;

static void CALLBACK FlushStats(PTP_CALLBACK_INSTANCE, void*, PTP_TIMER)
{
    InterlockedIncrement(&g_flushes);
}

extern "C" __declspec(dllexport) void Plugin_Start()
{
    g_flushTimer = CreateThreadpoolTimer(FlushStats, nullptr, nullptr);
    LARGE_INTEGER due;
    due.QuadPart = -10000LL * 30;  // 30 ms, then every 20 ms
    FILETIME ft{due.LowPart, static_cast<DWORD>(due.HighPart)};
    SetThreadpoolTimer(g_flushTimer, &ft, 20, 0);
}

extern "C" __declspec(dllexport) void Plugin_Stop()
{
    // The bug: the timer is neither cancelled (SetThreadpoolTimer with nullptr),
    // waited for (WaitForThreadpoolTimerCallbacks), nor closed.
    InterlockedExchange(&g_flushes, 0);
}

BOOL WINAPI DllMain(HINSTANCE, DWORD, LPVOID) { return TRUE; }
