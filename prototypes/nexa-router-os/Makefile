ARM_TARGET ?= armv7-linux-gnueabi
ARM_CC ?= clang
ARM_LD ?= arm-none-eabi-ld
PROFILE ?= etc/nexa.conf
export NEXA_PREVIEW_PROFILE := $(PROFILE)

.PHONY: all clean arm-check host-scripts-check install-dry-run preview

all: arm-check

bin/nexa-probe-arm32: nexa_probe_freestanding.c
	mkdir -p bin
	$(ARM_CC) -target $(ARM_TARGET) -nostdlib -c -O2 -o bin/nexa_probe_arm.o $<
	$(ARM_LD) -o $@ bin/nexa_probe_arm.o

arm-check: bin/nexa-probe-arm32
	python3 ../../tools/check-arm-elf.py ./bin/nexa-probe-arm32

preview:
	@set -eu; \
	root=$$(mktemp -d); \
	trap 'rm -rf "$$root"' EXIT; \
	printf '%s\n' 'Nexa userspace preview on this computer'; \
	NEXA_ROOT="$$root" sh scripts/nexa-startup.sh "$$NEXA_PREVIEW_PROFILE"; \
	cat "$$root/run/identity" "$$root/log/bootstrap-status.txt"

host-scripts-check:
	sh -n scripts/nexa-startup.sh
	sh -n scripts/nexa-bootstrap.sh
	sh -n scripts/nexa-install.sh
	sh -n scripts/nexa-status.sh
	sh -n scripts/nexa-vpn-l2tp.sh
	sh -n scripts/nexa-net-custom.sh
	sh -n scripts/nexa-net-verify.sh
	sh -n scripts/nexa-choose-root.sh
	sh -n scripts/nexa-v2ray.sh
	sh -n scripts/nexa-persist.sh
	sh -n scripts/nexa-post-shell.sh
	sh -n scripts/nexa-fetch-install.sh
	sh -n scripts/nexa-channel-c-bootstrap.sh
	sh -n scripts/nexa-sim-snapshot.sh
	python3 -m py_compile ../../tools/nexa-http-serve.py ../../tools/nexa-bringup.py ../../tools/nexa-uart-paste.py

	sh -n scripts/nexa-backup-on-device.sh
	sh -n scripts/nexa-apn-prepare.sh
	sh -n scripts/nexa-verify-on-device.sh
	sh -n scripts/nexa-verify-stage.sh
	sh -n scripts/build-stage-tarball.sh
	sh -n admin/nexa-admin.sh
	sh -n admin/www/cgi-bin/status.cgi
	sh -n admin/www/cgi-bin/vpn.cgi
	sh -n admin/www/cgi-bin/net.cgi
	sh -n admin/www/cgi-bin/sim.cgi
	TARBALL=$$(sh scripts/build-stage-tarball.sh); sh scripts/nexa-verify-stage.sh "$$TARBALL"

install-dry-run: host-scripts-check
	sh ../../tools/nexa-install-dry-run.sh

clean:
	rm -f bin/nexa-probe-arm32 bin/nexa_probe_arm.o
