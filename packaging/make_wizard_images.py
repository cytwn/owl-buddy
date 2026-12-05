"""產生安裝精靈用的圖（和貓頭鷹程式同一套素材）：python packaging/make_wizard_images.py

  images/side_<寬>x<高>.png   歡迎頁／完成頁左側大圖：螢幕保護「月下守夜」場景裡，貓頭鷹站在樹枝上的那一段
  images/owl_<邊長>.png        其他頁右上角小圖：選單與桌面上那隻深藍貼紙貓頭鷹（透明底）
尺寸依 Inno Setup 6.7 說明的各縮放比例（100%～250%）各做一張，安裝精靈會挑最接近的，高解析螢幕也不糊。
"""
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent / "images"
SCENE = ROOT / "web" / "assets" / "screensaver" / "scene-01-moonlit.webp"
OWL = ROOT / "assets" / "owl" / "final" / "01_idle_navy.png"

# Inno Setup 6.7：WizardImageFile 的區域（寬:高＝164:314），WizardSmallImageFile 是正方形
SIDE_SIZES = [(202, 386), (269, 515), (336, 643), (403, 772), (430, 824), (498, 953), (534, 1022)]
SMALL_SIZES = [58, 77, 97, 116, 124, 143, 159]
SIDE_CENTER_X = 1068          # 場景裡貓頭鷹身體的中線（原圖 1376×768）


def side_images() -> list[str]:
    scene = Image.open(SCENE).convert("RGB")
    w, h = scene.size
    cw = round(h * 164 / 314)
    x0 = min(max(SIDE_CENTER_X - cw // 2, 0), w - cw)
    crop = scene.crop((x0, 0, x0 + cw, h))
    names = []
    for sw, sh in SIDE_SIZES:
        im = crop.resize((sw, sh), Image.LANCZOS)
        if sw > cw:                                   # 原圖不夠大時稍微銳化，抵消放大的糊
            im = im.filter(ImageFilter.UnsharpMask(radius=1.2, percent=60, threshold=2))
        name = f"side_{sw}x{sh}.png"
        im.save(OUT / name, optimize=True)
        names.append(name)
    return names


def small_images() -> list[str]:
    owl = Image.open(OWL).convert("RGBA")
    box = owl.getchannel("A").point(lambda a: 255 if a > 24 else 0).getbbox()   # 去掉外圍幾乎看不見的光暈
    owl = owl.crop(box)
    side = max(owl.size)
    sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq.paste(owl, ((side - owl.width) // 2, (side - owl.height) // 2))
    names = []
    for s in SMALL_SIZES:
        name = f"owl_{s}.png"
        sq.resize((s, s), Image.LANCZOS).save(OUT / name, optimize=True)
        names.append(name)
    return names


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    print("WizardImageFile=" + ",".join("images\\" + n for n in side_images()))
    print("WizardSmallImageFile=" + ",".join("images\\" + n for n in small_images()))
