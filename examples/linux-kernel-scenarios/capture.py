"""Boot the test guest for one scenario and save the memory dump the panic leaves.

    python capture.py <bzImage> <initramfs.gz> <role number> <out vmcore> [timeout seconds]

QEMU runs the guest with a pvpanic device and -action panic=pause, so a guest panic stops
the VM instead of rebooting it. Then QMP's dump-guest-memory writes an ELF vmcore; the
vmcoreinfo device puts the kernel's VMCOREINFO note in it, which is what crash and drgn
read to find the kernel (KASLR offset, page tables, structure layouts).
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time

CMDLINE = ("console=ttyS0 panic=0 oops=panic softlockup_panic=1 watchdog_thresh=3 "
           "hung_task_panic=1 sysctl.kernel.hung_task_timeout_secs=5 rodata=off "
           "panic_on_warn=1 fab.role={role}")


class Qmp:
    def __init__(self, path):
        self.sock = socket.socket(socket.AF_UNIX)
        for _ in range(100):
            try:
                self.sock.connect(path)
                break
            except OSError:
                time.sleep(0.1)
        self.file = self.sock.makefile("rw")
        self._read()
        self.call("qmp_capabilities")

    def _read(self):
        while True:
            msg = json.loads(self.file.readline())
            if "event" not in msg:
                return msg

    def call(self, command, **args):
        self.file.write(json.dumps({"execute": command, "arguments": args}) + "\n")
        self.file.flush()
        return self._read()


def main():
    kernel, initrd, role, out = sys.argv[1:5]
    scenario = f"role {role}"
    timeout = int(sys.argv[5]) if len(sys.argv) > 5 else 180
    tmp = tempfile.mkdtemp()
    qmp_path = os.path.join(tmp, "qmp")
    kvm = os.access("/dev/kvm", os.R_OK | os.W_OK)
    args = ["qemu-system-x86_64", "-m", os.environ.get("QEMU_MEM", "512"), "-smp", "4", "-nographic", "-no-reboot",
            "-kernel", kernel, "-initrd", initrd, "-append", CMDLINE.format(role=role),
            "-device", "vmcoreinfo", "-device", "pvpanic", "-action", "panic=pause",
            "-qmp", f"unix:{qmp_path},server=on,wait=off"]
    args += ["-enable-kvm", "-cpu", "host"] if kvm else ["-cpu", "max"]
    console = open(out + ".console.txt", "w")
    vm = subprocess.Popen(args, stdout=console, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    qmp = Qmp(qmp_path)
    deadline = time.time() + timeout
    status = None
    while time.time() < deadline:
        status = qmp.call("query-status")["return"]["status"]
        if status == "guest-panicked":
            break
        time.sleep(1)
    if status != "guest-panicked" and not os.environ.get("DUMP_ANYWAY"):
        vm.kill()
        sys.exit(f"{scenario}: no panic within {timeout}s (status {status})")
    result = qmp.call("dump-guest-memory", paging=False, protocol="file:" + os.path.abspath(out))
    if "error" in result:
        vm.kill()
        sys.exit(f"{scenario}: dump failed: {result['error']}")
    qmp.call("quit")
    vm.wait(timeout=30)
    print(f"{scenario}: {os.path.getsize(out) >> 20} MiB vmcore")


if __name__ == "__main__":
    main()
