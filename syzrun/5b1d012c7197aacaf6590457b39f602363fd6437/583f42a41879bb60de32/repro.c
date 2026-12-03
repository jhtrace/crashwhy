// https://syzkaller.appspot.com/bug?id=0a557b5640efcff9b933c25e4f03079c5fd9dec7
#define _GNU_SOURCE
#include <endian.h>
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
#include <linux/types.h>
#include <linux/usb/ch9.h>

#if __has_include(<linux/usb/raw_gadget.h>)
#include <linux/usb/raw_gadget.h>
#endif

#undef htole16
#if __BYTE_ORDER == __LITTLE_ENDIAN
#define htole16(x) ((uint16_t)(x))
#else
#define htole16(x) ((uint16_t)((((uint16_t)(x) & 0xff00) >> 8) | (((uint16_t)(x) & 0x00ff) << 8)))
#endif

#ifndef USB_RAW_IOCTL_INIT
#define UDC_NAME_LENGTH_MAX 128

struct usb_raw_init {
	__u8 driver_name[UDC_NAME_LENGTH_MAX];
	__u8 device_name[UDC_NAME_LENGTH_MAX];
	__u8 speed;
};

enum usb_raw_event_type {
	USB_RAW_EVENT_INVALID = 0,
	USB_RAW_EVENT_CONNECT = 1,
	USB_RAW_EVENT_CONTROL = 2,
};

struct usb_raw_event {
	__u32 type;
	__u32 length;
	__u8 data[];
};

struct usb_raw_ep_io {
	__u16 ep;
	__u16 flags;
	__u32 length;
	__u8 data[];
};

#define USB_RAW_IOCTL_INIT		_IOW('U', 0, struct usb_raw_init)
#define USB_RAW_IOCTL_RUN		_IO('U', 1)
#define USB_RAW_IOCTL_EVENT_FETCH	_IOR('U', 2, struct usb_raw_event)
#define USB_RAW_IOCTL_EP0_WRITE		_IOW('U', 3, struct usb_raw_ep_io)
#define USB_RAW_IOCTL_EP0_READ		_IOWR('U', 4, struct usb_raw_ep_io)
#define USB_RAW_IOCTL_CONFIGURE		_IO('U', 9)
#define USB_RAW_IOCTL_EP0_STALL		_IO('U', 12)
#endif

static const struct usb_device_descriptor dev_desc = {
	.bLength = sizeof(struct usb_device_descriptor),
	.bDescriptorType = USB_DT_DEVICE,
	.bcdUSB = htole16(0x0200),
	.bDeviceClass = 0,
	.bDeviceSubClass = 0,
	.bDeviceProtocol = 0,
	.bMaxPacketSize0 = 64,
	.idVendor = htole16(0x0b95),
	.idProduct = htole16(0x772a),
	.bcdDevice = htole16(0x0001),
	.iManufacturer = 0,
	.iProduct = 0,
	.iSerialNumber = 0,
	.bNumConfigurations = 1,
};

static const struct {
	struct usb_config_descriptor config;
	struct usb_interface_descriptor intf;
	struct usb_endpoint_descriptor ep_out;
	struct usb_endpoint_descriptor ep_in;
} __attribute__((packed)) config_bundle = {
	.config = {
		.bLength = sizeof(struct usb_config_descriptor),
		.bDescriptorType = USB_DT_CONFIG,
		.wTotalLength = htole16(sizeof(config_bundle)),
		.bNumInterfaces = 1,
		.bConfigurationValue = 1,
		.iConfiguration = 0,
		.bmAttributes = 0x80,
		.bMaxPower = 50,
	},
	.intf = {
		.bLength = sizeof(struct usb_interface_descriptor),
		.bDescriptorType = USB_DT_INTERFACE,
		.bInterfaceNumber = 0,
		.bAlternateSetting = 0,
		.bNumEndpoints = 2,
		.bInterfaceClass = 0xff,
		.bInterfaceSubClass = 0xff,
		.bInterfaceProtocol = 0x00,
		.iInterface = 0,
	},
	.ep_out = {
		.bLength = sizeof(struct usb_endpoint_descriptor),
		.bDescriptorType = USB_DT_ENDPOINT,
		.bEndpointAddress = 0x02,
		.bmAttributes = USB_ENDPOINT_XFER_BULK,
		.wMaxPacketSize = htole16(512),
		.bInterval = 0,
	},
	.ep_in = {
		.bLength = sizeof(struct usb_endpoint_descriptor),
		.bDescriptorType = USB_DT_ENDPOINT,
		.bEndpointAddress = 0x82,
		.bmAttributes = USB_ENDPOINT_XFER_BULK,
		.wMaxPacketSize = htole16(512),
		.bInterval = 0,
	},
};

