/*
 * Nexa Router OS — freestanding on-device identity probe.
 *
 * Target: Balong Hi6921 Linux userspace (ELF32 LE ARM), matching the
 * static ABI of firmware sample 21.321.03.01.1226.
 *
 * Offline host build/check only until an authorized execution channel
 * exists on the physical router. Do not copy onto the device without
 * explicit approval and a recovery plan.
 */

enum {
    SYS_WRITE = 4,
    SYS_EXIT = 1
};

static long syscall3(long number, long arg1, long arg2, long arg3)
{
    register long r7 __asm__("r7") = number;
    register long r0 __asm__("r0") = arg1;
    register long r1 __asm__("r1") = arg2;
    register long r2 __asm__("r2") = arg3;
    __asm__ __volatile__("svc #0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
    return r0;
}

void _start(void)
{
    static const char message[] =
        "Nexa Router OS probe 0.1.0\n"
        "target=balong-hi6921-armv7\n"
        "status=userspace-seed\n";
    syscall3(SYS_WRITE, 1, (long)message, (long)(sizeof message - 1));
    syscall3(SYS_EXIT, 0, 0, 0);
    for (;;) {
    }
}
