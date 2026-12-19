"""Reference data for Hargrove Bank. All firms and identifiers are fictional (Atlas style: LEIs start with ZZ)."""
from datetime import date
from .instruments import Bond, Future
from .calendars import add_bd, third_wednesday

HARGROVE_LEI = 'ZZHARGROVEUSBK000065'

ENTITIES = [
    dict(entity_id='HGB-NY', name='Hargrove Bank, N.A.', city='New York', lei=HARGROVE_LEI, bic='HRGVUS33', base_ccy='USD', report_regime='CFTC'),
    dict(entity_id='HGB-LDN', name='Hargrove Bank, N.A., London Branch', city='London', lei=HARGROVE_LEI, bic='HRGVGB2L', base_ccy='USD', report_regime='UK EMIR'),
    dict(entity_id='HGB-FRA', name='Hargrove Bank, N.A., Frankfurt Branch', city='Frankfurt', lei=HARGROVE_LEI, bic='HRGVDEFF', base_ccy='USD', report_regime='EMIR'),
    dict(entity_id='HGB-TOR', name='Hargrove Bank, N.A., Toronto Branch', city='Toronto', lei=HARGROVE_LEI, bic='HRGVCATT', base_ccy='USD', report_regime='CSA (Canada)'),
]

BOOKS = [
    dict(book_id='FX-SPOT-NY', desk='FX', entity_id='HGB-NY', products='FX spot', cost_center='CC1101'),
    dict(book_id='FX-FWD-NY', desk='FX', entity_id='HGB-NY', products='FX forwards', cost_center='CC1102'),
    dict(book_id='FX-SWAPS-NY', desk='FX', entity_id='HGB-NY', products='FX swaps', cost_center='CC1103'),
    dict(book_id='FX-LDN', desk='FX', entity_id='HGB-LDN', products='FX spot, forwards and swaps in GBP and EUR crosses', cost_center='CC1201'),
    dict(book_id='RATES-USD-NY', desk='Rates', entity_id='HGB-NY', products='USD swaps and SOFR futures', cost_center='CC2101'),
    dict(book_id='RATES-EUR-LDN', desk='Rates', entity_id='HGB-LDN', products='EUR swaps and Euribor futures', cost_center='CC2201'),
    dict(book_id='RATES-GBP-LDN', desk='Rates', entity_id='HGB-LDN', products='GBP swaps', cost_center='CC2202'),
    dict(book_id='RATES-CAD-TOR', desk='Rates', entity_id='HGB-TOR', products='CAD swaps', cost_center='CC2401'),
    dict(book_id='XCCY-NY', desk='Rates', entity_id='HGB-NY', products='Cross-currency swaps', cost_center='CC2102'),
    dict(book_id='GOVT-USD-NY', desk='Government Bonds', entity_id='HGB-NY', products='USD bonds and Treasury futures', cost_center='CC3101'),
    dict(book_id='GOVT-EUR-LDN', desk='Government Bonds', entity_id='HGB-LDN', products='EUR bonds and Bund futures', cost_center='CC3201'),
    dict(book_id='REPO-USD-NY', desk='Repo', entity_id='HGB-NY', products='USD repo and reverse repo', cost_center='CC4101'),
    dict(book_id='REPO-EUR-LDN', desk='Repo', entity_id='HGB-LDN', products='EUR repo and reverse repo', cost_center='CC4201'),
    dict(book_id='TSY-FUNDING', desk='Treasury', entity_id='HGB-NY', products='Funding swaps and term deposits', cost_center='CC5101'),
]

