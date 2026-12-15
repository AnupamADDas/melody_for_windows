"""Render a contact sheet of the extracted vector icons (filter by substring)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from gui.vector import DRAWABLE_DIRS, drawable_pixmap  # noqa: E402

app = QApplication(sys.argv)
out = sys.argv[1]
filt = sys.argv[2:] or [""]
names = sorted({f[:-4] for f in os.listdir(DRAWABLE_DIRS[1]) if f.endswith(".xml") and any(s in f for s in filt)})
cols, cell = 6, 150
rows = (len(names) + cols - 1) // cols
img = QImage(cols * cell, rows * cell, QImage.Format_ARGB32)
img.fill(QColor("#f0f1f2"))
p = QPainter(img)
p.setFont(QFont("Segoe UI", 7))
for i, n in enumerate(names):
    x, y = (i % cols) * cell, (i // cols) * cell
    p.drawPixmap(x + 45, y + 10, drawable_pixmap(n, 60, "#0b8457", dpr=1.0))
    p.setPen(QColor("#333"))
    p.drawText(QRect(x + 2, y + 80, cell - 4, 66), Qt.AlignHCenter | Qt.TextWordWrap, n)
p.end()
img.save(out)
print(len(names), "icons ->", out)
