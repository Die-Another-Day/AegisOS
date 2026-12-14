# AegisOS live ISO build notes (13 Dec 2026)

Output: phase0a-formats/aegis-v6-phase0a.iso (1,457,254,400 bytes)
SHA256: 04b5912b5ed7f16f08b5504e99691b8897dd9fd56f5b1cf7853e6519fc0156b5

Method: copied Phase 0A rootfs (phase0a-out/.build/rootfs) to iso-work/rootfs,
installed live-boot 1:20250815~deb13u1 + live-boot-initramfs-tools +
live-config 11.0.5 + live-config-systemd from Debian pool .debs (chroot apt
blocked by proxy), regenerated initramfs (live-boot + plymouth present),
emptied fstab/machine-id, mksquashfs zstd level 10 with pseudo-file ownership
fix (analyst 1000:1000 etc. + empty /proc /sys /dev /run /tmp dirs - omitting
them panics init), GRUB BIOS El Torito core (grub-mkimage i386-pc-eltorito)
+ boot_hybrid isohybrid MBR, 64M FAT32 ESP appended as GPT partition
(isohybrid-gpt-basdat) containing signed gcdx64 as EFI/BOOT/BOOTX64.EFI
(proven UEFI path), shimx64/mmx64 + signed grubx64 in EFI/BOOT and
EFI/debian (Secure Boot path present, shim chain reset-loops in OVMF -
unproven), xorriso hybrid ISO.

Verified QEMU: BIOS CD boot -> live overlay root, serial login, GUI lock
screen + PAM unlock + desktop screenshots. UEFI (OVMF) CD boot -> login +
live checks on final ISO. Live session: analyst autologin on tty1
(live-config), aegis-install available, NO persistence.

Test script: iso-work/iso-test.py; logs iso-bios2.log, iso-uefi-final.log.
