/*
 * Minimal userspace probe for Balong Hi6921 Linux evidence.
 *
 * Target ABI from static analysis of firmware 21.321.03.01.1226:
 *   ELF32 little-endian ARM, dynamic apps linked against libc.so and
 *   vendor libraries under /app/lib.
 *
 * This file is a host-side prototype only. Do not flash or execute it on
 * the router without an authorized test plan and recovery path.
 */

#include <stdio.h>

int main(void)
{
    puts("nexa-router-lab hello");
    return 0;
}
