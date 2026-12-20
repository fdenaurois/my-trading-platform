"""Draws the sample letters and signature pages of the onboarding scenario as images and scanned PDFs (no text layer),
and writes the sample emails. Every document is fictional and carries a sample marking.
    python3 samples/onboarding/make_samples.py"""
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


# ---------------------------------------------------------------- OB-P001 Halden Ridge: GMRA signed by an authorized signatory
text('OB-P001', '1_email_gmra_resigned.eml', '''
From: Renee Castellan <renee.castellan@haldenridge.example>
To: Dana Whitfield, Client Onboarding, Hargrove Bank
Date: December 15, 2026
Subject: Halden Ridge: GMRA signature page signed by me

Dana,

Apologies for the confusion this morning. Owen sent the page while Gideon and I were travelling; he is not
authorized to sign agreements. Please disregard his page. I have signed the GMRA signature page myself and
attach the scan. The original follows by courier.

We still plan the first repo for December 17.

Renee Castellan
Chief Operating Officer, Halden Ridge Capital LP
''')
save(page('HALDEN RIDGE CAPITAL LP', '410 Larch Street, Greenwich, CT 06830', [
    '# GLOBAL MASTER REPURCHASE AGREEMENT (2011 VERSION)', 'dated as of December 15, 2026',
    'between HARGROVE BANK, N.A. and HALDEN RIDGE CAPITAL LP', '', '# SIGNATURE PAGE', '',
    'HALDEN RIDGE CAPITAL LP', '', 'By:      Renee Castellan', 'Title:   Chief Operating Officer', 'Date:    December 15, 2026', '',
    'This page replaces the signature page sent on December 15, 2026 by Owen Pryce.'], signature='Renee Castellan'),
    'OB-P001', '2_gmra_signature_page_signed.png')

# ---------------------------------------------------------------- OB-P002 Brightwater: the genuine settlement instructions
save(page('BRIGHTWATER ORCHARDS INC', '2280 Canal Road, Yakima, WA 98901', [
    'December 15, 2026', '', 'Hargrove Bank, N.A., Client Onboarding', '',
    '# STANDING SETTLEMENT INSTRUCTIONS', '',
    'Further to your call to our Treasurer on +1 509 555 0142 today, we confirm',
    'that Brightwater Orchards Inc has not asked for any change of bank details.',
    'The email you received today from the address',
    '"accounts@brightwater-orchards-payments.example" was not sent by our company.', '',
    'Our instructions for USD payments are:', '',
    '   Currency     USD', '   Bank         Cascade Valley Bank, Yakima', '   BIC          CSVBUS66',
    '   Account      Brightwater Orchards Inc, 000-552-8841', '   Rail         Fedwire Funds', '',
    'Please call the Treasurer on the number above before acting on any later',
    'change.', '',
    'Elaine Voss', 'Treasurer'], signature='Elaine Voss', color='#3F5B2E'),
    'OB-P002', '3_settlement_instructions_letter.pdf')

# ---------------------------------------------------------------- OB-P003 Kestrel Valley: LEI renewed
text('OB-P003', '1_email_lei_renewed.eml', '''
From: Jonas Hale <jonas.hale@fenwickam.example>
To: Dana Whitfield, Client Onboarding, Hargrove Bank
Date: December 15, 2026
Subject: Kestrel Valley Pension Trust: LEI renewed today

Dana,

The renewal of the LEI of the trust was missed at the end of September when the scheme changed administrator.
We paid the renewal this morning and the issuer has confirmed it. Their confirmation is being sent to you
separately. The registry should show the LEI as issued this afternoon.

The cross-currency swap of EUR 50,000,000 against USD remains planned for December 21. Please make sure the
trust is set up for cross-currency swaps as well as the cleared swaps and the repo.

Jonas Hale
Partner, Fenwick Asset Management LLP, investment manager of the Kestrel Valley Pension Trust
''')