static void ep0_write(int fd, const void *data, uint32_t len)
{
	struct {
		struct usb_raw_ep_io io;
		uint8_t data[512];
	} req;

	memset(&req, 0, sizeof(req));
	if (len > sizeof(req.data))
		len = sizeof(req.data);
	req.io.ep = 0;
	req.io.flags = 0;
	req.io.length = len;
	if (data && len)
		memcpy(req.data, data, len);

	int res = ioctl(fd, USB_RAW_IOCTL_EP0_WRITE, &req);
	if (res < 0)
		printf("[-] EP0_WRITE failed (len=%u): %s\n", len, strerror(errno));
}

static void ep0_read_ack(int fd, uint32_t len)
{
	struct {
		struct usb_raw_ep_io io;
		uint8_t data[512];
	} req;

	memset(&req, 0, sizeof(req));
	if (len > sizeof(req.data))
		len = sizeof(req.data);
	req.io.ep = 0;
	req.io.flags = 0;
	req.io.length = len;

	int res = ioctl(fd, USB_RAW_IOCTL_EP0_READ, &req);
	if (res < 0)
		printf("[-] EP0_READ failed (len=%u): %s\n", len, strerror(errno));
}

static volatile sig_atomic_t stop = 0;

static void sigalrm_handler(int sig)
{
	(void)sig;
	stop = 1;
}

