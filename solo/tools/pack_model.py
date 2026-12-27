"""Rewrite the model file as one flat block the Rust port reads without a zip library.

Layout: `M16N`, tensor count, then for each tensor its name length, name, byte kind (0 = f32,
1 = u8), byte length and data. Numbers are little-endian u32. Weights are stored unchanged.

Run: python solo/tools/pack_model.py OUT.bin
"""
from pathlib import Path
import struct
import sys

import numpy as np

out = bytearray(b'M16N')
model = Path(__file__).resolve().parents[2] / 'bots/models/neural-v1.npz'
with np.load(model, allow_pickle=False) as data:
    out += struct.pack('<I', len(data.files))
    for name in data.files:
        value = data[name]
        assert value.dtype in (np.float32, np.uint8)
        raw = np.ascontiguousarray(value).tobytes()
        out += struct.pack('<I', len(name)) + name.encode()
        out += struct.pack('<II', int(value.dtype == np.uint8), len(raw)) + raw
target = Path(sys.argv[1])
part = target.with_suffix('.part')
part.write_bytes(out)
part.replace(target)
