"""QR Code Model 2, byte mode, error correction level L."""

from __future__ import annotations

import re

# ISO/IEC 18004 block parameters, indexed by QR version.
QR_ECC = (
    0,
    7,
    10,
    15,
    20,
    26,
    18,
    20,
    24,
    30,
    18,
    20,
    24,
    26,
    30,
    22,
    24,
    28,
    30,
    28,
    28,
    28,
    28,
    30,
    30,
    26,
    28,
    30,
    30,
    30,
    30,
    30,
    30,
    30,
    30,
    30,
    30,
    30,
    30,
    30,
    30,
)
QR_BLOCKS = (
    0,
    1,
    1,
    1,
    1,
    1,
    2,
    2,
    2,
    2,
    4,
    4,
    4,
    4,
    4,
    6,
    6,
    6,
    6,
    7,
    8,
    8,
    9,
    9,
    10,
    12,
    12,
    12,
    13,
    14,
    15,
    16,
    17,
    18,
    19,
    19,
    20,
    21,
    22,
    24,
    25,
)


def qr_ecc(data, count):
    def multiply(a, b):
        product = 0
        while b:
            if b & 1:
                product ^= a
            b >>= 1
            a = (a << 1) ^ (0x11D if a & 128 else 0)
        return product

    divisor, root = [1], 1
    for _ in range(count):
        new = [*divisor, 0]
        for i, c in enumerate(divisor):
            new[i + 1] ^= multiply(c, root)
        divisor, root = new, multiply(root, 2)
    packet = list(data) + [0] * count
    for i in range(len(data)):
        lead = packet[i]
        if lead:
            for j, c in enumerate(divisor):
                packet[i + j] ^= multiply(lead, c)
    return packet[-count:]


def qr_payload(text):
    raw = text.encode("utf-8")
    for ver in range(1, 41):
        bits = 8 if ver < 10 else 16
        modules = (16 * ver + 128) * ver + 64
        if ver >= 2:
            n = ver // 7 + 2
            modules -= 25 * n * n - 10 * n - 55
        if ver >= 7:
            modules -= 36
        per, blocks = QR_ECC[ver], QR_BLOCKS[ver]
        capacity = modules // 8 - per * blocks
        if len(raw) * 8 + 4 + bits <= capacity * 8:
            break
    else:
        raise ValueError("链接过长，请改用较短的口令")
    stream = "0100" + format(len(raw), f"0{bits}b") + "".join(f"{b:08b}" for b in raw) + "0000"
    data = [int(stream[i : i + 8], 2) for i in range(0, len(stream), 8)]
    data.extend((0xEC, 0x11)[i % 2] for i in range(capacity - len(data)))
    small, extra = divmod(capacity, blocks)
    packets, checks = [], []
    start = 0
    for pos in range(blocks):
        length = small + int(pos >= blocks - extra)
        packets.append(data[start : start + length])
        checks.append(qr_ecc(packets[-1], per))
        start += length
    seq = [
        block[i]
        for group in (packets, checks)
        for i in range(max(map(len, group)))
        for block in group
        if i < len(block)
    ]
    return ver, "".join(f"{b:08b}" for b in seq)


def qr_matrix(text):
    ver, bits = qr_payload(text)
    size = 4 * ver + 17
    matrix = [[None] * size for _ in range(size)]

    def square(cx, cy, radius, dark):
        for y in range(max(0, cy - radius), min(size, cy + radius + 1)):
            for x in range(max(0, cx - radius), min(size, cx + radius + 1)):
                matrix[y][x] = int(max(abs(x - cx), abs(y - cy)) in dark)

    for n in range(size):
        matrix[n][6] = matrix[6][n] = 1 - n % 2
    for x, y in ((3, 3), (size - 4, 3), (3, size - 4)):
        square(x, y, 4, {0, 1, 3})
    if ver >= 2:
        count = ver // 7 + 2
        step = 26 if ver == 32 else (ver * 4 + count * 2 + 1) // (2 * count - 2) * 2
        centers = [6] + [size - 7 - i * step for i in reversed(range(count - 1))]
        for y in centers:
            for x in centers:
                if (x, y) not in {(6, 6), (6, size - 7), (size - 7, 6)}:
                    square(x, y, 2, {0, 2})

    def bch(value, poly, width):
        remainder = value << width
        while remainder.bit_length() > width:
            remainder ^= poly << (remainder.bit_length() - width - 1)
        return value << width | remainder

    if ver >= 7:
        encoded = bch(ver, 0x1F25, 12)
        for i in range(18):
            p, q = size - 11 + i % 3, i // 3
            matrix[q][p] = matrix[p][q] = (encoded >> i) & 1

    def format_bits(target, mask):
        fmt = bch(8 | mask, 0x537, 10) ^ 0x5412
        coords = (
            [(8, i) for i in range(6)]
            + [(8, 7), (8, 8), (7, 8)]
            + [(i, 8) for i in range(5, -1, -1)]
        )
        mirror = [(size - 1 - i, 8) for i in range(8)] + [(8, size - 7 + i) for i in range(7)]
        for i, ((x, y), (u, v)) in enumerate(zip(coords, mirror, strict=True)):
            target[y][x] = target[v][u] = (fmt >> i) & 1
        target[size - 8][8] = 1

    format_bits(matrix, 0)
    points = []
    col, up = size - 1, True
    while col > 0:
        if col == 6:
            col -= 1
        for row in range(size - 1, -1, -1) if up else range(size):
            for x in (col, col - 1):
                if matrix[row][x] is None:
                    points.append((x, row))
        up = not up
        col -= 2

    def penalty(m):
        total = 0
        for line in [*m, *zip(*m, strict=True)]:
            s = "".join(map(str, line))
            total += sum(len(repeat[0]) - 2 for repeat in re.finditer(r"0{5,}|1{5,}", s))
            total += 40 * (s.count("00001011101") + s.count("10111010000"))
        total += sum(
            3
            for a, b in zip(m, m[1:], strict=False)
            for x in range(size - 1)
            if a[x] == a[x + 1] == b[x] == b[x + 1]
        )
        total += 10 * (abs(sum(map(sum, m)) * 20 - size * size * 10) // (size * size))
        return total

    best, score = None, None
    for mask in range(8):
        trial = [row.copy() for row in matrix]
        for i, (x, y) in enumerate(points):
            test = (
                (x + y) % 2,
                y % 2,
                x % 3,
                (x + y) % 3,
                (y // 2 + x // 3) % 2,
                x * y % 2 + x * y % 3,
                (x * y % 2 + x * y % 3) % 2,
                ((x + y) % 2 + x * y % 3) % 2,
            )[mask]
            trial[y][x] = int(i < len(bits) and bits[i] == "1") ^ int(test == 0)
        format_bits(trial, mask)
        value = penalty(trial)
        if score is None or value < score:
            best, score = trial, value
    return best


def qr_text(url, ansi=False):
    rows = qr_matrix(url)
    quiet = [0] * (len(rows) + 8)
    padded = [quiet] * 4 + [[0] * 4 + r + [0] * 4 for r in rows] + [quiet] * 5
    lines = []
    for a, b in zip(padded[::2], padded[1::2], strict=True):
        line = "".join(" ▀▄█"[top + 2 * bottom] for top, bottom in zip(a, b, strict=True))
        lines.append("\033[30;107m" + line + "\033[0m" if ansi else line)
    return "\n".join(lines)
