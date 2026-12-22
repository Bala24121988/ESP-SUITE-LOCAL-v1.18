"""Small QR code encoder (byte mode, error correction level M) with SVG and PNG output.

Follows ISO/IEC 18004. Versions 1 to 20 cover links up to 666 bytes, far more than share links need.
"""
import struct
import zlib

# (total codewords, ec codewords per block, group 1 blocks, group 1 data codewords, group 2 blocks, group 2 data codewords)
# for error correction level M, versions 1 to 20.
BLOCKS_M = {
    1: (10, 1, 16, 0, 0), 2: (16, 1, 28, 0, 0), 3: (26, 1, 44, 0, 0), 4: (18, 2, 32, 0, 0), 5: (24, 2, 43, 0, 0),
    6: (16, 4, 27, 0, 0), 7: (18, 4, 31, 0, 0), 8: (22, 2, 38, 2, 39), 9: (22, 3, 36, 2, 37), 10: (26, 4, 43, 1, 44),
    11: (30, 1, 50, 4, 51), 12: (22, 6, 36, 2, 37), 13: (22, 8, 37, 1, 38), 14: (24, 4, 40, 5, 41), 15: (24, 5, 41, 5, 42),
    16: (28, 7, 45, 3, 46), 17: (28, 10, 46, 1, 47), 18: (26, 9, 43, 4, 44), 19: (26, 3, 44, 11, 45), 20: (26, 3, 41, 13, 42),
}
ALIGNMENT = {
    1: (), 2: (6, 18), 3: (6, 22), 4: (6, 26), 5: (6, 30), 6: (6, 34), 7: (6, 22, 38), 8: (6, 24, 42), 9: (6, 26, 46),
    10: (6, 28, 50), 11: (6, 30, 54), 12: (6, 32, 58), 13: (6, 34, 62), 14: (6, 26, 46, 66), 15: (6, 26, 48, 70),
    16: (6, 26, 50, 74), 17: (6, 30, 54, 78), 18: (6, 30, 56, 82), 19: (6, 30, 58, 86), 20: (6, 34, 62, 90),
}
LEVEL_M = 0  # format bits for level M are 00

# Galois field GF(256) with the QR polynomial 0x11d.
EXP = [0] * 512
LOG = [0] * 256
_value = 1
for _i in range(255):
    EXP[_i] = _value
    LOG[_value] = _i
    _value <<= 1
    if _value & 0x100:
        _value ^= 0x11d
for _i in range(255, 512):
    EXP[_i] = EXP[_i - 255]


def multiply(a, b):
    return 0 if a == 0 or b == 0 else EXP[LOG[a] + LOG[b]]


def generator(degree):
    poly = [1]
    for i in range(degree):
        poly = [a ^ multiply(b, EXP[i]) for a, b in zip(poly + [0], [0] + poly)]
    return poly


def remainder(data, degree):
    gen = generator(degree)
    result = list(data) + [0] * degree
    for i in range(len(data)):
        factor = result[i]
        if factor:
            for j, coefficient in enumerate(gen):
                result[i + j] ^= multiply(coefficient, factor)
    return result[len(data):]


def capacity(version):
    ec, blocks1, data1, blocks2, data2 = BLOCKS_M[version]
    return blocks1 * data1 + blocks2 * data2


