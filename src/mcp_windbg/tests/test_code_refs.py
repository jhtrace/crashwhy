"""Hermetic tests for code_refs: parsing of real cdb output captured from the
evaluation dumps, and the decisions built on it."""

from mcp_windbg import code_refs as c

UB_WAIT_EVENT = [
    "scenarios!FlushCacheToDisk+0xb [D:\\a\\build\\app.cpp @ 328]:",
    "00007ff7`f3cb8c6b ff1597440100    call    qword ptr [scenarios!_imp_AcquireSRWLockExclusive (00007ff7`f3ccd108)]",
    "00007ff7`f3cb8c71 b9c8000000      mov     ecx,0C8h",
    "00007ff7`f3cb8c76 ff150c440100    call    qword ptr [scenarios!_imp_Sleep (00007ff7`f3ccd088)]",
    "00007ff7`f3cb8c7c 488b0d4d1f0100  mov     rcx,qword ptr [scenarios!g_journalDone (00007ff7`f3ccabd0)]",
    "00007ff7`f3cb8c83 baffffffff      mov     edx,0FFFFFFFFh",
    "00007ff7`f3cb8c88 ff150a440100    call    qword ptr [scenarios!_imp_WaitForSingleObject (00007ff7`f3ccd098)]",
]

UB_SRW_NOPDB = [
    "scenarios+0x8934:",
    "00007ff7`f3cb8934 488d0d6d220100  lea     rcx,[scenarios+0x1aba8 (00007ff7`f3ccaba8)]",
    "00007ff7`f3cb893b ff156f470100    call    qword ptr [scenarios+0x1d0b0 (00007ff7`f3ccd0b0)]",
    "00007ff7`f3cb8941 b92c010000      mov     ecx,12Ch",
    "00007ff7`f3cb8946 ff153c470100    call    qword ptr [scenarios+0x1d088 (00007ff7`f3ccd088)]",
    "00007ff7`f3cb894c 488d0d05220100  lea     rcx,[scenarios+0x1ab58 (00007ff7`f3ccab58)]",
    "00007ff7`f3cb8953 ff158f470100    call    qword ptr [scenarios+0x1d0e8 (00007ff7`f3ccd0e8)]",
]


def test_instructions_keep_the_function_and_the_operands():
    instrs = c.parse_instructions(UB_WAIT_EVENT)
    assert len(instrs) == 6
    assert instrs[0].function == "scenarios!FlushCacheToDisk"
    assert instrs[3].memrefs == [("scenarios!g_journalDone", 0x7FF7F3CCABD0)]


def test_a_wait_on_an_event_names_the_variable_that_holds_the_handle():
    wait = c.decode_wait(c.parse_instructions(UB_WAIT_EVENT), lambda t: c._API.get(c.api_name(t)))
    assert wait == ("wait", 0x7FF7F3CCABD0, "scenarios!g_journalDone", "value", None)


def test_without_symbols_the_waiting_thread_names_the_import():
    instrs = c.parse_instructions(UB_SRW_NOPDB)
    wait = c.decode_wait(instrs, lambda t: None, c._STATE_ACTION["srw_wait"])
    assert wait == ("acquire", 0x7FF7F3CCAB58, "scenarios+0x1ab58", "address", "@7ff7f3ccd0e8")


def test_the_global_a_crash_read_its_pointer_from_is_found():
    before = c.parse_instructions([
        "scenarios!HandleRequest [D:\\a\\build\\app.cpp @ 450]:",
        "00007ff7`f3cb8d20 488b05b91e0100  mov     rax,qword ptr [scenarios!g_config (00007ff7`f3ccabe0)]",
    ])
    at = c.parse_instructions([
        "scenarios!HandleRequest+0x7 [D:\\a\\build\\app.cpp @ 451]:",
        "00007ff7`f3cb8d27 8b4024          mov     eax,dword ptr [rax+24h]",
    ])
    assert c.decode_fault_load(before, at) == (0x7FF7F3CCABE0, "scenarios!g_config")


def test_stores_of_null_and_copies_are_told_apart():
    hit = c.parse_instructions([
        "00007ff6`c69a911d 48c705b81a010000000000 mov qword ptr [scenarios+0x1abe0 (00007ff6`c69babe0)],0"])[0]
    assert c._classify_hit(hit, [], 0x7FF6C69BABE0, lambda t: None) == "write 0"
    lines = [
        "00007ff7`3dc48827 488b0dc2230100  mov     rcx,qword ptr [scenarios!g_packet (00007ff7`3dc5abf0)]",
        "00007ff7`3dc4882e 4883c108        add     rcx,8",
        "00007ff7`3dc48832 e8a6790000      call    scenarios!strcpy (00007ff7`3dc501dd)",
    ]
    instrs = c.parse_instructions(lines)
    assert c._classify_hit(instrs[0], instrs[1:], 0x7FF73DC5ABF0, lambda t: None) == "call strcpy"


def test_the_heap_error_block_is_read():
    info = c.parse_heap_error([
        "Heap address:  00000167055b0000",
        "Error address: 00000167055b0890",
        "Last known valid blocks: before - 00000167055b0850, after - 00000167055b08d0",
        "Error type:    HEAP_FAILURE_BUFFER_OVERRUN",
    ])
    assert info["error address"] == "00000167055b0890"
    assert info["before"] == "00000167055b0850"
    assert "OVERRUN" in info["error type"]


