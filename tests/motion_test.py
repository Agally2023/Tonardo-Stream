import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image, ImageDraw  # noqa: E402
from overlay import as_link, find_motion  # noqa: E402

still = Image.new("RGB", (1600, 900), "white")
moved = still.copy()
ImageDraw.Draw(moved).rectangle([200, 100, 839, 459], fill="navy")   # a 640 x 360 video
ImageDraw.Draw(moved).rectangle([1400, 800, 1430, 830], fill="red")  # a small spinner
box = find_motion(still, moved)
assert box and all(abs(a - b) <= 16 for a, b in zip(box, (200, 100, 840, 460))), box
assert find_motion(still, still) is None
assert as_link("youtube.com/watch?v=abc") == "https://youtube.com/watch?v=abc"
assert as_link("127.0.0.1:8000/a.html") == "http://127.0.0.1:8000/a.html"
assert as_link("Search the web") is None and as_link("") is None
print("Motion test passed", box)
