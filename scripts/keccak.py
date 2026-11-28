"""Keccak-256, the hash function of Ethereum, in pure Python.

The standard library does not have it: hashlib.sha3_256 is the later NIST
standard, which differs by one padding byte and gives other digests.
"""

RATE = 136  # bytes absorbed per permutation for a 256-bit digest
MASK = (1 << 64) - 1

ROUND_CONSTANTS = (
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
)

# ROTATIONS[x][y] is the left rotation of lane (x, y) in the rho step.
ROTATIONS = (
    (0, 36, 3, 41, 18),
    (1, 44, 10, 45, 2),
    (62, 6, 43, 15, 61),
    (28, 55, 25, 21, 56),
    (27, 20, 39, 8, 14),
)


def _rotate_left(lane, shift):
    return ((lane << shift) | (lane >> (64 - shift))) & MASK


def _permute(a):
    """Keccak-f[1600]: 24 rounds over a 5x5 state of 64-bit lanes a[x][y]."""
    for round_constant in ROUND_CONSTANTS:
        # theta: mix every lane with the parities of two neighbour columns
        c = [a[x][0] ^ a[x][1] ^ a[x][2] ^ a[x][3] ^ a[x][4] for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rotate_left(c[(x + 1) % 5], 1) for x in range(5)]
        a = [[a[x][y] ^ d[x] for y in range(5)] for x in range(5)]
        # rho and pi: rotate every lane and move it to a new position
        b = [[0] * 5 for _ in range(5)]
        for x in range(5):
            for y in range(5):
                b[y][(2 * x + 3 * y) % 5] = _rotate_left(a[x][y], ROTATIONS[x][y])
        # chi: the only non-linear step
        a = [[b[x][y] ^ (~b[(x + 1) % 5][y] & b[(x + 2) % 5][y]) for y in range(5)] for x in range(5)]
        # iota: break the symmetry between rounds
        a[0][0] ^= round_constant
    return a


def _sponge(data, padding_byte):
    """Absorbs data in RATE-byte blocks and squeezes 32 bytes.

    padding_byte is 0x01 for Keccak and 0x06 for SHA-3; nothing else differs.
    """
    padded = bytearray(data)
    padded.append(padding_byte)
    padded.extend(bytes(-len(padded) % RATE))
    padded[-1] |= 0x80
    state = [[0] * 5 for _ in range(5)]
    for offset in range(0, len(padded), RATE):
        for i in range(RATE // 8):
            lane = int.from_bytes(padded[offset + 8 * i:offset + 8 * i + 8], "little")
            state[i % 5][i // 5] ^= lane
        state = _permute(state)
    return b"".join(state[i][0].to_bytes(8, "little") for i in range(4))


def keccak256(data):
    """Returns the 32-byte Keccak-256 digest of a bytes object."""
    return _sponge(data, 0x01)
