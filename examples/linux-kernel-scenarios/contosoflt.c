// contosoflt.ko: stands in for another vendor's module. Shipped without debug info.
#include <linux/module.h>
#include <linux/types.h>

u32 contoso_checksum(const u8 *data, size_t len)
{
	u32 sum = 0x811c9dc5u;
	size_t i;

	for (i = 0; i < len; i++) {
		sum ^= data[i];
		sum *= 0x01000193u;
	}
	return sum;
}
EXPORT_SYMBOL(contoso_checksum);

MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Contoso packet filter");