int main(void)
{
	setvbuf(stdout, NULL, _IONBF, 0);
	printf("[+] Starting reproducer for 'suspicious RCU usage in phy_detach'...\n");

	struct sigaction sa;
	memset(&sa, 0, sizeof(sa));
	sa.sa_handler = sigalrm_handler;
	if (sigaction(SIGALRM, &sa, NULL) < 0) {
		printf("[-] Failed to setup SIGALRM handler: %s\n", strerror(errno));
		exit(1);
	}
	printf("[+] SIGALRM handler installed.\n");

	int fd = open("/dev/raw-gadget", O_RDWR);
	if (fd < 0) {
		printf("[-] Failed to open /dev/raw-gadget: %s\n", strerror(errno));
		exit(1);
	}
	printf("[+] open /dev/raw-gadget successful.\n");

	struct usb_raw_init init;
	int init_ok = 0;
	char udc_name[128] = {0};

	for (int i = 0; i < 32; i++) {
		memset(&init, 0, sizeof(init));
		strncpy((char *)init.driver_name, "dummy_udc", sizeof(init.driver_name) - 1);
		snprintf((char *)init.device_name, sizeof(init.device_name), "dummy_udc.%d", i);
		init.speed = USB_SPEED_HIGH;

		int res = ioctl(fd, USB_RAW_IOCTL_INIT, &init);
		if (res == 0) {
			snprintf(udc_name, sizeof(udc_name), "dummy_udc.%d", i);
			init_ok = 1;
			break;
		}
	}

	if (!init_ok) {
		printf("[-] Failed to initialize raw gadget on dummy_udc: %s\n", strerror(errno));
		close(fd);
		exit(1);
	}
	printf("[+] ioctl(USB_RAW_IOCTL_INIT) successful on %s.\n", udc_name);

	int res = ioctl(fd, USB_RAW_IOCTL_RUN, 0);
	if (res < 0) {
		printf("[-] Failed to ioctl(USB_RAW_IOCTL_RUN): %s\n", strerror(errno));
		close(fd);
		exit(1);
	}
	printf("[+] ioctl(USB_RAW_IOCTL_RUN) successful.\n");

	alarm(8);
	printf("[+] Watchdog alarm set for 8 seconds.\n");

	struct {
		struct usb_raw_event event;
		uint8_t data[512];
	} ev;

	int event_count = 0;

	while (!stop) {
		memset(&ev, 0, sizeof(ev));
		ev.event.length = sizeof(ev.data);

		res = ioctl(fd, USB_RAW_IOCTL_EVENT_FETCH, &ev);
		if (res < 0) {
			if (errno == EINTR) {
				printf("[+] EVENT_FETCH interrupted by alarm.\n");
				break;
			}
			printf("[-] EVENT_FETCH failed: %s\n", strerror(errno));
			break;
		}

		event_count++;

		if (ev.event.type == USB_RAW_EVENT_CONNECT) {
			printf("[+] USB event CONNECT received.\n");
			continue;
		}

		if (ev.event.type != USB_RAW_EVENT_CONTROL)
			continue;

		struct usb_ctrlrequest *ctrl = (struct usb_ctrlrequest *)ev.event.data;
		uint8_t req_type = ctrl->bRequestType & USB_TYPE_MASK;
		uint16_t wLength = le16toh(ctrl->wLength);
		uint16_t wValue = le16toh(ctrl->wValue);

		if ((ctrl->bRequestType & USB_DIR_IN) && wLength > 0) {
			if (req_type == USB_TYPE_STANDARD) {
				if (ctrl->bRequest == USB_REQ_GET_DESCRIPTOR) {
					uint8_t desc_type = wValue >> 8;
					if (desc_type == USB_DT_DEVICE) {
						uint32_t len = sizeof(dev_desc);
						if (len > wLength)
							len = wLength;
						ep0_write(fd, &dev_desc, len);
					} else if (desc_type == USB_DT_CONFIG) {
						uint32_t len = sizeof(config_bundle);
						if (len > wLength)
							len = wLength;
						ep0_write(fd, &config_bundle, len);
					} else {
						ioctl(fd, USB_RAW_IOCTL_EP0_STALL, 0);
					}
				} else {
					ioctl(fd, USB_RAW_IOCTL_EP0_STALL, 0);
				}
			} else if (req_type == USB_TYPE_VENDOR) {
				if (ctrl->bRequest == 0x09) {
					/* AX_CMD_STATMNGSTS_REG: bit 0 (AX_HOST_EN) must be set */
					uint8_t val = 0x01;
					uint32_t len = (wLength < 1) ? wLength : 1;
					ep0_write(fd, &val, len);
				} else {
					/* Return zeros for all other vendor IN requests (node ID, phy ID, MII regs) */
					uint8_t zeros[512] = {0};
					uint32_t len = (wLength < sizeof(zeros)) ? wLength : sizeof(zeros);
					ep0_write(fd, zeros, len);
				}
			} else {
				ioctl(fd, USB_RAW_IOCTL_EP0_STALL, 0);
			}
		} else {
			/* OUT or 0-length request */
			if (req_type == USB_TYPE_STANDARD) {
				if (ctrl->bRequest == USB_REQ_SET_CONFIGURATION) {
					ep0_read_ack(fd, wLength);
					int res_c = ioctl(fd, USB_RAW_IOCTL_CONFIGURE, 0);
					if (res_c < 0)
						printf("[-] CONFIGURE failed: %s\n", strerror(errno));
					else
						printf("[+] USB device configured.\n");
				} else {
					ep0_read_ack(fd, wLength);
				}
			} else {
				/* Acknowledge vendor OUT writes */
				ep0_read_ack(fd, wLength);
			}
		}
	}

	printf("[+] Processed %d USB events. Waiting 3 seconds for kernel async logs...\n", event_count);
	sleep(3);

	res = close(fd);
	if (res < 0) {
		printf("[-] Failed to close /dev/raw-gadget: %s\n", strerror(errno));
		exit(1);
	}
	printf("[+] close /dev/raw-gadget successful.\n");

	printf("[+] Reproducer finished.\n");
	return 0;
}