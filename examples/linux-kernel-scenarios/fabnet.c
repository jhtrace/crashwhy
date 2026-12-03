// SPDX-License-Identifier: GPL-2.0
// fabnet.ko: our network driver, used to produce Linux kernel crash dumps for the triage
// tests. Load it with role=<n>; every role first starts the threads a real driver
// has (idle workers on a wait queue, a poller), then runs one fault.
#include <linux/delay.h>
#include <linux/kthread.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/slab.h>
#include <linux/spinlock.h>
#include <linux/wait.h>
#include <linux/workqueue.h>

static int role;
module_param(role, int, 0444);

u32 contoso_checksum(const u8 *data, size_t len);

/* ------------------------------------------------------------ driver noise */

static DECLARE_WAIT_QUEUE_HEAD(g_work_wait);
static int g_jobs;

static int fab_worker(void *arg)
{
	while (!kthread_should_stop()) {
		wait_event_interruptible(g_work_wait, g_jobs || kthread_should_stop());
		if (g_jobs)
			g_jobs--;
	}
	return 0;
}

static int fab_poller(void *arg)
{
	while (!kthread_should_stop())
		msleep(200);
	return 0;
}

static void start_driver(void)
{
	int i;

	for (i = 0; i < 6; i++)
		kthread_run(fab_worker, NULL, "fab_worker/%d", i);
	kthread_run(fab_poller, NULL, "fab_poller");
}

/* ------------------------------------------------------------ frames and cache */

static const char g_banner[] =
	"FABNET/2.1 route=EU-WEST-3 stats=on build=2026.11.30-rc4 node=fab-07 tls=on ok";

struct cache_entry {
	struct cache_entry *next;
	char key[48];
	long hits;
};

static struct kmem_cache *g_frame_cache;
static char *g_frames[4];
static struct cache_entry *g_cache;
long g_hits;

noinline void build_frame(char *frame, const char *text)
{
	while ((*frame++ = *text++) != 0)
		;
}

noinline void send_hello(int slot)
{
	build_frame(g_frames[slot], g_banner);
}

noinline void fill_cache(int slot)
{
	struct cache_entry *e = kmem_cache_alloc(g_frame_cache, GFP_KERNEL);

	snprintf(e->key, sizeof(e->key), "route-%d", slot);
	e->hits = slot;
	e->next = g_cache;
	g_cache = e;
}

noinline long trim_cache(void)
{
	struct cache_entry *e;
	long total = 0;

	for (e = g_cache; e; e = e->next)
		total += e->hits;
	return total;
}

static int cache_thread(void *arg)
{
	int i;

	g_frame_cache = kmem_cache_create("fab_frames", 64, 0, SLAB_NO_MERGE, NULL);
	for (i = 0; i < 4; i++) {
		g_frames[i] = kmem_cache_alloc(g_frame_cache, GFP_KERNEL);
		fill_cache(i);
	}
	for (i = 0; i < 4; i++)
		send_hello(i);
	msleep(100);
	g_hits = trim_cache();
	return 0;
}

/* ------------------------------------------------------------ ring buffer */

struct ring {
	u8 *data;
	size_t len;
};

struct ring *g_ring;
u32 g_ring_sum;

noinline void map_ring(size_t len)
{
	g_ring = kmalloc(sizeof(*g_ring), GFP_KERNEL);
	g_ring->data = kzalloc(len, GFP_KERNEL);
	g_ring->len = len;
}

noinline void reset_ring(void)
{
	kfree(g_ring->data);
	kfree(g_ring);
}

noinline void pump_ring(void)
{
	g_ring_sum = contoso_checksum(g_ring->data, g_ring->len);
}

struct link_event {
	char text[16];
};

static struct link_event *g_events[4];

noinline void log_link_event(int port)
{
	struct link_event *ev = kmalloc(sizeof(*ev), GFP_KERNEL);

	snprintf(ev->text, sizeof(ev->text), "link up port %d", port);
	g_events[port & 3] = ev;
}

