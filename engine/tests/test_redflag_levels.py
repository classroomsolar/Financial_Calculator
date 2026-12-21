"""Audit of 21 Dec 2026 (06-1, 06-2, 06-3, 06-6, 06-8, F7): the level of every audit case, through the real functions.

Channels: F = an NSE filing through the runner's builder (filings_build.build) and rules.evaluate; H = a daily headline
(feeds.redflag_type with the mapped symbol) ; O = an official SEBI / RBI title ; N / G = a newspaper fact read by the
Claude reader / the Gemini reader. Expected: "C" CONFIRMED (sell at the next open), "S" SUSPECTED (blocks new buys),
"-" no flag. The wordings are the auditor's (SYNTHETIC, in the style of NSE / SEBI / headlines) except where a row says
LIVE (a title of website/data/latest.json) or REAL (a published SEBI title); no row is market evidence."""
import datetime as dt
import json
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))
from news import feeds, filings_build as fb, resolver  # noqa: E402
from redflags import company_map, filings, rules  # noqa: E402

IST = rules.IST
NOW = dt.datetime(2026, 12, 24, 10, 0, tzinfo=IST)
T = "2026-12-23T18:00:00+05:30"
UNI = company_map.Universe.load(ENGINE / "config" / "universe" / "nifty500.csv")
RS = resolver.from_config(json.loads((ENGINE / "config" / "news_reader.json").read_text(encoding="utf-8"))).resolve
NAMES = filings.universe_names()
INFO = " has informed the Exchange regarding "


def _res(**kw):
    return company_map.resolve(UNI, **kw)


def _worst(result):
    levels = {g["level"] for g in result["groups"]}
    return "C" if rules.CONFIRMED in levels else "S" if rules.SUSPECTED in levels else "-"


def filing(sym, desc):
    """desc starting with '=' is the whole description; otherwise NSE's usual opening is put before it."""
    co = UNI.by_symbol[sym]
    desc = desc[1:] if desc.startswith("=") else co + INFO + desc
    raw = {"items": [{"feed": "Announcements", "title": co, "description": desc, "link_kind": "filing",
                      "link": "https://nsearchives.nseindia.com/corporate/x_23122026.pdf", "published_ist": T,
                      "date_kind": "published"}], "feeds": {"Announcements": "ok"}}
    doc, rep = fb.build(raw, "2026-12-24", resolve=RS, names=NAMES, now=NOW)
    assert not rep["unresolved"] and not rep["rejected"], rep
    return _worst(rules.evaluate([], [], _res, now=NOW, filing_items=doc["items"]))


def headline(sym, title):
    typ = feeds.redflag_type(title, sym)
    if typ is None:
        return "-"
    return _worst(rules.evaluate([], [], _res, now=NOW, headline_items=[
        {"symbol": sym, "type": typ, "title": title, "link": "https://example.invalid/a", "published_ist": T,
         "source": "SYNTH"}]))


def official(source, title):
    r = rules.evaluate([{"source": source, "source_name": source, "title": title, "raw_text": title,
                         "link": "https://www.sebi.gov.in/enforcement/orders/dec-2026/x.html", "published_ist": T,
                         "category": "enforcement/orders", "subject": None}], [], _res, now=NOW)
    return _worst(r)


def paper(sym, typ_summary, gemini=False):
    typ, summary = typ_summary
    f = {"type": typ, "company": UNI.by_symbol[sym], "symbol": sym, "hard_event": True, "paper": "ET", "page": 3,
         "edition_date": "2026-12-23", "summary": summary}
    f.update({"reader": "gemini", "copy_check_status": "NO_PAPER_TEXT"} if gemini else {"copy_check_status": "PASS"})
    return _worst(rules.evaluate([], [f], _res, now=NOW))


