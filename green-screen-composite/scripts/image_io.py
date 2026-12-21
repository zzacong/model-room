"""Minimal dependency-free PNG reader (8-bit grey / grey+alpha / RGB / RGBA, non-interlaced).

Used by the audit so every number is computed from the saved PNG bytes with an explicit
decoder instead of a viewer, colour-management pipeline or image library.
"""
import struct
import zlib

import numpy as np

SIGNATURE = b"\x89PNG\r\n\x1a\n"
_CHANNELS = {0: 1, 2: 3, 4: 2, 6: 4}


def png_info(path):
    """Return (width, height, bit_depth, colour_type, channels) from IHDR without decoding pixels."""
    with open(path, "rb") as fh:
        head = fh.read(33)
    if head[:8] != SIGNATURE or head[12:16] != b"IHDR":
        raise ValueError(f"{path}: not a PNG")
    w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", head[16:29])
    return {"width": w, "height": h, "bit_depth": depth, "colour_type": ctype,
            "channels": _CHANNELS.get(ctype, 0), "interlace": interlace}


def _paeth(a, b, c):
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def read_png(path):
    """Decode an 8-bit non-interlaced PNG to a uint8 array shaped (H, W, C)."""
    with open(path, "rb") as fh:
        data = fh.read()
    if data[:8] != SIGNATURE:
        raise ValueError(f"{path}: not a PNG")
    pos = 8
    idat = []
    w = h = depth = ctype = interlace = None
    while pos + 8 <= len(data):
        length, tag = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if tag == b"IHDR":
            w, h, depth, ctype, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
        elif tag == b"IDAT":
            idat.append(chunk)
        elif tag == b"IEND":
            break
    if depth != 8 or interlace != 0 or ctype not in _CHANNELS:
        raise ValueError(f"{path}: unsupported PNG (depth={depth}, colour_type={ctype}, interlace={interlace})")
    if ctype == 3:
        raise ValueError(f"{path}: indexed PNG is not supported")
    ch = _CHANNELS[ctype]
    raw = np.frombuffer(zlib.decompress(b"".join(idat)), dtype=np.uint8)
    stride = w * ch
    rows = raw.reshape(h, stride + 1)
    filters = rows[:, 0]
    body = rows[:, 1:]
    out = np.zeros((h, stride), dtype=np.uint8)
    prev = np.zeros(stride, dtype=np.int32)
    for y in range(h):
        ft = int(filters[y])
        row = body[y].astype(np.int32)
        if ft == 0:
            cur = row
        elif ft == 1:
            px = row.reshape(w, ch)
            cur = (np.cumsum(px, axis=0) & 0xFF).reshape(stride)
        elif ft == 2:
            cur = (row + prev) & 0xFF
        elif ft == 3:
            cur = row.copy()
            for i in range(ch):
                cur[i] = (cur[i] + (prev[i] >> 1)) & 0xFF
            for i in range(ch, stride):
                cur[i] = (cur[i] + ((cur[i - ch] + prev[i]) >> 1)) & 0xFF
        elif ft == 4:
            cur = row.copy()
            for i in range(stride):
                a = cur[i - ch] if i >= ch else 0
                b = prev[i]
                c = prev[i - ch] if i >= ch else 0
                cur[i] = (cur[i] + _paeth(a, b, c)) & 0xFF
        else:
            raise ValueError(f"{path}: bad filter {ft} on row {y}")
        out[y] = cur
        prev = cur
    return out.reshape(h, w, ch)


def write_png_gray(path, arr):
    """Write an 8-bit greyscale PNG (used only for tiny audit fixtures, not for render outputs)."""
    arr = np.ascontiguousarray(arr, dtype=np.uint8)
    h, w = arr.shape
    raw = np.empty((h, w + 1), dtype=np.uint8)
    raw[:, 0] = 0
    raw[:, 1:] = arr

    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    with open(path, "wb") as fh:
        fh.write(SIGNATURE)
        fh.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)))
        fh.write(chunk(b"IDAT", zlib.compress(raw.tobytes(), 6)))
        fh.write(chunk(b"IEND", b""))
