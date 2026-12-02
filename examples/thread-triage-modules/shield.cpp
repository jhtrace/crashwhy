// shield.cpp - stands in for another product's DLL injected into the process (an
// endpoint protection hook). On load it redirects the host's import of CreateFileW
// to its own filter, and the filter dereferences a policy it never loaded.
#include <windows.h>
#include <wchar.h>
#include <string.h>

struct Policy { wchar_t blockedPrefix[64]; };
static Policy* g_policy;  // loaded from the product's service, which is not running
static decltype(&CreateFileW) g_realCreateFileW;

static HANDLE WINAPI Shield_CreateFileW(LPCWSTR name, DWORD access, DWORD share, LPSECURITY_ATTRIBUTES sa,
                                        DWORD disposition, DWORD flags, HANDLE templ)
{
    if (wcsncmp(name, g_policy->blockedPrefix, wcslen(g_policy->blockedPrefix)) == 0) {
        SetLastError(ERROR_ACCESS_DENIED);
        return INVALID_HANDLE_VALUE;
    }
    return g_realCreateFileW(name, access, share, sa, disposition, flags, templ);
}

static void PatchImport(HMODULE host, const char* dll, const char* function, void* replacement, void** original)
{
    auto base = reinterpret_cast<BYTE*>(host);
    auto nt = reinterpret_cast<IMAGE_NT_HEADERS*>(base + reinterpret_cast<IMAGE_DOS_HEADER*>(base)->e_lfanew);
    auto& dir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
    for (auto d = reinterpret_cast<IMAGE_IMPORT_DESCRIPTOR*>(base + dir.VirtualAddress); d->Name; ++d) {
        if (_stricmp(reinterpret_cast<char*>(base + d->Name), dll) != 0) continue;
        auto names = reinterpret_cast<IMAGE_THUNK_DATA*>(base + d->OriginalFirstThunk);
        auto slots = reinterpret_cast<IMAGE_THUNK_DATA*>(base + d->FirstThunk);
        for (; names->u1.AddressOfData; ++names, ++slots) {
            if (IMAGE_SNAP_BY_ORDINAL(names->u1.Ordinal)) continue;
            auto byName = reinterpret_cast<IMAGE_IMPORT_BY_NAME*>(base + names->u1.AddressOfData);
            if (strcmp(byName->Name, function) != 0) continue;
            DWORD old;
            VirtualProtect(&slots->u1.Function, sizeof(void*), PAGE_READWRITE, &old);
            *original = reinterpret_cast<void*>(slots->u1.Function);
            slots->u1.Function = reinterpret_cast<ULONG_PTR>(replacement);
            VirtualProtect(&slots->u1.Function, sizeof(void*), old, &old);
        }
    }
}

BOOL WINAPI DllMain(HINSTANCE, DWORD reason, LPVOID)
{
    if (reason == DLL_PROCESS_ATTACH) {
        PatchImport(GetModuleHandleW(nullptr), "KERNEL32.dll", "CreateFileW",
                    reinterpret_cast<void*>(&Shield_CreateFileW), reinterpret_cast<void**>(&g_realCreateFileW));
    }
    return TRUE;
}
