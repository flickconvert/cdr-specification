"""Educational CDR structure inspector.

Reads the header and lists RIFF chunks or ZIP entries.
It does not convert or render anything.
Usage: python inspect_cdr.py sample-v12.cdr
"""
import struct
import sys
import zipfile


def inspect(path):
    data = open(path, "rb").read()
    if data[:2] == b"PK":
        z = zipfile.ZipFile(path)
        print("ZIP container")
        print("mimetype:", z.read("mimetype").decode())
        for name in z.namelist():
            print(" ", name)
    elif data[:4] == b"RIFF":
        print("RIFF container, form type:", data[8:12])
        off = 12
        while off + 8 <= len(data):
            cid = data[off:off + 4]
            size = struct.unpack("<I", data[off + 4:off + 8])[0]
            label = cid.decode("latin1")
            if cid == b"LIST":
                label += "/" + data[off + 8:off + 12].decode("latin1")
            print(f"  chunk {label!r} at {off}, {size} bytes")
            off += 8 + size + (size & 1)
    elif data[:2] == b"WL":
        print("WL container (versions 0-2 era)")
    else:
        print("Unknown signature:", data[:8])


if __name__ == "__main__":
    inspect(sys.argv[1])