# ---------------------------------------------------------------- OB-P004 Pellham Maritime: statement of the client
text('OB-P004', '1_email_statement_on_incident.eml', '''
From: Nikos Varelas <n.varelas@pellhammaritime.example>
To: Marcus Ilori, Client Onboarding, Hargrove Bank
Date: December 15, 2026
Subject: Pellham Maritime Tankers: statement on the MT Pellham Dawn

Dear Mr. Ilori,

You will have seen the reports on the loss of the MT Pellham Dawn on December 14. All 21 crew are safe.

  Vessel            MT Pellham Dawn, one of our nine tankers, about one fifth of the fleet capacity
  Hull cover        Insured value USD 38,000,000, led by Northvale Insurance SE; the claim was notified on December 14
  Liability cover   Protection and indemnity cover for pollution up to USD 1,000,000,000 with our P&I club
  Investigation     We are cooperating with the port authority; the maintenance records have been handed over
  Lenders           The lenders of the USD 120,000,000 term loan were informed on December 14; we have asked for a
                    waiver of the fleet value covenant until the insurance proceeds are received

We would like to continue the account opening. The interest rate swaps on the term loan remain our priority.
Our insurer is sending you a confirmation of cover.

Nikos Varelas
Chief Financial Officer, Pellham Maritime Tankers SA
+30 21 5550 0138
''')

# ---------------------------------------------------------------- incoming: documents that arrive without a case
save(page('MERIDIAN LEI SERVICES', 'LEI issuer (fictional)', [
    'December 15, 2026', '', '# CONFIRMATION OF LEI RENEWAL', '',
    'We confirm the renewal of the following Legal Entity Identifier.', '',
    '   LEI                    ZZKESTRELVGBPF000017', '   Registration status    ISSUED',
    '   Renewal processed      December 15, 2026', '   Next renewal date      December 15, 2027', '',
    'The reference data of the entity were validated against the records of the',
    'pensions regulator.',
    'The public registry is updated within a few hours of this confirmation.', '',
    'Meridian LEI Services, Renewals Desk'], color='#274B6D'),
    'incoming', 'scan_20261215_0931.pdf')
save(page('NORTHVALE INSURANCE SE', 'Marine Underwriting, Hamburg', [
    'December 15, 2026', '', 'To whom it may concern', '', '# CONFIRMATION OF COVER: MT PELLHAM DAWN', '',
    'At the request of our insured we confirm the following.', '',
    '   Insured                Pellham Maritime Tankers SA, Piraeus',
    '   Vessel                 MT Pellham Dawn, crude oil tanker',
    '   Cover                  Hull and machinery', '   Insured value          USD 38,000,000',
    '   Our share              40 percent as lead insurer, USD 15,200,000', '   Policy status          In force on December 14, 2026',
    '   Claim                  Total loss notified on December 14, 2026, under review', '',
    'Liability for pollution is not covered by this policy. It is placed with the',
    'protection and indemnity club of the insured.', '',
    'This letter is a confirmation of cover and is not an admission of liability.', '',
    'Katrin Albers', 'Head of Marine Claims'], signature='K. Albers', color='#5A2A2A'),
    'incoming', 'confirmation_of_cover.pdf')
text('incoming', 'fwd_new_signatory.eml', '''
From: Paul Renner <paul.renner@kingbirdgap.example>
To: Client Services, Hargrove Bank
Date: December 15, 2026
Subject: Change of authorized signatory from January 1, 2027

Hello,

Please note that our Treasurer, Lorna Whitcombe, retires on December 31, 2026. From January 1, 2027 the
authorized signatories of Kingbird Gap Manufacturing Inc for trading agreements and confirmations are:

  Paul Renner       Chief Financial Officer
  Asha Menon        Treasurer (new)

Our LEI is ZZKETTLEBLUSX0000083. A certificate of incumbency signed by the corporate secretary follows by mail.

Paul Renner
Chief Financial Officer, Kingbird Gap Manufacturing Inc
''')