# type: dealer, asset manager, hedge fund, pension, insurer, corporate, custodian, CCP
COUNTERPARTIES = [
    dict(cpty_id='C001', name='Granberry Global Fund', type='fund', country='US', lei='ZZGRANBERRUSFD000079', bic='', csa='No', cls='No', manager='Granberry Asset Management', custodian='Bascom Bank and Trust'),
    dict(cpty_id='C002', name='Kingbird Gap Manufacturing Inc', type='corporate', country='US', lei='ZZKETTLEBLUSX0000083', bic='', csa='No', cls='No', manager='', custodian='Kimbrough Bank'),
    dict(cpty_id='C003', name='Banque Vernoux', type='dealer', country='FR', lei='ZZVERNOUX0USX0000033', bic='VRNXGB2L', csa='Yes', cls='No', manager='', custodian=''),
    dict(cpty_id='C004', name='Fenwick Bank plc', type='dealer', country='GB', lei='ZZFENWICKGBBK0000041', bic='FNWKGB2L', csa='Yes', cls='Yes', manager='', custodian=''),
    dict(cpty_id='C005', name='Ashcombe Capital LP', type='hedge fund', country='US', lei='ZZASHCOMBEUSHF000052', bic='', csa='Yes', cls='No', manager='', custodian='Bascom Bank and Trust'),
    dict(cpty_id='C006', name='Tamsin Partners LLP', type='asset manager', country='GB', lei='ZZTAMSINPAGBAM000018', bic='', csa='Yes', cls='No', manager='', custodian='Fenwick Bank plc'),
    dict(cpty_id='C007', name='Corbel Industries Ltd', type='corporate', country='CA', lei='ZZCORBELINCAX0000027', bic='', csa='No', cls='No', manager='', custodian=''),
    dict(cpty_id='C008', name='Northvale Insurance SE', type='insurer', country='DE', lei='ZZNORTHVALDEIN000064', bic='', csa='Yes', cls='No', manager='', custodian='Banque Vernoux'),
    dict(cpty_id='C009', name='Larkspur Pension Plan', type='pension', country='US', lei='ZZLARKSPURUSPF000036', bic='', csa='Yes', cls='No', manager='Larkspur Investment Office', custodian='Bascom Bank and Trust'),
    dict(cpty_id='C010', name='Whitlock Asset Management', type='asset manager', country='US', lei='ZZWHITLOCKUSAM000072', bic='', csa='Yes', cls='No', manager='', custodian='Bascom Bank and Trust'),
    dict(cpty_id='C011', name='Marlowe Bank AG', type='dealer', country='DE', lei='ZZMARLOWEDEBK0000044', bic='MRLWDEFF', csa='Yes', cls='No', manager='', custodian=''),
    dict(cpty_id='C012', name='Pemberton Foods Inc', type='corporate', country='US', lei='ZZPEMBERTUSX00000091', bic='', csa='No', cls='No', manager='', custodian='Kimbrough Bank'),
    dict(cpty_id='C013', name='Ellery Sovereign Fund', type='fund', country='GB', lei='ZZELLERYSOGBFD000057', bic='', csa='Yes', cls='No', manager='Ellery Investment Partners', custodian='Fenwick Bank plc'),
    # Additional counterparties from local Atlas templates
    dict(cpty_id='C014', name='Cottrell Macro Fund LP', type='hedge fund', country='US', lei='ZZCOTTRE01USFD000007', bic='', csa='Yes', cls='No', manager='Cottrell Capital Partners', custodian='Bascom Bank and Trust'),
    dict(cpty_id='C015', name='Bobwhite Mesa Government Money Fund', type='fund', country='US', lei='ZZREDBUD01USFD000055', bic='', csa='Yes', cls='No', manager='Granberry Asset Management', custodian='Bascom Bank and Trust'),
    dict(cpty_id='C016', name='Mattox Industries Inc.', type='corporate', country='US', lei='ZZMATTOX05USX0000066', bic='MTTXUS33', csa='No', cls='No', manager='', custodian='Kimbrough Bank'),
    dict(cpty_id='C017', name='Pomeroy Securities LLC', type='dealer', country='US', lei='ZZPOMEROY0USX0000012', bic='PMRYUS33', csa='Yes', cls='Yes', manager='', custodian=''),
    dict(cpty_id='C018', name='Wendlinger Bank', type='dealer', country='US', lei='ZZWENDLINGUSBK000089', bic='WNDLUS33', csa='Yes', cls='Yes', manager='', custodian=''),
    dict(cpty_id='C019', name='Kimbrough Bank', type='dealer', country='US', lei='ZZKIMBROUGUSBK000091', bic='KMBRUS33', csa='Yes', cls='No', manager='', custodian=''),
    # Expanded Atlas-style fictional counterparties
    dict(cpty_id='C020', name='Alderney Credit Partners LP', type='hedge fund', country='GB', lei='ZZALDERNEYGBHF000021', bic='', csa='Yes', cls='No', manager='', custodian='Fenwick Bank plc'),
    dict(cpty_id='C021', name='Bramwell Municipal Pension Trust', type='pension', country='US', lei='ZZBRAMWELLUSPF000022', bic='', csa='Yes', cls='No', manager='Whitlock Asset Management', custodian='Bascom Bank and Trust'),
    dict(cpty_id='C022', name='Charenton Vie Assurances SA', type='insurer', country='FR', lei='ZZCHARENTFRIN0000023', bic='', csa='Yes', cls='No', manager='', custodian='Banque Vernoux'),
    dict(cpty_id='C023', name='Dunmore Energy Corp', type='corporate', country='CA', lei='ZZDUNMORECAX00000024', bic='', csa='No', cls='No', manager='', custodian=''),
    dict(cpty_id='C024', name='Eversham Multi-Strategy Fund', type='fund', country='US', lei='ZZEVERSHAMUSFD000025', bic='', csa='Yes', cls='No', manager='Eversham Capital LLC', custodian='Bascom Bank and Trust'),
    dict(cpty_id='C025', name='Falkenrath Privatbank AG', type='dealer', country='DE', lei='ZZFALKENRADBK0000026', bic='FLKRDEFF', csa='Yes', cls='Yes', manager='', custodian=''),
    dict(cpty_id='C026', name='Garrick Life Assurance plc', type='insurer', country='GB', lei='ZZGARRICKGBIN0000027', bic='', csa='Yes', cls='No', manager='', custodian='Fenwick Bank plc'),
    dict(cpty_id='C027', name='Halcyon Quantitative LP', type='hedge fund', country='US', lei='ZZHALCYONUSHF0000028', bic='', csa='Yes', cls='No', manager='', custodian='Kimbrough Bank'),
    dict(cpty_id='C028', name='Iverness Global Fixed Income', type='asset manager', country='GB', lei='ZZIVERNESSGBAM000029', bic='', csa='Yes', cls='No', manager='', custodian='Fenwick Bank plc'),
    dict(cpty_id='C029', name='Kestrel Aerospace Systems Inc', type='corporate', country='US', lei='ZZKESTRELUSX00000030', bic='', csa='No', cls='No', manager='', custodian='Kimbrough Bank'),
    dict(cpty_id='C030', name='Lindenhof Pensionskasse AG', type='pension', country='DE', lei='ZZLINDENHDEPF0000031', bic='', csa='Yes', cls='No', manager='', custodian='Marlowe Bank AG'),
    dict(cpty_id='C031', name='Montclair Treasury Services Ltd', type='corporate', country='CA', lei='ZZMONTCLACAX00000032', bic='', csa='Yes', cls='No', manager='', custodian=''),
    dict(cpty_id='CCP1', name='LCH SwapClear', type='CCP', country='GB', lei='ZZLCHSWAPCGBCC000011', bic='', csa='CCP', cls='No', manager='', custodian=''),
    dict(cpty_id='CCP2', name='CME Clearing', type='CCP', country='US', lei='ZZCMECLEARUSCC000012', bic='', csa='CCP', cls='No', manager='', custodian=''),
    dict(cpty_id='CCP3', name='Eurex Clearing', type='CCP', country='DE', lei='ZZEUREXCLRDECC000013', bic='', csa='CCP', cls='No', manager='', custodian=''),
    dict(cpty_id='CCP4', name='FICC', type='CCP', country='US', lei='ZZFICCGOVTUSCC000014', bic='', csa='CCP', cls='No', manager='', custodian=''),
]

