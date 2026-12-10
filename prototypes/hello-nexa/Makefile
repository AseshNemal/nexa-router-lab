CC ?= cc
CFLAGS ?= -Wall -Wextra -O2
ARM_TARGET ?= armv7-linux-gnueabi
ARM_CC ?= clang
ARM_LD ?= arm-none-eabi-ld

.PHONY: all clean arm-check

all: hello

hello: hello.c
	$(CC) $(CFLAGS) -o $@ $<

# Static freestanding ARM32 ELF for offline format checks. Not for router execution.
# On Apple Silicon: clang cross-compiles the object; GNU arm-none-eabi-ld links it.
hello_arm.o: hello_arm_freestanding.c
	$(ARM_CC) -target $(ARM_TARGET) -nostdlib -c -O2 -o $@ $<

hello-arm32: hello_arm.o
	$(ARM_LD) -o $@ $<

arm-check: hello-arm32
	python3 ../../tools/check-arm-elf.py ./hello-arm32

clean:
	rm -f hello hello-arm32 hello_arm.o
