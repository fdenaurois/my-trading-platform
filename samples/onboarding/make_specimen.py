"""Draws the sample identity document used in the onboarding scenario (a marked specimen, not a replica of any real passport).
    python3 samples/onboarding/make_specimen.py"""
import os
from PIL import Image, ImageDraw, ImageFont

F = '/usr/share/fonts/truetype/dejavu/'
def font(name, size):
    try:
        return ImageFont.truetype(F + name, size)
    except OSError:
        return ImageFont.load_default()

W, H = 1400, 900
img = Image.new('RGB', (W, H), '#EEF1F4')
d = ImageDraw.Draw(img)
d.rectangle([0, 0, W, 110], fill='#2B3A4A')
d.text((50, 22), 'PASSPORT DATA PAGE', font=font('DejaVuSans-Bold.ttf', 40), fill='#FFFFFF')
d.text((50, 72), 'SPECIMEN FOR SOFTWARE DEMONSTRATION', font=font('DejaVuSans.ttf', 22), fill='#C9D3DD')
d.text((W - 430, 40), 'Copy received from the client', font=font('DejaVuSans-Oblique.ttf', 24), fill='#C9D3DD')

# photo placeholder: a drawn silhouette, no photograph
px, py, pw, ph = 60, 170, 360, 460
d.rectangle([px, py, px + pw, py + ph], fill='#D5DBE1', outline='#8794A1', width=3)
d.ellipse([px + 105, py + 70, px + 255, py + 230], fill='#9AA6B2')
d.pieslice([px + 30, py + 250, px + 330, py + 640], 180, 360, fill='#9AA6B2')
d.rectangle([px, py + ph - 50, px + pw, py + ph], fill='#8794A1')
d.text((px + 52, py + ph - 42), 'PHOTO PLACEHOLDER', font=font('DejaVuSans-Bold.ttf', 24), fill='#FFFFFF')

lab, val = font('DejaVuSans.ttf', 21), font('DejaVuSans-Bold.ttf', 34)
rows = [('Surname', 'VARGA'), ('Given names', 'TOMAS'), ('Nationality', 'UNITED STATES OF AMERICA'),
        ('Date of birth', '14 MAR 1971'), ('Place of birth', 'YAKIMA, WASHINGTON, U.S.A.')]
y = 165
for l, v in rows:
    d.text((480, y), l, font=lab, fill='#5B6875'); d.text((480, y + 26), v, font=val, fill='#15202B'); y += 86
half = [('Sex', 'M', 480), ('Date of issue', '18 JUN 2019', 660), ('Date of expiration', '17 JUN 2029', 990)]
for l, v, x in half:
    d.text((x, y), l, font=lab, fill='#5B6875'); d.text((x, y + 26), v, font=val, fill='#15202B')
d.text((480, y + 92), 'Document number', font=lab, fill='#5B6875')
d.text((480, y + 118), 'SPECIMEN-0002', font=val, fill='#15202B')

d.rectangle([0, H - 150, W, H - 70], fill='#FFFFFF')
d.text((50, H - 132), 'SPECIMEN<<VARGA<<TOMAS<<<<<<<<<<<<<<<<<<<<<<<<<<<<', font=font('DejaVuSansMono.ttf', 30), fill='#15202B')
d.rectangle([0, H - 70, W, H], fill='#8B1A14')
d.text((50, H - 52), 'NOT A REAL DOCUMENT: fictional person and identifiers, sample for a software demonstration',
       font=font('DejaVuSans-Bold.ttf', 24), fill='#FFFFFF')

# diagonal watermark
wm = Image.new('RGBA', (W, H), (0, 0, 0, 0))
t = Image.new('RGBA', (1300, 240), (0, 0, 0, 0))
ImageDraw.Draw(t).text((0, 0), 'SPECIMEN', font=font('DejaVuSans-Bold.ttf', 210), fill=(139, 26, 20, 46))
t = t.rotate(24, expand=True)
wm.alpha_composite(t, (150, 60))
img = Image.alpha_composite(img.convert('RGBA'), wm).convert('RGB')
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'OB-P002', '2_passport_tomas_varga_specimen.png')
img.save(out)
print(out, os.path.getsize(out))
