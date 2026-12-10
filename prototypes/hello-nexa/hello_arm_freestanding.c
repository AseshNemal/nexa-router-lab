/*
 * Freestanding ARM32 Linux prototype for offline ABI validation.
 *
 * Built on Apple Silicon with clang --target=armv7-linux-gnueabi.
 * Uses the Linux write/exit syscalls only. Do not execute on the router.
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
    static const char message[] = "nexa-router-lab arm32\n";
    syscall3(SYS_WRITE, 1, (long)message, (long)(sizeof message - 1));
    syscall3(SYS_EXIT, 0, 0, 0);
    for (;;) {
    }
}