SECURITIES = {
    'US9999T10N16': Bond('US9999T10N16', 'US Treasury 5.00% 15-Nov-2036', 'United States Treasury', 'USD', 5.00, 2, 'ACT/ACT',
                         date(2036, 11, 15), date(2036, 11, 15), 1, 'UST'),
    'ZZDBR0036081': Bond('ZZDBR0036081', 'Bundesrepublik Deutschland 2.60% 15-Aug-2036', 'Federal Republic of Germany', 'EUR', 2.60, 1, 'ACT/ACT',
                         date(2036, 8, 15), date(2036, 8, 15), 2, 'DBR'),
    'ZZNFU0031061': Bond('ZZNFU0031061', 'Northfield Utilities 5.10% 1-Jun-2031', 'Northfield Utilities Co', 'USD', 5.10, 2, '30/360',
                         date(2031, 6, 1), date(2031, 6, 1), 1, 'CORP_USD_A'),
    # added for the 50-trade base: the Treasury curve, a Bobl, an OAT, a second USD corporate and a EUR corporate
    'US9999T02R28': Bond('US9999T02R28', 'US Treasury 4.125% 30-Nov-2028', 'United States Treasury', 'USD', 4.125, 2, 'ACT/ACT',
                         date(2028, 11, 30), date(2028, 11, 30), 1, 'UST'),
    'US9999T05P31': Bond('US9999T05P31', 'US Treasury 4.25% 30-Nov-2031', 'United States Treasury', 'USD', 4.25, 2, 'ACT/ACT',
                         date(2031, 11, 30), date(2031, 11, 30), 1, 'UST'),
    'US9999T30L56': Bond('US9999T30L56', 'US Treasury 4.75% 15-Nov-2056', 'United States Treasury', 'USD', 4.75, 2, 'ACT/ACT',
                         date(2056, 11, 15), date(2056, 11, 15), 1, 'UST'),
    'ZZOBL0031101': Bond('ZZOBL0031101', 'Bundesobligation 2.20% 10-Oct-2031', 'Federal Republic of Germany', 'EUR', 2.20, 1, 'ACT/ACT',
                         date(2031, 10, 10), date(2031, 10, 10), 2, 'DBR'),
    'ZZFRTR0035111': Bond('ZZFRTR0035111', 'OAT 3.00% 25-Nov-2035', 'French Republic', 'EUR', 3.00, 1, 'ACT/ACT',
                          date(2035, 11, 25), date(2035, 11, 25), 2, 'FRTR'),
    'ZZHLX0033031': Bond('ZZHLX0033031', 'Halloran Logistics 5.45% 15-Mar-2033', 'Halloran Logistics Corp', 'USD', 5.45, 2, '30/360',
                         date(2033, 3, 15), date(2033, 3, 15), 1, 'CORP_USD_A'),
    'ZZVLT0030061': Bond('ZZVLT0030061', 'Veltmann Energie 3.375% 4-Jun-2030', 'Veltmann Energie AG', 'EUR', 3.375, 1, 'ACT/ACT',
                         date(2030, 6, 4), date(2030, 6, 4), 2, 'CORP_EUR_A'),
}


