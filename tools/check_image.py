#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Michiel W. Beijen

"""Check that a reloader does not destroy itself while it runs.

    check_image.py RELOADER.zip...

A reloader copies its segments to their place one by one, and may write
over its own image while it does so. This follows the order of flash_all()
and fails if a segment erases data that is still to be copied, the code,
or a segment that is in place already.
"""

import struct
import sys
import zipfile
import zlib

PAGE = 4096
INTERNAL_FLASH = 0x80000
MCUBOOT_MAGIC = b'\x3d\xb8\xf3\x96'
# Where the image is loaded, and where FLASH starts in the linker scripts.
# Only the vector table comes before that, which is not needed any more.
MCUBOOT = 0x8000, 0x26000
PLAIN = 0x26000, 0x26200


def find_segments(image, load):
    """The segments[] table: the longest run of entries with a valid CRC."""
    best = []
    for first in range(0, len(image) - 15, 4):
        run = []
        for pos in range(first, len(image) - 15, 16):
            start, end, crc, data = struct.unpack_from('<4I', image, pos)
            src = data - load
            if not (start < end and 0 <= src
                    and src + end - start <= len(image)
                    and zlib.crc32(image[src:src + end - start]) == crc):
                break
            run.append((start, end, data))
        if len(run) > len(best):
            best = run
    return best


def check(image):
    """What goes wrong when this image runs, as a list of strings."""
    load, flash = MCUBOOT if image.startswith(MCUBOOT_MAGIC) else PLAIN
    segments = find_segments(image, load)
    if not segments:
        return ['cannot find the segments']

    # Everything in the image that is not segment data: code and constants
    rest, pos = [], flash
    for data, size in sorted((d, e - s) for s, e, d in segments):
        rest.append((pos, data))
        pos = max(pos, data + size)
    rest.append((pos, load + len(image)))

    problems = []
    for i, (start, end, _) in enumerate(segments):
        if start >= INTERNAL_FLASH:
            continue        # the UICR, or external flash
        needed = [('the code', *r) for r in rest]
        needed += [(f'the data of segment {j}', d, d + e - s)
                   for j, (s, e, d) in enumerate(segments) if j >= i]
        needed += [(f'segment {j}, which is in place already', s, e)
                   for j, (s, e, _) in enumerate(segments) if j < i]
        erase = start // PAGE * PAGE, (end + PAGE - 1) // PAGE * PAGE
        for what, lo, hi in needed:
            lo, hi = max(lo, erase[0]), min(hi, erase[1])
            if lo < hi:
                problems.append(f'writing segment {i} destroys {what} '
                                f'({lo:#x}-{hi:#x})')
    return problems


def main(paths):
    failed = False
    for path in paths:
        with zipfile.ZipFile(path) as z:
            name, = (n for n in z.namelist() if n.endswith('.bin'))
            problems = check(z.read(name))
        for problem in problems:
            print(f'{path}: {problem}', file=sys.stderr)
        failed = failed or bool(problems)
        if not problems:
            print(f'{path}: does not overwrite itself')
    return failed


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1:]))
