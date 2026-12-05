"""Original geometric fixtures; no external or clinical images."""
from PIL import Image, ImageDraw


def fixtures(directory):
    directory.mkdir(parents=True, exist_ok=True)
    size = (288, 192)
    im = Image.new("RGB", size, "#fafafa")
    d = ImageDraw.Draw(im)
    for x, fill in [(16, "#cde8fd"), (108, "#d4eec8"), (200, "#ffdfa2")]:
        d.rounded_rectangle((x, 55, x + 72, 128), radius=10, outline="#19364b", width=3, fill=fill)
        d.line((x + 14, 80, x + 57, 80), fill="#19364b", width=2)
        d.line((x + 14, 96, x + 45, 96), fill="#19364b", width=2)
    for x in (88, 180):
        d.line((x, 110, x + 20, 110), fill="#19364b", width=2)
        d.polygon([(x + 18, 106), (x + 20, 110), (x + 18, 114)], fill="#19364b")
    im.save(directory / "flowchart.png")
    im.save(directory / "flowchart_jpeg.jpg", quality=88)
    im = Image.new("RGBA", size)
    d = ImageDraw.Draw(im)
    d.ellipse((23, 26, 135, 139), fill="#1666aa")
    d.ellipse((49, 51, 109, 113), fill=(0, 0, 0, 0))
    d.rectangle((165, 24, 239, 114), fill="#e0972a")
    d.line((143, 156, 267, 156), fill="#713686", width=2)
    im.save(directory / "holes_and_strokes.png")
    return sorted(directory.glob("*.png")) + sorted(directory.glob("*.jpg"))