def _last_bd(y, m):
    import calendar
    from .calendars import adjust
    return adjust(date(y, m, calendar.monthrange(y, m)[1]), ['NYSE'], 'P')


def _ty_last_trade(y, m):
    import calendar
    from .calendars import adjust
    last = adjust(date(y, m, calendar.monthrange(y, m)[1]), ['NYSE'], 'P')
    return add_bd(last, -7, ['NYSE'])


FUTURES = {
    'TYH7': Future('TYH7', '10-Year T-Note Future Mar 2027', 'CBOT', 'USD', 'BOND', 1000.0, _ty_last_trade(2027, 3),
                   notional_maturity=date(2035, 9, 1), coupon_freq=2, ref_start=date(2027, 3, 1)),
    'FGBLH7': Future('FGBLH7', 'Euro-Bund Future Mar 2027', 'Eurex', 'EUR', 'BOND', 1000.0, add_bd(date(2027, 3, 10), -2, ['TARGET']),
                     notional_maturity=date(2036, 9, 10), coupon_freq=1, ref_start=date(2027, 3, 10)),
    'SR3H7': Future('SR3H7', 'Three-Month SOFR Future Mar 2027', 'CME', 'USD', 'STIR', 2500.0, add_bd(third_wednesday(2027, 6), -1, ['NYSE']),
                    ref_start=third_wednesday(2027, 3), ref_end=third_wednesday(2027, 6), rate_index='SOFR'),
    # added for the 50-trade base. 2- and 5-year notes trade to the last business day of the month; ticks 1/8 and 1/4 of 1/32
    'TUH7': Future('TUH7', '2-Year T-Note Future Mar 2027', 'CBOT', 'USD', 'BOND', 2000.0, _last_bd(2027, 3),
                   notional_maturity=date(2029, 3, 1), coupon_freq=2, ref_start=date(2027, 3, 1), tick=1 / 256),
    'FVH7': Future('FVH7', '5-Year T-Note Future Mar 2027', 'CBOT', 'USD', 'BOND', 1000.0, _last_bd(2027, 3),
                   notional_maturity=date(2032, 3, 1), coupon_freq=2, ref_start=date(2027, 3, 1), tick=1 / 128),
    'FGBMH7': Future('FGBMH7', 'Euro-Bobl Future Mar 2027', 'Eurex', 'EUR', 'BOND', 1000.0, add_bd(date(2027, 3, 10), -2, ['TARGET']),
                     notional_maturity=date(2032, 3, 10), coupon_freq=1, ref_start=date(2027, 3, 10), tick=0.01),
    'SR3M7': Future('SR3M7', 'Three-Month SOFR Future Jun 2027', 'CME', 'USD', 'STIR', 2500.0, add_bd(third_wednesday(2027, 9), -1, ['NYSE']),
                    ref_start=third_wednesday(2027, 6), ref_end=third_wednesday(2027, 9), rate_index='SOFR'),
    # Eurex Three-Month Euribor: last trading two TARGET days before the third Wednesday; EUR 1m, so EUR 2,500 a point; tick 0.005
    'FEU3H7': Future('FEU3H7', 'Three-Month Euribor Future Mar 2027', 'Eurex', 'EUR', 'STIR', 2500.0, add_bd(third_wednesday(2027, 3), -2, ['TARGET']),
                     ref_start=third_wednesday(2027, 3), ref_end=third_wednesday(2027, 6), rate_index='EURIBOR3M', tick=0.005),
}