def test_import_slots_are_named_from_the_image():
    slots = c.parse_import_slots([
        "  _IMAGE_IMPORT_DESCRIPTOR 00007ff79f49d7cc",
        "    KERNEL32.dll",
        "      00007FF79F49D000 Import Address Table",
        "      00007FF79F49D8A8 Import Name Table",
        "                     0 time date stamp",
        "                     0 Index of first forwarder reference",
        "",
        "       00007FFD208BFC80   F0 CreateIoCompletionPort",
        "       00007FFD208BDB00  3BD IsProcessorFeaturePresent",
    ])
    assert slots == {0x7FF79F49D000: "CreateIoCompletionPort", 0x7FF79F49D008: "IsProcessorFeaturePresent"}


def test_only_code_sections_are_searched():
    lines = [
        "SECTION HEADER #1", "   .text name", "   15A5C virtual size", "    1000 virtual address",
        "60000020 flags", "         Code", "         Execute Read",
        "SECTION HEADER #2", "   .data name", "    1200 virtual size", "   1A000 virtual address",
        "C0000040 flags", "         Read Write",
    ]
    assert c.parse_code_sections(lines) == [(0x1000, 0x15A5C)]
    assert c._data_sections(lines) == [(0x1A000, 0x1200)]


def test_a_cycle_through_three_kinds_of_wait_is_found_once():
    assert c.find_cycles({405: [407], 407: [406], 406: [405], 408: [405]}) == [[405, 407, 406]]


def test_api_names_are_normalized():
    assert c.api_name("scenarios!_imp_EnterCriticalSection") == "entercriticalsection"
    assert c.api_name("ntdll!RtlAcquireSRWLockShared") == "acquiresrwlockshared"
    assert c.api_name("KERNEL32!WaitForSingleObjectEx") == "waitforsingleobject"


def test_the_source_line_of_each_instruction_is_kept():
    instrs = c.parse_instructions(UB_WAIT_EVENT)
    assert instrs[0].source == "D:\\a\\build\\app.cpp:328"
    assert c.parse_instructions(UB_SRW_NOPDB)[0].source is None


def test_a_race_on_the_crashing_pointer_is_summed_up_with_its_lines():
    target = c.Target(0x1ABE0, "scenarios!g_config", "pointer", "the pointer the faulting instruction read through", [45])
    reader = c.Toucher("scenarios!HandleRequest", ["read"], [45], sources={"read": "app.cpp:450"})
    writer = c.Toucher("scenarios!ReloadConfig", ["read", "write 0", "write"], [44],
                       sources={"write 0": "app.cpp:433"})
    report = c.TargetReport(target, [reader, writer], True)
    c._explain(report, 45)
    assert report.summary.startswith("A race on `scenarios!g_config`")
    assert "HandleRequest (app.cpp:450)" in report.summary
    assert "ReloadConfig (app.cpp:433) and thread 44 is running it now" in report.summary
    assert report.holders == [44]


def test_a_pool_without_symbols_blocked_inside_its_tasks_is_found():
    worker = ["msvcp140!_Cnd_wait", "scenarios+0xac8e", "scenarios+0x9278", "scenarios+0xa204",
              "scenarios+0x94bc", "scenarios+0x803c", "scenarios+0x4da3", "ucrtbase!thread_start"]
    main = ["msvcp140!_Cnd_wait", "scenarios+0xac8e", "scenarios+0xc767", "scenarios+0xeaef"]
    threads = [c.ThreadView(i, worker, "cv_wait") for i in (44, 45, 46, 47)]
    threads.append(c.ThreadView(0, main, "cv_wait"))
    calls = {"scenarios+0x9278": "call    qword ptr [rax+10h]", "scenarios+0xa204": "call    qword ptr [rax+10h]",
             "scenarios+0x94bc": "call    qword ptr [rax+10h]", "scenarios+0xac8e": "call    scenarios+0xdf62 (00007ff6`8ecfdf62)",
             "scenarios+0x803c": "call    scenarios+0x197e (00007ff6`8ecf197e)",
             "scenarios+0x4da3": "call    scenarios+0x137f (00007ff6`8ecf137f)"}

    def run(command):
        out = []
        for part in command.split("; "):
            if part.startswith(".echo "):
                out.append(part[6:])
            else:
                out.append("00007ff6`8ecf0000 ff5010          " + calls[part.split()[1]])
        return out

    stalls = c.find_pool_stalls(run, threads, lambda s: s.startswith("scenarios"))
    assert len(stalls) == 1
    assert stalls[0].threads == [44, 45, 46, 47]
    assert stalls[0].dispatch == "scenarios+0x94bc"
    assert stalls[0].wait_site == "scenarios+0xac8e"
    assert stalls[0].also_waiting == [0]


def test_a_pool_waiting_for_work_in_its_own_loop_is_not_a_stall():
    worker = ["msvcp140!_Cnd_wait", "scenarios+0x803c", "scenarios+0x94bc", "scenarios+0x4da3", "ucrtbase!thread_start"]
    threads = [c.ThreadView(i, worker, "cv_wait") for i in (44, 45)]
    assert c.find_pool_stalls(lambda cmd: [], threads, lambda s: s.startswith("scenarios")) == []
