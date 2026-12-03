// fabplug.ko: one of our own plugins. It registers a flush callback with fabnet.
#include <linux/module.h>
#include <linux/slab.h>

typedef void (*fab_timer_fn)(void *ctx);
int fabnet_register_timer(fab_timer_fn fn, void *ctx, const char *name);
void fabnet_unregister_timer(int id);

struct flush_state {
	int pending;
	char path[64];
};

static struct flush_state *g_state;
static int g_timer = -1;

static void on_flush(void *ctx)
{
	struct flush_state *s = ctx;

	if (s->pending)
		s->pending = 0;
}

static int __init fabplug_init(void)
{
	g_state = kzalloc(sizeof(*g_state), GFP_KERNEL);
	if (!g_state)
		return -ENOMEM;
	strscpy(g_state->path, "/var/lib/fabd/flush", sizeof(g_state->path));
	g_timer = fabnet_register_timer(on_flush, g_state, "fabplug-flush");
	return 0;
}

static void __exit fabplug_exit(void)
{
	kfree(g_state);
	g_state = NULL;
}

module_init(fabplug_init);
module_exit(fabplug_exit);
MODULE_LICENSE("GPL");
