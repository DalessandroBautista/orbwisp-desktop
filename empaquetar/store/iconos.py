"""Los íconos que pide Microsoft Store, a partir del logo de la app."""
import os
import sys

from PIL import Image

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
logo = Image.open(os.path.join(os.path.dirname(__file__), "..", "..", "claude_live", "logos", "app.png")).convert("RGBA")


def save(name, size):
    logo.resize((size, size), Image.Resampling.LANCZOS).save(os.path.join(out, name + ".png"))


save("StoreLogo", 50)
save("Square44x44Logo", 44)
save("Square150x150Logo", 150)
save("Square150x150Logo.scale-200", 300)
for size in (16, 24, 32, 48, 256):  # barra de tareas, sin recuadro de color detrás
    save(f"Square44x44Logo.targetsize-{size}", size)
    save(f"Square44x44Logo.targetsize-{size}_altform-unplated", size)
