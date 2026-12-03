/* libvendor.so: stands in for another company's library. Built without debug
 * info and stripped, as a vendor ships it. */
#include <stddef.h>
#include <stdint.h>

uint32_t vendor_checksum(const unsigned char *data, size_t len)
{
    uint32_t sum = 0x811c9dc5u;
    for (size_t i = 0; i < len; i++) {
        sum ^= data[i];
        sum *= 0x01000193u;
    }
    return sum;
}

int vendor_render(char *out, size_t cap, const char *name, int value)
{
    size_t n = 0;
    while (name[n] && n + 1 < cap) { out[n] = name[n]; n++; }
    if (n + 12 < cap) {
        out[n++] = '=';
        int v = value < 0 ? -value : value;
        char tmp[12]; int t = 0;
        do { tmp[t++] = (char)('0' + v % 10); v /= 10; } while (v);
        if (value < 0) out[n++] = '-';
        while (t) out[n++] = tmp[--t];
    }
    out[n] = 0;
    return (int)n;
}
