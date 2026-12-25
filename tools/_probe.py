import base64, os, sys
sys.path.insert(0, ".")
from PySide6.QtCore import QBuffer, QByteArray, Qt
from PySide6.QtGui import QColor, QFont, QFontInfo, QFontMetricsF, QImage, QPainter, QRawFont, QGuiApplication
app = QGuiApplication([])
from ui import theme, hud
plat = app.platformName()
print("PLATFORM", plat, theme.load_fonts())
T = "áãçéíõúÁÇ0123456789+-%.,∞…–×·’ABab"
img = QImage(900, 420, QImage.Format.Format_RGB32); img.fill(QColor("#101214"))
p = QPainter(img); p.setPen(QColor("white")); y = 34
def probe(label, f):
    global y
    m = QFontMetricsF(f); r = QRawFont.fromFont(f)
    print(plat, label, "| info", QFontInfo(f).family(), "| raw", r.familyName(), r.isValid(), "| miss", ascii("".join(c for c in T if not m.inFont(c))),
          "| rawmiss", ascii("".join(c for c in T if not r.supportsCharacter(c))), "| idx", list(r.glyphIndexesForString("aá9∞")), "| adv", [round(m.horizontalAdvance(c),1) for c in "aá9∞"])
    p.setFont(f); p.drawText(8, y, label[:14] + " Missão ação 1234 +171.2% ∞ … – × · ’ gjpq"); y += 34
for fam in (theme.THIN, theme.BODY, theme.STRONG):
    probe(fam, theme.font(fam, 20))
for name, make in {"so-familia": lambda: QFont(theme.BODY), "hint-default": lambda: QFont([theme.BODY, "Segoe UI"]), "nohint-1fam": lambda: QFont(theme.BODY), "Segoe UI": lambda: QFont("Segoe UI"), "Arial": lambda: QFont("Arial")}.items():
    f = make(); f.setPixelSize(20)
    if name == "nohint-1fam": f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    probe(name, f)
for path in sorted(theme.FONT_DIR.glob("*.ttf")):
    r = QRawFont(str(path), 20)
    print(plat, "FILE", path.name, r.isValid(), ascii("".join(c for c in T if not r.supportsCharacter(c))), list(r.glyphIndexesForString("aá9∞")))
p.end()
ba = QByteArray(); b = QBuffer(ba); b.open(QBuffer.OpenModeFlag.WriteOnly); img.convertToFormat(QImage.Format.Format_Grayscale8).save(b, "PNG")
s = base64.b64encode(bytes(ba)).decode()
for i in range(0, len(s), 3000): print("PNG", plat, s[i:i+3000])