static int ring_thread(void *arg)
{
	map_ring(4096);
	pump_ring();
	migrate_disable();
	reset_ring();
	log_link_event(3);
	migrate_enable();
	msleep(50);
	pump_ring();
	return 0;
}

/* ------------------------------------------------------------ routes and stats */

static DEFINE_SPINLOCK(g_route_lock);
static DEFINE_SPINLOCK(g_stats_lock);
static int g_routes, g_published;

noinline void update_routes(void)
{
	spin_lock(&g_route_lock);
	g_routes++;
	mdelay(100);
	spin_lock(&g_stats_lock);
	g_published = g_routes;
	spin_unlock(&g_stats_lock);
	spin_unlock(&g_route_lock);
}

noinline void publish_stats(void)
{
	spin_lock(&g_stats_lock);
	mdelay(100);
	spin_lock(&g_route_lock);
	g_published = g_routes;
	spin_unlock(&g_route_lock);
	spin_unlock(&g_stats_lock);
}

static int routes_thread(void *arg)
{
	update_routes();
	return 0;
}

static int stats_thread(void *arg)
{
	publish_stats();
	return 0;
}

/* ------------------------------------------------------------ config and peers */

static DEFINE_MUTEX(g_cfg_lock);
static DEFINE_MUTEX(g_peer_lock);
static int g_cfg_gen, g_peers;

noinline void reload_config(void)
{
	mutex_lock(&g_cfg_lock);
	g_cfg_gen++;
	msleep(100);
	mutex_lock(&g_peer_lock);
	g_peers = g_cfg_gen;
	mutex_unlock(&g_peer_lock);
	mutex_unlock(&g_cfg_lock);
}

noinline void add_peer(void)
{
	mutex_lock(&g_peer_lock);
	g_peers++;
	msleep(100);
	mutex_lock(&g_cfg_lock);
	g_cfg_gen = g_peers;
	mutex_unlock(&g_cfg_lock);
	mutex_unlock(&g_peer_lock);
}

noinline void read_peers(void)
{
	mutex_lock(&g_peer_lock);
	g_peers += 0;
	mutex_unlock(&g_peer_lock);
}

static int reload_thread(void *arg)
{
	reload_config();
	return 0;
}

static int peer_thread(void *arg)
{
	add_peer();
	return 0;
}

static int reader_thread(void *arg)
{
	msleep(300);
	read_peers();
	return 0;
}

/* ------------------------------------------------------------ records */

static DEFINE_MUTEX(g_db_lock);
static int g_records;

noinline int save_record(const char *name)
{
	mutex_lock(&g_db_lock);
	if (!name || !name[0])
		return -EINVAL;
	g_records++;
	mutex_unlock(&g_db_lock);
	return 0;
}

noinline void flush_db(void)
{
	mutex_lock(&g_db_lock);
	g_records = 0;
	mutex_unlock(&g_db_lock);
}

static int saver_thread(void *arg)
{
	save_record("alpha");
	save_record("");
	return 0;
}

static int flusher_thread(void *arg)
{
	msleep(100);
	flush_db();
	return 0;
}

/* ------------------------------------------------------------ sessions */

struct session {
	int id;
	char user[32];
};

static struct session *g_session;
int g_last_len;

noinline void close_session(void)
{
	struct session *s = g_session;

	g_session = NULL;
	kfree(s);
}

noinline void on_disconnect(void)
{
	close_session();
}

noinline int handle_request(const char *what)
{
	return strlen(what) + strlen(g_session->user);
}

static void request_work_fn(struct work_struct *w)
{
	g_last_len = handle_request("stats");
}

static DECLARE_WORK(g_request_work, request_work_fn);

static int session_thread(void *arg)
{
	g_session = kzalloc(sizeof(*g_session), GFP_KERNEL);
	strscpy(g_session->user, "operator", sizeof(g_session->user));
	g_last_len = handle_request("status");
	on_disconnect();
	msleep(50);
	schedule_work(&g_request_work);
	return 0;
}

/* ------------------------------------------------------------ timers and plugins */

typedef void (*fab_timer_fn)(void *ctx);

