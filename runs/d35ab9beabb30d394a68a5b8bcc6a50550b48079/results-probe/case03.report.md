## Thread triage: 48 threads, 6 groups, 27 idle
Your modules (frames marked `>`): scenarios
- scenarios: built Wed Dec  2 01:48:23 2026 (6B0F78E7), D:\a\mcp-windbg\mcp-windbg\out\x64\scenarios.exe

### Most likely cause
- Thread pool starvation: every thread of this pool (4 threads running scenarios!WorkQueue::Run) is blocked inside scenarios!RenderPage (in scenarios!std::future<int>::get), and none is waiting for new work: if what they wait for is queued to this same pool, it can never start (thread pool starvation).
- Each point is read from the code and the threads below, and names the lines to check in your source.

### Threads worth a look, most suspicious first
1. 4 threads (44-47): waiting on a condition variable
   - every thread of this pool (4 threads running scenarios!WorkQueue::Run) is blocked inside scenarios!RenderPage (in scenarios!std::future<int>::get), and none is waiting for new work: if what they wait for is queued to this same pool, it can never start (thread pool starvation)
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlSleepConditionVariableSRW
      KERNELBASE!SleepConditionVariableSRW
      msvcp140!_Primitive_wait_for
      msvcp140!_Primitive_wait
      msvcp140!_Cnd_wait
    > scenarios!std::condition_variable::wait  (C:\Program Files\Microsoft Visual Studio\18\Enterprise\VC\Tools\MSVC\14.52.37025\include\mutex:537)
    > scenarios!std::_Associated_state<int>::_Get_value  (C:\Program Files\Microsoft Visual Studio\18\Enterprise\VC\Tools\MSVC\14.52.37025\include\future:314)
          class std::_Associated_state<int> * this = 0x0000020a`4bc03ee0
          bool _Get_only_once = true
          class std::unique_lock<std::mutex> _Lock = {...} - owned
    > scenarios!std::_State_manager<int>::_Get_value  (C:\Program Files\Microsoft Visual Studio\18\Enterprise\VC\Tools\MSVC\14.52.37025\include\future:771)
    > scenarios!std::future<int>::get  (C:\Program Files\Microsoft Visual Studio\18\Enterprise\VC\Tools\MSVC\14.52.37025\include\future:845)
    > scenarios!RenderPage  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:420)
    > scenarios!std::_Func_class<int>::operator()  (C:\Program Files\Microsoft Visual Studio\18\Enterprise\VC\Tools\MSVC\14.52.37025\include\functional:1057)
    > scenarios!std::_Packaged_state<int __cdecl(void)>::_Call_immediate  (C:\Program Files\Microsoft Visual Studio\18\Enterprise\VC\Tools\MSVC\14.52.37025\include\future:555)
    > scenarios!std::_Func_class<void>::operator()  (C:\Program Files\Microsoft Visual Studio\18\Enterprise\VC\Tools\MSVC\14.52.37025\include\functional:1057)
      ... 7 more frames
2. 1 thread (0): waiting on a condition variable
      ntdll!NtWaitForAlertByThreadId
      ntdll!RtlSleepConditionVariableSRW
      KERNELBASE!SleepConditionVariableSRW
      msvcp140!_Primitive_wait_for
      msvcp140!_Primitive_wait
      msvcp140!_Cnd_wait
    > scenarios!std::condition_variable::wait  (C:\Program Files\Microsoft Visual Studio\18\Enterprise\VC\Tools\MSVC\14.52.37025\include\mutex:537)
    > scenarios!std::_Associated_state<int>::_Get_value  (C:\Program Files\Microsoft Visual Studio\18\Enterprise\VC\Tools\MSVC\14.52.37025\include\future:314)
          class std::_Associated_state<int> * this = 0x0000020a`4bbc57a0
          bool _Get_only_once = true
          class std::unique_lock<std::mutex> _Lock = {...} - owned
    > scenarios!std::_State_manager<int>::_Get_value  (C:\Program Files\Microsoft Visual Studio\18\Enterprise\VC\Tools\MSVC\14.52.37025\include\future:771)
    > scenarios!std::future<int>::get  (C:\Program Files\Microsoft Visual Studio\18\Enterprise\VC\Tools\MSVC\14.52.37025\include\future:845)
    > scenarios!main  (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:561)
    > scenarios!invoke_main  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:78)
    > scenarios!__scrt_common_main_seh  (F:\1\s\src\vctools\crt\vcstartup\src\startup\exe_common.inl:288)
      kernel32!BaseThreadInitThunk
      ... 1 more frames

### Ordinary waits, one line each
- 5 x waiting on a handle or event in scenarios!WaitForShutdown (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:78) (30, 33, 36, 39, 42)
- 6 x sleeping in scenarios!PollQueue (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:61) (28, 31, 34, 37, 40, 43)
- 5 x waiting for I/O completion in scenarios!CompletionLoop (D:\a\mcp-windbg\mcp-windbg\build\app.cpp:71) (29, 32, 35, 38, 41)

### Idle, collapsed
- 27 x idle thread pool worker: ntdll!NtWaitForWorkViaWorkerFactory ... ntdll!TppWorkerThread (1-27)

### Limits of this summary
- No exception in this dump: it was taken from outside while the process ran (the last event is the debugger's wake-up). Treating it as a hang or snapshot dump; every thread, the main one included, is ranked like the others.
- this dump does not hold the critical section list (a minidump without the process's data), so `!locks` could not read lock owners; lock owners and deadlocks are not reported. A full dump (`.dump /ma`, or Task Manager's "Create dump file") has it.

### Next commands
- `~44s; kP` - waiting on a condition variable (thread 44), with parameter values
- `~0s; kP` - waiting on a condition variable (thread 0), with parameter values
