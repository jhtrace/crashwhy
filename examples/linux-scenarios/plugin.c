/* plugin.so: one of our own plugins. It registers a flush timer with the host
 */
#include <stdio.h>
#include <stdlib.h>

typedef void (*timer_fn)(void *);
extern int RegisterTimer(timer_fn fn, void *ctx, const char *name);
extern void UnregisterTimer(int id);

struct FlushState { int pending; char path[64]; };
static struct FlushState *g_state;
static int g_timer = -1;

static void OnFlush(void *ctx)
{
    struct FlushState *s = (struct FlushState *)ctx;
    if (s->pending) s->pending = 0;
}

int plugin_init(void)
{
    g_state = (struct FlushState *)calloc(1, sizeof *g_state);
    snprintf(g_state->path, sizeof g_state->path, "/var/lib/fabd/flush");
    g_timer = RegisterTimer(OnFlush, g_state, "plugin-flush");
    return 0;
}

void plugin_shutdown(void)
{
    free(g_state);
    g_state = NULL;
}
