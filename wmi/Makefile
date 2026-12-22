# SPDX-License-Identifier: GPL-2.0-only
KREL ?= $(shell uname -r)
KDIR ?= /lib/modules/$(KREL)/build
OUT := $(CURDIR)/build
HOSTCC ?= cc
KBUILD_CC ?= x86_64-linux-gnu-gcc
CFLAGS_TEST := -std=c11 -Wall -Wextra -Werror -Wconversion -pedantic -g
SAN_FLAGS := -O1 -fno-omit-frame-pointer -fsanitize=address,undefined -fno-sanitize-recover=all
DEBS ?= $(OUT)/vm-debs

.PHONY: all module check vm-test vm-deps
all: module

module: | $(OUT)
	$(MAKE) -C "$(KDIR)" M="$(CURDIR)" MO="$(OUT)" CC="$(KBUILD_CC)" W=1 modules

$(OUT):
	mkdir -p "$@"

check: module
	$(HOSTCC) $(CFLAGS_TEST) -O2 -I. tests/test_decode.c -o "$(OUT)/test_decode"
	"$(OUT)/test_decode"
	$(HOSTCC) $(CFLAGS_TEST) $(SAN_FLAGS) -I. tests/test_decode.c -o "$(OUT)/test_sanitize"
	ASAN_OPTIONS=detect_leaks=0 "$(OUT)/test_sanitize"

vm-deps:
	python3 -I -B tests/vm_deps.py --release "$(KREL)" --download

vm-test: check
	python3 -I -B tests/vm_test.py --release "$(KREL)" --debs "$(DEBS)"

.PHONY: vm-signed vm-package
vm-signed:
	python3 -I -B verify.py
	python3 -I -B tests/vm_test.py --signed --release "$(KREL)" --debs "$(DEBS)"

vm-package:
	python3 -I -B tests/vm_test.py --package "$(CURDIR)/../px13-uma-switch_1.4.0-1_amd64.deb" --debs "$(DEBS)"
