"""Copy the original HeyMelody vector icons from a decoded (JADX/apktool) APK into assets/.

Usage: .venv\\Scripts\\python tools\\extract_assets.py [path\\to\\decoded\\res]
Default res path: ..\\decompile\\app\\src\\main\\res
Only VectorDrawable XML files whose names start with melody_/heymelody_/coui_ are copied.
"""
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
PREFIXES = ("melody_", "heymelody_", "coui_")


def main() -> None:
    res = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "..", "decompile", "app", "src", "main", "res")
    total = 0
    for src_dir, dst_dir in (("drawable", "drawable"), ("drawable-night", "drawable-night"),
                             ("drawable-anydpi", "drawable")):
        src = os.path.join(res, src_dir)
        if not os.path.isdir(src):
            continue
        dst = os.path.join(ROOT, "assets", dst_dir)
        os.makedirs(dst, exist_ok=True)
        for name in os.listdir(src):
            if not (name.endswith(".xml") and name.startswith(PREFIXES)):
                continue
            path = os.path.join(src, name)
            with open(path, encoding="utf-8", errors="ignore") as fh:
                head = fh.read(400)
            if "<vector" not in head:
                continue
            target = os.path.join(dst, name)
            if src_dir == "drawable-anydpi" and os.path.exists(target):
                continue
            shutil.copyfile(path, target)
            total += 1
    print(f"copied {total} vector drawables into {os.path.abspath(os.path.join(ROOT, 'assets'))}")

    # Bitmap placeholders (earbud product images used before the cloud image loads)
    images = 0
    for d in ("drawable-nodpi", "drawable-xxhdpi", "drawable-night-xxhdpi"):
        src = os.path.join(res, d)
        if not os.path.isdir(src):
            continue
        dst = os.path.join(ROOT, "assets", "images-night" if "night" in d else "images")
        os.makedirs(dst, exist_ok=True)
        for name in os.listdir(src):
            if name.startswith(("melody_ui_detail_default", "melody_ui_fit_detection", "heymelody_app_icon_tab_control",
                                "melody_ui_find_device")) and name.endswith((".png", ".webp")):
                shutil.copyfile(os.path.join(src, name), os.path.join(dst, name))
                images += 1
    print(f"copied {images} images")

    # English UI strings (exact original wording)
    import json
    import xml.etree.ElementTree as ET
    root = ET.parse(os.path.join(res, "values", "strings.xml")).getroot()
    strings = {}
    for e in root.findall("string"):
        name = e.get("name", "")
        if name.startswith(PREFIXES):
            text = "".join(e.itertext()).replace("\\'", "'").replace('\\"', '"').replace("\\n", "\n")
            strings[name] = text
    with open(os.path.join(ROOT, "assets", "strings.json"), "w", encoding="utf-8") as fh:
        json.dump(strings, fh, ensure_ascii=False, indent=0)
    print(f"exported {len(strings)} strings")


if __name__ == "__main__":
    main()
