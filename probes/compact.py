#!/usr/bin/env python3
"""Join the free RAM into 2 MiB blocks without root, before a large load.   compact.py GIB

After a day of use the free RAM is in small pieces. The engine asks for 2 MiB pages; when none are left the kernel reclaims memory to make
some and swaps the desktop's programs out, with 28 GiB free (measured 2026-12-24: 264 MiB). This program fills GIB with small pages (they
take the pieces), asks the kernel to turn them into large ones (MADV_COLLAPSE: the kernel moves other pages out of the way) and exits."""
import mmap, sys
N = 256 << 20; H = 2 << 20; NOHUGE, HUGE, POPULATE, COLLAPSE = 15, 14, 23, 25; M = []
for _ in range(int(float(sys.argv[1]) * 4)):
    m = mmap.mmap(-1, N, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS); m.madvise(NOHUGE); m.madvise(POPULATE); M.append(m)
for m in M:
    m.madvise(HUGE)
    for o in range(0, N - H, H):
        try: m.madvise(COLLAPSE, o, H)
        except OSError: pass                                 # this piece could not be moved; the next ones may