def codewords(data):
    for version in BLOCKS_M:
        count_bits = 8 if version < 10 else 16
        if 4 + count_bits + 8 * len(data) <= capacity(version) * 8:
            break
    else:
        raise ValueError('The link is too long for a QR code.')
    bits = [0, 1, 0, 0]
    bits += [(len(data) >> i) & 1 for i in range(count_bits - 1, -1, -1)]
    for byte in data:
        bits += [(byte >> i) & 1 for i in range(7, -1, -1)]
    total = capacity(version) * 8
    bits += [0] * min(4, total - len(bits))
    bits += [0] * (-len(bits) % 8)
    payload = [int(''.join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = (0xEC, 0x11)
    while len(payload) < capacity(version):
        payload.append(pad[(len(payload) - len(bits) // 8) % 2])
    ec, blocks1, data1, blocks2, data2 = BLOCKS_M[version]
    blocks, start = [], 0
    for size in [data1] * blocks1 + [data2] * blocks2:
        blocks.append(payload[start:start + size])
        start += size
    corrections = [remainder(block, ec) for block in blocks]
    result = []
    for i in range(max(len(block) for block in blocks)):
        result += [block[i] for block in blocks if i < len(block)]
    for i in range(ec):
        result += [correction[i] for correction in corrections]
    return version, result


def bch(value, poly, bits):
    shifted = value << (bits - 1)
    degree = poly.bit_length()
    while shifted.bit_length() >= degree:
        shifted ^= poly << (shifted.bit_length() - degree)
    return (value << (bits - 1)) | shifted


MASKS = (
    lambda r, c: (r + c) % 2 == 0, lambda r, c: r % 2 == 0, lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0, lambda r, c: (r // 2 + c // 3) % 2 == 0, lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
    lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0, lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0,
)


def base(version):
    size = 17 + 4 * version
    grid = [[None] * size for _ in range(size)]

    def finder(row, col):
        for r in range(-1, 8):
            for c in range(-1, 8):
                y, x = row + r, col + c
                if 0 <= y < size and 0 <= x < size:
                    grid[y][x] = (0 <= r <= 6 and c in (0, 6)) or (0 <= c <= 6 and r in (0, 6)) or (2 <= r <= 4 and 2 <= c <= 4)
    finder(0, 0)
    finder(0, size - 7)
    finder(size - 7, 0)
    for i in range(8, size - 8):
        grid[6][i] = grid[i][6] = i % 2 == 0
    positions = ALIGNMENT[version]
    last = len(positions) - 1
    for i, row in enumerate(positions):
        for j, col in enumerate(positions):
            if (i, j) in ((0, 0), (0, last), (last, 0)):
                continue
            for r in range(-2, 3):
                for c in range(-2, 3):
                    grid[row + r][col + c] = max(abs(r), abs(c)) != 1
    grid[size - 8][8] = True  # dark module
    # Reserve format and version areas.
    for i in range(9):
        for y, x in ((8, i), (i, 8)):
            if grid[y][x] is None:
                grid[y][x] = False
    for i in range(8):
        for y, x in ((8, size - 1 - i), (size - 1 - i, 8)):
            if grid[y][x] is None:
                grid[y][x] = False
    if version >= 7:
        for i in range(6):
            for j in range(3):
                grid[i][size - 11 + j] = grid[size - 11 + j][i] = False
    return grid


def place(version, data):
    grid = base(version)
    reserved = [[cell is not None for cell in row] for row in grid]
    size = len(grid)
    bits = [(byte >> i) & 1 for byte in data for i in range(7, -1, -1)]
    index = 0
    col = size - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for row in rows:
            for x in (col, col - 1):
                if not reserved[row][x]:
                    grid[row][x] = bool(bits[index]) if index < len(bits) else False
                    index += 1
        upward = not upward
        col -= 2
    return grid, reserved


def finish(version, grid, reserved, mask):
    size = len(grid)
    result = [row[:] for row in grid]
    for r in range(size):
        for c in range(size):
            if not reserved[r][c] and MASKS[mask](r, c):
                result[r][c] = not result[r][c]
    format_bits = bch((LEVEL_M << 3) | mask, 0b10100110111, 11) ^ 0b101010000010010
    bit = lambda i: bool((format_bits >> i) & 1)
    for i in range(6):
        result[i][8] = bit(i)
    result[7][8] = bit(6)
    result[8][8] = bit(7)
    result[8][7] = bit(8)
    for i in range(9, 15):
        result[8][14 - i] = bit(i)
    for i in range(8):
        result[8][size - 1 - i] = bit(i)
    for i in range(8, 15):
        result[size - 15 + i][8] = bit(i)
    result[size - 8][8] = True
    if version >= 7:
        version_bits = bch(version, 0b1111100100101, 13)
        for i in range(18):
            bit = bool((version_bits >> i) & 1)
            result[i // 3][size - 11 + i % 3] = bit
            result[size - 11 + i % 3][i // 3] = bit
    return result


def penalty(grid):
    size = len(grid)
    score = 0
    for lines in (grid, [list(column) for column in zip(*grid)]):
        for line in lines:
            run, previous = 0, None
            for cell in line:
                if cell == previous:
                    run += 1
                else:
                    if run >= 5:
                        score += run - 2
                    run, previous = 1, cell
            if run >= 5:
                score += run - 2
            text = ''.join('1' if cell else '0' for cell in line)
            for pattern in ('10111010000', '00001011101'):
                start = text.find(pattern)
                while start != -1:
                    score += 40
                    start = text.find(pattern, start + 1)
    for r in range(size - 1):
        for c in range(size - 1):
            if grid[r][c] == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3
    dark = sum(cell for row in grid for cell in row)
    score += abs(dark * 20 - size * size * 10) // (size * size) * 10
    return score


def matrix(text):
    """Return the module grid (list of rows of booleans) for text."""
    version, data = codewords(text.encode('utf-8'))
    grid, reserved = place(version, data)
    candidates = [finish(version, grid, reserved, mask) for mask in range(8)]
    return min(candidates, key=penalty)


def svg(text, *, scale=8, border=4):
    grid = matrix(text)
    size = len(grid) + 2 * border
    parts = []
    for r, row in enumerate(grid):
        for c, cell in enumerate(row):
            if cell:
                parts.append(f'M{c + border},{r + border}h1v1h-1z')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size * scale}" '
            f'height="{size * scale}" shape-rendering="crispEdges"><rect width="100%" height="100%" fill="#fff"/>'
            f'<path fill="#000" d="{"".join(parts)}"/></svg>')


def png(text, *, scale=10, border=4):
    grid = matrix(text)
    size = (len(grid) + 2 * border) * scale
    rows = []
    for y in range(size):
        r = y // scale - border
        line = bytearray([0])
        for x in range(size):
            c = x // scale - border
            dark = 0 <= r < len(grid) and 0 <= c < len(grid) and grid[r][c]
            line.append(0 if dark else 255)
        rows.append(bytes(line))

    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body) & 0xffffffff)
    header = struct.pack('>IIBBBBB', size, size, 8, 0, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) + chunk(b'IDAT', zlib.compress(b''.join(rows), 9))
            + chunk(b'IEND', b''))