struct fab_timer {
	fab_timer_fn fn;
	void *ctx;
	const char *name;
};

static struct fab_timer g_timers[8];
static DEFINE_SPINLOCK(g_timer_lock);

int fabnet_register_timer(fab_timer_fn fn, void *ctx, const char *name)
{
	int i;

	spin_lock(&g_timer_lock);
	for (i = 0; i < 8; i++) {
		if (!g_timers[i].fn) {
			g_timers[i].fn = fn;
			g_timers[i].ctx = ctx;
			g_timers[i].name = name;
			spin_unlock(&g_timer_lock);
			return i;
		}
	}
	spin_unlock(&g_timer_lock);
	return -1;
}
EXPORT_SYMBOL(fabnet_register_timer);

void fabnet_unregister_timer(int id)
{
	spin_lock(&g_timer_lock);
	if (id >= 0 && id < 8)
		memset(&g_timers[id], 0, sizeof(g_timers[id]));
	spin_unlock(&g_timer_lock);
}
EXPORT_SYMBOL(fabnet_unregister_timer);

static void heartbeat(void *ctx)
{
}

noinline void run_timers(void)
{
	struct fab_timer t;
	int i;

	for (i = 0; i < 8; i++) {
		spin_lock(&g_timer_lock);
		t = g_timers[i];
		spin_unlock(&g_timer_lock);
		if (t.fn)
			t.fn(t.ctx);
	}
}

static int timer_thread(void *arg)
{
	while (!kthread_should_stop()) {
		run_timers();
		msleep(50);
	}
	return 0;
}

/* ------------------------------------------------------------ billing */

noinline long rate_for(int plan)
{
	static const long rates[] = { 0, 120, 250, 990 };

	return rates[plan & 3];
}

noinline long compute_fee(int plan, int units)
{
	long rate = rate_for(plan);

	return rate * units / 100;
}

long g_total;

noinline void warm_caches(void)
{
	/* Touches the hot code so the first request does not take the cache misses. */
	volatile u8 *p = (volatile u8 *)compute_fee;
	int i;

	for (i = 0; i < 48; i++) {
		if (p[i] == 0xe8) {
			p[i + 4] ^= 0x80;
			break;
		}
	}
}

static int billing_thread(void *arg)
{
	int i;

	warm_caches();
	msleep(50);
	for (i = 0; i < 4; i++)
		g_total += compute_fee(i, 10);
	return 0;
}

/* ------------------------------------------------------------ module */

static int __init fabnet_init(void)
{
	start_driver();
	if (role == 1) {
		kthread_run(cache_thread, NULL, "fab_cache");
	} else if (role == 2) {
		kthread_run(ring_thread, NULL, "fab_ring");
	} else if (role == 3) {
		struct task_struct *a = kthread_create(routes_thread, NULL, "fab_routes");
		struct task_struct *b = kthread_create(stats_thread, NULL, "fab_stats");

		kthread_bind(a, 0);
		kthread_bind(b, 1);
		wake_up_process(a);
		wake_up_process(b);
	} else if (role == 4) {
		int i;

		kthread_run(reload_thread, NULL, "fab_reload");
		kthread_run(peer_thread, NULL, "fab_peer");
		for (i = 0; i < 3; i++)
			kthread_run(reader_thread, NULL, "fab_reader/%d", i);
	} else if (role == 5) {
		int i;

		kthread_run(saver_thread, NULL, "fab_saver");
		for (i = 0; i < 3; i++)
			kthread_run(flusher_thread, NULL, "fab_flush/%d", i);
	} else if (role == 6) {
		kthread_run(session_thread, NULL, "fab_session");
	} else if (role == 7) {
		fabnet_register_timer(heartbeat, NULL, "heartbeat");
		kthread_run(timer_thread, NULL, "fab_timers");
	} else if (role == 8) {
		kthread_run(billing_thread, NULL, "fab_billing");
	}
	return 0;
}

static void __exit fabnet_exit(void)
{
}

module_init(fabnet_init);
module_exit(fabnet_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("fabnet test driver");
