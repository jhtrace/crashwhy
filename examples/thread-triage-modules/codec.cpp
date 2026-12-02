// codec.cpp - stands in for a vendor's media codec: shipped as a DLL next to the
// application, without symbols. It has a bug of its own: Codec_DecodeFrame
// ignores the capacity of the output buffer it is given.
#include <windows.h>
#include <string.h>

extern "C" __declspec(dllexport) int Codec_DecodeFrame(const unsigned char* in, int inLen, char* out, int outCap)
{
    static const char header[] = "FABRIKAM-CODEC-FRAME:";
    (void)outCap;  // the bug: never compared with what is written
    memcpy(out, header, sizeof(header) - 1);
    memcpy(out + sizeof(header) - 1, in, inLen);
    out[sizeof(header) - 1 + inLen] = 0;
    return inLen;
}

extern "C" __declspec(dllexport) unsigned Codec_Checksum(const unsigned char* data, int len)
{
    unsigned sum = 2166136261u;
    for (int i = 0; i < len; ++i) sum = (sum ^ data[i]) * 16777619u;
    return sum;
}

BOOL WINAPI DllMain(HINSTANCE, DWORD, LPVOID) { return TRUE; }
