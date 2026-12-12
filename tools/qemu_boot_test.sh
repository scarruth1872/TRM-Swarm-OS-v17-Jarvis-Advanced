#!/bin/bash
# QEMU boot smoke test for this host.
#
# Host facts (hwinfo, 2026-12-12):
#   - AMD EPYC, 4 cores @ 2750 MHz, 8 GB RAM, 32 GB virtio disk
#   - This sandbox is itself a VM: no /dev/kvm, no vmx/svm passthrough
#   - => QEMU runs in TCG (software emulation) mode: correct but slow
#
# Requirements: qemu-system-x86 (sudo apt-get install qemu-system-x86),
# libarchive-tools (bsdtar) for ISO extraction. No KVM needed.
#
# Usage: tools/qemu_boot_test.sh [iso_url]
# Boots Alpine's virt kernel+initramfs, reaches a shell, runs uname,
# prints QEMU_TEST_PASSED, and powers off. Exits 0 on success.
set -euo pipefail

WORK=/tmp/qemu_test
ISO_URL="${1:-https://dl-cdn.alpinelinux.org/alpine/v3.21/releases/x86_64/alpine-virt-3.21.9-x86_64.iso}"

mkdir -p "$WORK"
if [[ ! -f "$WORK/boot/vmlinuz-virt" ]]; then
  if [[ ! -f "$WORK/alpine.iso" ]]; then
    echo "downloading $ISO_URL" >&2
    curl -sL --max-time 240 -o "$WORK/alpine.iso" "$ISO_URL"
  fi
  echo "extracting kernel+initramfs" >&2
  (cd "$WORK" && bsdtar -xf alpine.iso boot/vmlinuz-virt boot/initramfs-virt)
fi

# Keep stdin open long enough for TCG boot (~40-60 s to shell), nudge the
# tty with newlines, then run checks and power off. The stream must stay
# open until the guest answers — TCG timing varies with host load.
(
  sleep 25
  for _ in $(seq 1 14); do echo; sleep 2; done
  echo "uname -a"; sleep 2
  echo "grep -m1 'model name' /proc/cpuinfo"; sleep 2
  echo "echo QEMU_TEST_PASSED"; sleep 3
  echo "poweroff -f"; sleep 15
) | timeout 300 qemu-system-x86_64 \
    -m 1024 -smp 2 -machine pc -cpu qemu64 \
    -kernel "$WORK/boot/vmlinuz-virt" \
    -initrd "$WORK/boot/initramfs-virt" \
    -append "console=ttyS0 init=/bin/sh" \
    -nographic -no-reboot 2>&1 | tee "$WORK/boot.log" || true

grep -q "QEMU_TEST_PASSED" "$WORK/boot.log" \
  && echo "QEMU OK (TCG mode)" \
  || { echo "QEMU BOOT TEST FAILED — see $WORK/boot.log"; exit 1; }