RUN = {"F": filing, "H": headline, "O": official, "N": paper, "G": lambda s, t: paper(s, t, gemini=True)}
CASES = [
    ('F01', 'F', 'INFY', 'Resignation of Statutory Auditors M/s ABC & Co LLP', 'C'),
    ('F02', 'F', 'IDEA', 'default in payment of interest on non-convertible debentures due on December 22, 2026', 'C'),
    ('F03', 'F', 'ADANIENT', 'admission of insolvency petition against the Company by NCLT, Mumbai Bench; commencement of CIRP', 'C'),
    ('F04', 'F', 'SUNPHARMA', 'SEBI interim order restraining the Company and its promoters from accessing the securities market', 'C'),
    ('F05', 'F', 'RELIANCE', 'search conducted by the Directorate of Enforcement at the registered office of the Company', 'S'),
    ('F06', 'F', 'LT', 'fire at its Hazira plant; operations suspended', 'S'),
    ('F07', 'F', 'ITC', 'imposition of penalty of Rs 2.4 lakh by GST authority', 'S'),
    ('F08', 'F', 'TATASTEEL', 'revision in credit rating: CARE downgraded the long-term rating to CARE BB+ from CARE BBB-', 'C'),
    ('F09', 'F', 'TATASTEEL', 'Credit Rating - ICRA has downgraded the long term rating to [ICRA]AA from [ICRA]AA+', 'S'),
    ('F10', 'F', 'AXISBANK', 'reporting of fraud of Rs 350 crore in a borrower account to RBI', 'S'),
    ('F11', 'F', 'WIPRO', 'the statutory auditors of the Company have tendered their resignation with immediate effect', 'C'),
    ('F12', 'F', 'WIPRO', 'M/s XYZ LLP have resigned as Statutory Auditors of the Company', 'C'),
    ('F13', 'F', 'IDEA', 'delay in repayment of principal of term loan from banks', 'S'),
    ('F14', 'F', 'IDEA', 'non-payment of interest due on NCDs on the due date', 'C'),
    ('F15', 'F', 'ADANIENT', 'arrest of the Managing Director by the Central Bureau of Investigation', 'S'),
    ('F16', 'F', 'ADANIENT', 'raid / search and survey by Income Tax Department at the offices of the Company', 'S'),
    ('F17', 'F', 'SUNPHARMA', 'USFDA warning letter received for the Halol facility', 'S'),
    ('F18', 'F', 'SUNPHARMA', 'USFDA import alert on the Mohali facility', 'S'),
    ('F19', 'F', 'WIPRO', 'resignation of Chief Financial Officer citing governance concerns', '-'),
    ('F20', 'F', 'IDEA', 'declaration of the account of the Company as wilful defaulter by State Bank of India', 'C'),
    ('F21', 'F', 'IDEA', 'invocation of pledged shares held by the promoter by lenders', 'S'),
    ('F30', 'F', 'HDFCBANK', 'NCLT convened meeting of equity shareholders for the Scheme of Amalgamation', '-'),
    ('F31', 'F', 'ITC', "filing of joint petition with the Hon'ble NCLT, Kolkata Bench for the Scheme of Arrangement (demerger)", '-'),
    ('F32', 'F', 'TATASTEEL', "Hon'ble NCLT has sanctioned the scheme of amalgamation of a subsidiary with the Company", '-'),
    ('F33', 'F', 'LT', 'intimation of hearing before NCLT for merger of wholly owned subsidiary', '-'),
    ('F34', 'F', 'BRITANNIA', 'launch of a new range of pre-packed snacks and dairy products', '-'),
    ('F35', 'F', 'INFY', 'launch of an AI-based fraud detection platform for banks', '-'),
    ('F36', 'F', 'TCS', 'Press Release: TCS selected by a European bank to modernise fraud prevention and financial crime compliance', '-'),
    ('F37', 'F', 'WIPRO', 'resignation of internal auditor of the Company and appointment of a new internal auditor', 'S'),
    ('F38', 'F', 'RELIANCE', 'appointment of Cost Auditor consequent to resignation of the existing cost auditors', '-'),
    ('F39', 'F', 'RELIANCE', 'appointment of statutory auditors to fill the casual vacancy; new auditors have not resigned from any listed entity', '-'),
    ('F40', 'F', 'INFY', 'financial results; the statutory auditors have issued an audit report with unmodified opinion', '-'),
    ('F41', 'F', 'INFY', 'declaration that the audit report carries an unqualified opinion', '-'),
    ('F42', 'F', 'ITC', 'declaration by promoters under Regulation 31(4) that they have not made any encumbrance, directly or indirectly, during the financial year', '-'),
    ('F43', 'F', 'RELIANCE', 'release of pledge on 2 crore equity shares by promoter group', '-'),
    ('F44', 'F', 'RELIANCE', 'release of encumbrance on equity shares held by the promoter', '-'),
    ('F45', 'F', 'BHEL', 'receipt of final order of Rs 9,000 crore from NTPC for a thermal project', '-'),
    ('F46', 'F', 'LT', 'High Court interim order staying the GST demand on the Company', '-'),
    ('F47', 'F', 'LT', 'receipt of interim order in favour of the Company in arbitration against a State authority', '-'),
    ('F48', 'F', 'AXISBANK', 'filing of insolvency application before NCLT against a corporate borrower', '-'),
    ('F49', 'F', 'SUNPHARMA', 'closure of USFDA inspection of the Halol facility with Establishment Inspection Report', '-'),
    ('F50', 'F', 'INFY', 'Closure of Trading Window', '-'),
    ('F51', 'F', 'ITC', 'voluntary liquidation of a step-down overseas subsidiary', '-'),
    ('F52', 'F', 'ITC', 'liquidation of dormant wholly owned subsidiary in Singapore', '-'),
    ('F53', 'F', 'HDFCBANK', "Hon'ble Supreme Court has dismissed the appeal filed against the Bank; no penalty is payable", '-'),
    ('F54', 'F', 'RELIANCE', 'NIL disclosure of defaults on payment of interest or repayment of principal on loans from banks', '-'),
    ('F55', 'F', 'RELIANCE', 'quarterly statement that there is no default on loans and unlisted debt securities', '-'),
    ('F56', 'F', 'GMRAIRPORT', 'the resolution plan submitted by the Company for a corporate debtor has been approved by NCLT under the IBC', '-'),
    ('F57', 'F', 'TATASTEEL', 'the company has emerged as the successful resolution applicant for a steel company under CIRP', '-'),
    ('F58', 'F', 'INFY', 'SEBI (Prohibition of Insider Trading) Regulations: code of fair disclosure', '-'),
    ('F59', 'F', 'ITC', 'shutdown of plant for annual maintenance for 10 days', '-'),
    ('F60', 'F', 'IDEA', 'sale of stake by promoter to a strategic investor', 'S'),
    ('F61', 'F', 'INFY', 'order in the matter of a third party where the Company is not a party; no impact', '-'),
    ('F62', 'F', 'ADANIENT', '=The Exchange has sought clarification from Adani Enterprises Ltd. with respect to the news item which appeared in media dated December 23, 2026 captioned "Enforcement Directorate searches premises in Adani Enterprises case". The response of the company is awaited.', 'S'),
    ('F63', 'F', 'ADANIENT', '=Adani Enterprises Ltd. has clarified to the Exchange that the news item dated December 23, 2026 published in several media outlets under the caption Company faces fraud probe by Enforcement Directorate and Serious Fraud Investigation Office is baseless, incorrect and denied', 'S'),
    ('F64', 'F', 'ADANIENT', '=Adani Enterprises Ltd. strongly denies the media reports which appeared this morning on certain news portals and television channels alleging that its long-time statutory auditor resigned over the treatment of certain related party loans', 'S'),
    ('F65', 'F', 'HDFCBANK', 'Reserve Bank of India revokes business restrictions on the Bank', '-'),
    ('F66', 'F', 'HDFCBANK', 'RBI has lifted the business restrictions imposed on the Bank', '-'),
    ('F67', 'F', 'IEX', 'SEBI settlement order: proceedings settled on payment of Rs 20 lakh', 'S'),
    ('F68', 'F', 'LT', 'cancellation of licence granted to a competitor; no effect on the Company', '-'),
    ('F69', 'F', 'TCS', 'Prosecution lodged against former employee; the Company is the complainant', '-'),
    ('H01', 'H', 'INFY', 'Infosys statutory auditor resigns abruptly', 'S'),
    ('H02', 'H', 'PAYTM', 'NCLT admits insolvency plea against Paytm', 'S'),
    ('H03', 'H', 'TATASTEEL', "Stocks to buy: Tata Steel among brokerages' high-conviction ideas for 2027", '-'),
    ('H04', 'H', 'INFY', 'Infosys launches AI tool to detect fraud in payments', '-'),
    ('H05', 'H', 'RELIANCE', 'Reliance pledges Rs 75,000 crore investment in Northeast', '-'),
    ('H06', 'H', 'ITC', 'ITC pledges to become plastic neutral, plants 10 crore trees', '-'),
    ('H07', 'H', 'BHEL', 'BHEL bags Rs 6,000 crore final order from NTPC', '-'),
    ('H08', 'H', 'LT', 'L&T wins arbitration, tribunal order against NHAI for Rs 500 crore', '-'),
    ('H09', 'H', 'SBIN', 'SBI moves NCLT against Reliance Infra over loan default', '-'),
    ('H10', 'H', 'HDFCBANK', 'HDFC Bank customer loses Rs 1 crore in digital arrest fraud', '-'),
    ('H11', 'H', 'MARUTI', 'Maruti Suzuki plant reopens after shutdown', '-'),
    ('H12', 'H', 'RELIANCE', 'US crude price drop: refinery shutdowns in Europe to lift Reliance margins', '-'),
    ('H13', 'H', 'HINDALCO', 'Novelis Oswego plant fire: Hindalco subsidiary restarts operations', '-'),
    ('H14', 'H', 'BRITANNIA', 'Britannia to enter pre-packed fresh food segment', '-'),
    ('H15', 'H', 'TMPV', 'JLR lowers guidance for FY27', 'S'),
    ('H16', 'H', 'INFY', 'Infosys maintains guidance; Wipro cuts guidance', '-'),
    ('H17', 'H', 'YESBANK', "Yes Bank rating upgraded by Moody's, default risk recedes", '-'),
    ('H18', 'H', 'ADANIENT', 'Adani Enterprises gets clean chit from SEBI; fraud allegations dismissed', '-'),
    ('H19', 'H', 'ADANIENT', 'SEBI drops fraud charges against Adani Enterprises', '-'),
    ('H20', 'H', 'ZEEL', 'NCLAT allows Zee appeal, stays insolvency proceedings', '-'),
    ('H21', 'H', 'JSWSTEEL', 'JSW Steel gets NCLT nod to acquire Bhushan Power', '-'),
    ('H22', 'H', 'INDIGO', 'DGCA slaps Rs 22 crore penalty on IndiGo', 'S'),
    ('H23', 'H', 'SUNPHARMA', 'Sun Pharma gets USFDA warning letter for Halol plant', 'S'),
    ('H24', 'H', 'IDFCFIRSTB', 'ED arrests former IDFC First Bank executive in money laundering case', 'S'),
    ('H25', 'H', 'INFY', 'Infosys CFO resigns', '-'),
    ('H26', 'H', 'HAL', 'Tejas crash: HAL suspends operations at Nashik unit', 'S'),
    ('O01', 'O', 'sebi_rss', 'Interim Order in the matter of Infosys Limited', 'C'),
    ('O02', 'O', 'sebi_rss', 'Adjudication Order in the matter of Infosys Limited', 'S'),
    ('O03', 'O', 'sebi_rss', 'Adjudication Order in respect of Mr. X in the matter of Infosys Limited', 'S'),
    ('O04', 'O', 'sebi_rss', 'Final Order in the matter of dealings in illiquid stock options', '-'),
    ('O05', 'O', 'rbi', 'RBI imposes monetary penalty on HDFC Bank Limited', 'S'),
    ('O06', 'O', 'sebi_rss', 'Revocation Order in the matter of Infosys Limited', '-'),
    ('O07', 'O', 'sebi_rss', 'Final Order in the matter of insider trading in the shares of Infosys Limited', '-'),
    ('O08', 'O', 'sebi_rss', 'Final Order in the matter of front running of trades of Axis Bank Limited by certain entities', '-'),
    ('O09', 'O', 'sebi_rss', 'Confirmatory Order in the matter of trading in the shares of Infosys Limited by certain entities', '-'),
    ('O10', 'O', 'sebi_rss', 'Exemption Order in the matter of proposed acquisition of shares of ITC Limited', '-'),
    ('N01', 'N', 'INFY', ('auditor_resignation', 'Statutory auditor of Infosys resigned citing lack of information.'), 'C'),
    ('G01', 'G', 'INFY', ('auditor_resignation', 'Statutory auditor of Infosys resigned citing lack of information.'), 'S'),
    ('G02', 'G', 'IDEA', ('debt_default_or_downgrade', 'Vodafone Idea missed an interest payment and defaulted on its bonds.'), 'S'),
    ('N02', 'N', 'SBIN', ('insolvency_or_nclt', 'State Bank of India filed an insolvency petition at the NCLT against a steel firm that defaulted.'), '-'),
    ('N03', 'N', 'PAYTM', ('insolvency_or_nclt', "NCLT rejected the company's insolvency plea against WinZO over unpaid advertising bills."), '-'),
    ('N04', 'N', 'LICHSGFIN', ('fraud_or_forensic', 'ED searched premises of a borrower group accused of defrauding LIC Housing Finance of Rs 1,322 crore.'), '-'),
    ('M01F', 'F', 'IDEA', 'NCLAT dismisses company plea against insolvency proceedings', 'S'),
    ('M01H', 'H', 'IDEA', 'NCLAT dismisses company plea against insolvency proceedings', 'S'),
    ('M02F', 'F', 'ADANIENT', 'Supreme Court refuses to set aside fraud classification of the company account', 'S'),
    ('M02H', 'H', 'ADANIENT', 'Supreme Court refuses to set aside fraud classification of the company account', 'S'),
    ('M03F', 'F', 'ADANIENT', 'SAT dismisses company application, upholds SEBI interim order', 'S'),
    ('M03H', 'H', 'ADANIENT', 'SAT dismisses company application, upholds SEBI interim order', 'S'),
    ('M04F', 'F', 'YESBANK', 'RBI revokes banking licence of the bank', 'C'),
    ('M04H', 'H', 'YESBANK', 'RBI revokes banking licence of the bank', 'S'),
    ('M05F', 'F', 'INFY', 'NCLT sets aside resolution plan and orders liquidation of the company', 'C'),
    ('M05H', 'H', 'INFY', 'NCLT sets aside resolution plan and orders liquidation of the company', 'S'),
    ('M06F', 'F', 'IDEA', 'Lenders reject claims of the company and declare default', 'S'),
    ('M06H', 'H', 'IDEA', 'Lenders reject claims of the company and declare default', 'S'),
    ('M07F', 'F', 'WIPRO', 'XYZ LLP resigns as statutory auditor of the company', 'C'),
    ('M07H', 'H', 'WIPRO', 'XYZ LLP resigns as statutory auditor of the company', 'S'),
    ('M08F', 'F', 'RELIANCE', 'search by Directorate of Enforcement at offices of the company', 'S'),
    ('M08H', 'H', 'RELIANCE', 'search by Directorate of Enforcement at offices of the company', 'S'),
    ('M09F', 'F', 'IDEA', 'non-payment of interest and principal on NCDs due 22 December', 'C'),
    ('M09H', 'H', 'IDEA', 'non-payment of interest and principal on NCDs due 22 December', 'S'),
    ('M10F', 'F', 'SUNPHARMA', 'USFDA issues warning letter to Halol plant', 'S'),
    ('M10H', 'H', 'SUNPHARMA', 'USFDA issues warning letter to Halol plant', 'S'),
    ('M11F', 'F', 'ADANIENT', 'CBI arrests managing director in bribery case', 'S'),
    ('M11H', 'H', 'ADANIENT', 'CBI arrests managing director in bribery case', 'S'),
    ('R01', 'O', 'sebi_rss', 'Order in the matter of front running trades of big client Life Insurance Corporation of India by multiple entities', '-'),
    ('R02', 'O', 'sebi_rss', 'Adjudication Order in the matter of insider trading activity of an entity in the scrip of Jindal Steel and Power Limited', '-'),
    ('R03', 'O', 'sebi_rss', 'Order under section 15-I(3) of the SEBI Act, 1992 in the matter of suspected insider trading activity of certain entities in the scrip of Indian Oil Corporation Ltd.', '-'),
    ('R04', 'O', 'sebi_rss', 'Final Order in the matter of insider trading in the shares of Infosys Limited', '-'),
    ('R05', 'O', 'sebi_rss', 'Order in respect of HDFC Bank Ltd. issued under RC-3747 of 2021 drawn against Mr A B', '-'),
    ('R06', 'F', 'DABUR', "pronouncement of order by the Hon'ble NCLT in the matter of Scheme of Amalgamation", '-'),
    ('R07', 'F', 'AMBER', 'Scheme of Arrangement - first motion application filed with NCLT', '-'),
    ('R08', 'F', 'DELHIVERY', 'NCLT order on merger of Spoton Logistics Private Limited with the Company', '-'),
    ('X01', 'F', 'IIFL', '=The Exchange has sought clarification from IIFL Finance Limited with respect to recent news item captioned "Enforcement Directorate questions IIFL Finance over Rs 9,292-crore cash splitting, attaches properties" . The response of the company is awaited and will be put up on the website of the Exchange.', 'S'),
    ('X02', 'F', 'IIFL', '=The Exchange has sought clarification from IIFL Finance Limited with respect to recent news item captioned "I-T department questions IIFL Finance over Rs 9,292-crore cash splitting, as statutory auditor of the lender resigned and quit the audit" . The response of the company is awaited.', 'S'),
    ('L01-LIVE', 'H', 'PAYTM', "NCLT rejects Paytm's ₹3.6 crore insolvency plea against WinZO over unpaid ad bills", '-'),
    ('L02-LIVE', 'H', 'GLAND', "Gland Pharma's Hyderabad facility gets VAI status as USFDA closes inspection", '-'),
    ('L03-LIVE', 'H', 'LICHSGFIN', 'ED raids Subhash Chandra: Inside the ₹1,322 crore LIC Housing Finance loan fraud probe', '-'),
    ('L04-LIVE', 'H', 'LICI', 'ED raids Subhash Chandra-linked premises in LIC loan case: Inside his insolvency proceedings and NCLT order', '-'),
    ('L05-LIVE', 'H', 'MARUTI', 'Maruti Suzuki flags production hit at Haryana plants after fire at supplier’s facility amid 2.25 lakh vehicle backlog', '-'),
    ('L06-LIVE', 'H', 'MAHABANK', 'Bank of Maharashtra shares fall nearly 6% after cyberattack puts ₹93 crore fraud in spotlight', 'S'),
    ('L07-LIVE', 'H', 'IIFL', 'Exclusive | IIFL Finance faces potential tax penalty of ₹9,292 crore; shares decline 14%', 'S'),
    ('L08-LIVE', 'H', 'SCI', 'Major fire breaks out at Shipping Corporation of India premises in Kolkata, several feared trapped', 'S'),
    ('L09-LIVE', 'H', 'VEDL', 'Vedanta faces refinery shutdown risk as Odisha miner opposes bauxite supply', 'S'),
    ('L10-LIVE', 'H', 'SANSERA', 'Sansera Engineering shares worth ₹1,085 crore change hands in block window; Promoters likely sellers', 'S'),
    ('K01', 'H', 'PAYTM', "NCLT admits operational creditor's insolvency plea against Paytm over unpaid bills", 'S'),
    ('K02', 'H', 'PAYTM', "NCLAT rejects Paytm's plea against insolvency order", 'S'),
    ('K03', 'H', 'YESBANK', 'ED raids Yes Bank offices in loan fraud case', 'S'),
    ('K04', 'H', 'LICHSGFIN', 'CBI books LIC Housing Finance officials in loan fraud case', 'S'),
    ('K05', 'H', 'VEDL', 'Vedanta promoters pledge shares worth Rs 500 crore to lenders', 'S'),
    ('K06', 'H', 'GLAND', 'Gland Pharma shuts Hyderabad facility after USFDA inspection', 'S'),
    ('K07', 'H', 'MARUTI', "Maruti Suzuki halts production at Manesar after fire at supplier's facility", 'S'),
    ('K08', 'H', 'LT', 'SEBI order against L&T over disclosure lapses', 'S'),
    ('K09', 'H', 'SBIN', 'SBI defaults on bond payment, moves court against rating cut', 'S'),
    ('K10', 'H', 'INFY', 'Auditor failed to detect fraud at Infosys, says SEBI', 'S'),
    ('K11', 'H', 'ADANIENT', 'SEBI refuses to drop fraud charges against Adani Enterprises', 'S'),
    ('K12', 'H', 'HDFCBANK', 'RBI refuses to lift business restrictions on HDFC Bank', 'S'),
    ('K13', 'F', 'JSWSTEEL', 'NCLT order admitting the insolvency petition filed against the Company; the resolution professional is appointed', 'C'),
    ('K14', 'F', 'TATASTEEL', 'commencement of corporate insolvency resolution process against a subsidiary of the Company', 'S'),
    ('K15', 'F', 'IDEA', 'the Company has defaulted in payment of interest due on its debentures', 'C'),
    ('K16', 'F', 'IDEA', 'resignation of statutory auditors of a subsidiary', 'S'),
    ('K17', 'F', 'IDEA', 'possible default in payment of interest if the proposed fund raise is delayed', 'S'),
    ('K18', 'F', 'TATASTEEL', 'CRISIL has revised the rating to CRISIL A+ from CRISIL AA-, a downgrade', 'S'),
    ('K19', 'F', 'ADANIENT', 'RBI penalises the Company for fraud: penalty of Rs 50 crore on the Company', 'C'),
    ('K20', 'O', 'sebi_rss', 'Final Order in the matter of diversion of funds by Infosys Limited', 'C'),
    ('K21', 'O', 'sebi_rss', 'Order in the matter of public issue of Infosys Limited', 'S'),
    ('K22', 'O', 'sebi_rss', 'Interim order restraining Infosys Limited and its promoters from the securities market', 'C'),
    ('K23', 'O', 'sebi_rss', 'Order on a complaint filed by Infosys Limited against a stock broker', '-'),
    ('K24', 'F', 'INFY', '=Infosys Limited has informed the Exchange regarding the matter described below. The background is set out at length in this note. The background is set out at length in this note. The background is set out at length in this note. The background is set out at length in this note. The background is set out at length in this note. The background is set out at length in this note. The background is set out at length in this note. The background is set out at length in this note. The statutory auditors of the Company have resigned. The company strongly denies every one of the reasons reported in the media.', 'S'),
    ('K25', 'N', 'SBIN', ('debt_default_or_downgrade', 'State Bank of India defaulted on its overseas bonds, the lender said.'), 'C'),
    ('K26', 'H', 'HAL', 'HAL resumes operations at Nashik unit after halt', '-'),
    ('K27', 'H', 'BANKBARODA', 'Bank of Baroda declares Reliance Communications account a fraud', '-'),
    ('K29', 'N', 'INFY', ('sebi_or_regulator_order', "SAT dismissed the company's appeal against BSE's trading suspension over unfiled results; Sebi rules cited."), 'S'),
    ('K30', 'F', 'YESBANK', 'SEBI interim order restraining ABC Broking Limited from the securities market', 'S'),
    ('K31', 'F', 'YESBANK', 'RBI imposes business restrictions on the Bank', 'C'),
    ('K32', 'O', 'sebi_rss', 'Order against Mr. A in the matter of Infosys Limited', 'S'),
    ('K33', 'H', 'INFY', 'Infosys gets GST penalty order of Rs 1 crore; to appeal', 'S'),
    ('K34', 'F', 'IDEA', 'default on payment of interest by ABC Limited on debentures held by the Company', 'S'),
    ('K35', 'F', 'IDEA', 'NCLT Delhi admits insolvency application filed by ABC Realty Limited against the Company', 'C'),
    ('K36', 'H', 'SUNPHARMA', "USFDA lifts import alert on Sun Pharma's Mohali plant", '-'),
    ('K28', 'H', 'ITC', 'Tribunal order against ITC upheld, Rs 200 crore penalty stays', 'S'),
]


@pytest.mark.parametrize("cid,channel,who,text,want", CASES, ids=[c[0] for c in CASES])
def test_level_of_every_audit_case(cid, channel, who, text, want):
    assert RUN[channel](who, text) == want
