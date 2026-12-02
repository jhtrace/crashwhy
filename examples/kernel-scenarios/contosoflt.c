// contosoflt.c - a vendor's inspection driver (export driver, shipped without symbols).
// Flt_Inspect hashes the buffer it is given; it trusts the caller's pointer.

#include <ntddk.h>

DRIVER_INITIALIZE DriverEntry;

static volatile ULONG g_inspected;

__declspec(dllexport) NTSTATUS Flt_Inspect(const UCHAR* data, ULONG length, ULONG* verdict)
{
    ULONG hash = 2166136261u, i;
    for (i = 0; i < length; ++i)
        hash = (hash ^ data[i]) * 16777619u;
    InterlockedIncrement((volatile LONG*)&g_inspected);
    *verdict = hash & 1;
    return STATUS_SUCCESS;
}

__declspec(dllexport) NTSTATUS DllInitialize(PUNICODE_STRING registryPath)
{
    UNREFERENCED_PARAMETER(registryPath);
    return STATUS_SUCCESS;
}

__declspec(dllexport) NTSTATUS DllUnload(void)
{
    return STATUS_SUCCESS;
}

NTSTATUS DriverEntry(PDRIVER_OBJECT driver, PUNICODE_STRING registryPath)
{
    UNREFERENCED_PARAMETER(driver);
    UNREFERENCED_PARAMETER(registryPath);
    return STATUS_SUCCESS;
}
