"""Write packaging/melody.ico (16-256 px, PNG-compressed entries) from gui.icons.app_icon()."""
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PySide6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from gui.icons import app_icon  # noqa: E402

SIZES = (16, 24, 32, 48, 64, 128, 256)


def main() -> None:
    QApplication(sys.argv)
    icon = app_icon()
    images = []
    for s in SIZES:
        buf = QByteArray()
        dev = QBuffer(buf)
        dev.open(QIODevice.WriteOnly)
        icon.pixmap(s, s).toImage().save(dev, "PNG")
        images.append((s, bytes(buf)))
    out = os.path.join(os.path.dirname(__file__), "..", "packaging", "melody.ico")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for s, data in images:
        entries += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    with open(out, "wb") as fh:
        fh.write(header + entries + blobs)
    print("wrote", os.path.abspath(out))


if __name__ == "__main__":
    main()
