"""Draws the signed confirmations of the confirmation matching scenario as scanned PDFs (no text layer).
Every document is fictional and carries a sample marking.
    python3 samples/confirmations/make_samples.py"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
F = '/usr/share/fonts/truetype/dejavu/'


def font(name, size):
    try:
        return ImageFont.truetype(F + name, size)
    except OSError:
        return ImageFont.load_default()


def page(letterhead, sub, lines, signature=None, color='#2B3A4A'):
    """An A4 page at 150 dpi: letterhead band, text lines, optional handwritten-style signature, sample footer."""
    W, H = 1240, 1754
    img = Image.new('RGB', (W, H), '#FBFAF6')
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 150], fill=color)
    d.text((80, 36), letterhead, font=font('DejaVuSerif-Bold.ttf', 40), fill='#FFFFFF')
    d.text((80, 96), sub, font=font('DejaVuSans.ttf', 22), fill='#D5DCE3')
    y = 230
    body, bold = font('DejaVuSerif.ttf', 26), font('DejaVuSerif-Bold.ttf', 28)
    for ln in lines:
        if ln.startswith('# '):
            d.text((80, y), ln[2:], font=bold, fill='#15202B'); y += 52
        elif ln.startswith('   '):                      # a table line: fixed-width so the columns stay aligned
            d.text((80, y), ln, font=font('DejaVuSansMono.ttf', 23), fill='#15202B'); y += 40
        else:
            d.text((80, y), ln, font=body, fill='#15202B'); y += 40
    if signature:
        d.text((80, y + 30), signature, font=font('DejaVuSerif-Italic.ttf', 54), fill='#1F3A8A')
        d.line([80, y + 104, 560, y + 104], fill='#15202B', width=2)
    wm = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    t = Image.new('RGBA', (900, 220), (0, 0, 0, 0))
    ImageDraw.Draw(t).text((0, 0), 'SAMPLE', font=font('DejaVuSans-Bold.ttf', 190), fill=(139, 26, 20, 30))
    wm.alpha_composite(t.rotate(32, expand=True), (160, 520))
    img = Image.alpha_composite(img.convert('RGBA'), wm).convert('RGB')
    d = ImageDraw.Draw(img)
    d.rectangle([0, H - 64, W, H], fill='#8B1A14')
    d.text((80, H - 48), 'NOT A REAL DOCUMENT: fictional parties, people and identifiers, sample for a software demonstration',
           font=font('DejaVuSans-Bold.ttf', 19), fill='#FFFFFF')
    return img


def save(img, folder, name):
    os.makedirs(os.path.join(HERE, folder), exist_ok=True)
    p = os.path.join(HERE, folder, name)
    img.save(p, resolution=150.0) if name.endswith('.pdf') else img.save(p)
    print(folder + '/' + name, os.path.getsize(p))


def text(folder, name, body):
    os.makedirs(os.path.join(HERE, folder), exist_ok=True)
    with open(os.path.join(HERE, folder, name), 'w') as f:
        f.write(body.lstrip('\n'))
    print(folder + '/' + name)



# ---------------------------------------------------------------- CF-5: FX swap signed by a corporate, both legs on one page
save(page('MATTOX INDUSTRIES INC.', 'Treasury, 1200 Foundry Avenue, Cleveland, OH 44114', [
    'December 15, 2026', '', 'Hargrove Bank, N.A., Confirmations', '',
    '# FX SWAP CONFIRMATION, SIGNED', '',
    'We confirm the following transaction with Hargrove Bank, N.A.', '',
    '   Your reference         FXSW2612151001',
    '   Trade date             December 15, 2026', '',
    '# Near leg', '',
    '   Value date             December 17, 2026',
    '   Mattox sells           EUR 10,000,000.00',
    '   Mattox buys            GBP 8,414,600.00',
    '   Rate                   0.84146',
    '   Pay EUR to Hargrove at HRGVDEFF',
    '   Mattox receives GBP at KMBRGB2L', '',
    '# Far leg', '',
    '   Value date             June 17, 2027',
    '   Mattox buys            EUR 10,000,000.00',
    '   Mattox sells           GBP 8,463,800.00',
    '   Rate                   0.84638',
    '   Pay GBP to Hargrove at HRGVGB2L',
    '   Mattox receives EUR at KMBRDEFF', '',
    'Helena Park', 'Treasurer'], signature='Helena Park', color='#3A3F52'),
    '.', 'mattox_fx_swap_signed.pdf')

# ---------------------------------------------------------------- CF-6: long-form swap confirmation signed with another day count
save(page('PEMBERTON FOODS INC', 'Office of the Chief Financial Officer, Kansas City, MO 64105', [
    'December 15, 2026', '', '# INTEREST RATE SWAP CONFIRMATION', '',
    'Reference IRS2612151004-LFC, between Hargrove Bank, N.A. (Party A) and',
    'Pemberton Foods Inc (Party B), under the ISDA 2002 Master Agreement.', '',
    '   Trade date             December 15, 2026',
    '   Effective date         December 17, 2026',
    '   Termination date       December 18, 2028',
    '   Notional amount        USD 190,000,000.00', '',
    '# Fixed amounts', '',
    '   Fixed rate payer       Party B',
    '   Fixed rate             4.35365 percent',
    '   Payment dates          Annually',
    '   Day count fraction     30/360', '',
    '# Floating amounts', '',
    '   Floating rate payer    Party A',
    '   Floating rate option   USD-SOFR, compounded in arrears',
    '   Payment dates          Annually',
    '   Day count fraction     Actual/360', '',
    'Accepted and agreed by Party B.', '',
    'Daniel Roark', 'Chief Financial Officer'], signature='Daniel Roark', color='#4A3B2A'),
    '.', 'pemberton_irs_signed.pdf')
