"""Generate 100% synthetic, offline test fixtures for Member 1 (M1-M5).

No real personal data and no live scam URLs. All domains use RFC 2606
reserved suffixes (.example / .invalid / .test) and fake phone numbers.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Tuple

import cv2
import numpy as np
import segno
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FIXTURES_DIR = Path(__file__).resolve().parent
QR_DIR = FIXTURES_DIR / "qr"
SNAP_DIR = FIXTURES_DIR / "snapshots"


def _load_font(size: int, tamil: bool = False) -> ImageFont.ImageFont:
    candidates = (
        [
            r"C:\Windows\Fonts\Nirmala.ttc",
            r"C:\Windows\Fonts\Nirmala.ttf",
            r"C:\Windows\Fonts\NirmalaUI.ttf",
            r"C:\Windows\Fonts\latha.ttf",
        ]
        if tamil
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\DejaVuSans.ttf",
        ]
    )
    for path in candidates:
        p = Path(path)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def generate_ncrp_csv_and_ground_truth() -> None:
    rows = [
        {
            "complaint_id": "SYN-2026-0001",
            "reported_at": "2026-12-01T09:10:00Z",
            "source": "NCRP_SYNTHETIC",
            "language": "en",
            "url": "hxxps://demobank-kyc-update[.]example/verify",
            "upi_id": "demokyc@okexample",
            "phone": "+919000000101",
            "email": "alert@demobank-kyc-update.example",
            "telegram": "@demobank_kyc_bot",
            "whatsapp": "",
            "social_handle": "",
            "amount_inr": "45000",
            "narrative": (
                "Victim received SMS claiming DemoBank account will be blocked today unless KYC "
                "is updated at hxxps://demobank-kyc-update[.]example/verify. Scammer requested OTP "
                "and Rs 45000 via UPI demokyc@okexample. Contacted via Telegram @demobank_kyc_bot "
                "and phone +919000000101."
            ),
        },
        {
            "complaint_id": "SYN-2026-0002",
            "reported_at": "2026-12-02T11:25:00Z",
            "source": "NCRP_SYNTHETIC",
            "language": "en",
            "url": "hxxp://fast-loan-approval(dot)example/apply",
            "upi_id": "quickloanfee@ybl",
            "phone": "9000000102",
            "email": "hr-loans@fast-loan-approval.example",
            "telegram": "",
            "whatsapp": "wa.me/919000000102",
            "social_handle": "",
            "amount_inr": "12500",
            "narrative": (
                "Ad promised instant zero-CIBIL loan of Rs 500000 in 5 minutes via "
                "hxxp://fast-loan-approval(dot)example/apply. Demanded processing fee of Rs 12500 "
                "to quickloanfee@ybl before disbursal. Follow-up on WhatsApp wa.me/919000000102 "
                "and email hr-loans@fast-loan-approval.example."
            ),
        },
        {
            "complaint_id": "SYN-2026-0003",
            "reported_at": "2026-12-03T14:40:00Z",
            "source": "NCRP_SYNTHETIC",
            "language": "en",
            "url": "h t t p s : / / crypto-double . example / join",
            "upi_id": "profitpool@okdemo",
            "phone": "+91 90000 00103",
            "email": "",
            "telegram": "t.me/double_profits_demo",
            "whatsapp": "",
            "social_handle": "@double_profits_demo",
            "amount_inr": "80000",
            "narrative": (
                "Social media account @double_profits_demo promised 300% weekly returns on a "
                "partner portal h t t p s : / / crypto-double . example / join and clone shop "
                "arnazon-deals.example. Victim pushed to Telegram t.me/double_profits_demo and "
                "transferred Rs 80000 to UPI profitpool@okdemo."
            ),
        },
        {
            "complaint_id": "SYN-2026-0004",
            "reported_at": "2026-12-04T16:05:00Z",
            "source": "NCRP_SYNTHETIC",
            "language": "ta",
            "url": "hxxps://tneb-bill-pay[.]example/now",
            "upi_id": "ebbillhelp@ybl",
            "phone": "௯௦௦௦௦௦௦௧௦௪",
            "email": "",
            "telegram": "",
            "whatsapp": "",
            "social_handle": "",
            "amount_inr": "18500",
            "narrative": (
                "இன்று இரவு மின் இணைப்பு துண்டிக்கப்படும் என்று குறுஞ்செய்தி வந்தது. "
                "பணம் ௧௮௫௦௦ ரூபாயை ebbillhelp@ybl என்ற UPI ஐடிக்கு அனுப்பச் சொன்னார்கள். "
                "தொடர்பு எண் ௯௦௦௦௦௦௦௧௦௪ மற்றும் இணையதளம் hxxps://tneb-bill-pay[.]example/now."
            ),
        },
        {
            "complaint_id": "SYN-2026-0005",
            "reported_at": "2026-12-05T18:20:00Z",
            "source": "NCRP_SYNTHETIC",
            "language": "ta",
            "url": "",
            "upi_id": "taskpay99@ibl",
            "phone": "+91௯௦௦௦௦௦௦௧௦௫",
            "email": "",
            "telegram": "@tn_task_income_demo",
            "whatsapp": "+919000000105",
            "social_handle": "",
            "amount_inr": "25000",
            "narrative": (
                "வீட்டிலிருந்து வேலை தினமும் ௫௦௦௦ ரூபாய் சம்பாதிக்கலாம் என்று வாட்ஸ்அப் "
                "+91௯௦௦௦௦௦௦௧௦௫ மற்றும் டெலிகிராம் @tn_task_income_demo மூலம் தொடர்பு கொண்டனர். "
                "முதலில் taskpay99@ibl க்கு முன்பணம் செலுத்த கட்டாயப்படுத்தினர்."
            ),
        },
        {
            "complaint_id": "SYN-2026-0006",
            "reported_at": "2026-12-06T08:15:00Z",
            "source": "NCRP_SYNTHETIC",
            "language": "mixed",
            "url": "hxxps://ind1apost-track[.]example/customs",
            "upi_id": "customsclear@okaxis",
            "phone": "+91-9000000106",
            "email": "clearance@ind1apost-track.example",
            "telegram": "",
            "whatsapp": "",
            "social_handle": "",
            "amount_inr": "32000",
            "narrative": (
                "Parcel customs-la hold aagiruku nu call pannanga. Urgent-ah Rs 32000 pay panna "
                "sonnanga customsclear@okaxis ku. Fake link hxxps://ind1apost-track[.]example/customs "
                "and email clearance@ind1apost-track.example. Illana legal arrest threat kuduthanga."
            ),
        },
        {
            "complaint_id": "SYN-2026-0007",
            "reported_at": "2026-12-07T12:50:00Z",
            "source": "NCRP_SYNTHETIC",
            "language": "mixed",
            "url": "hxxps://demobank-rewards(dot)example/claim",
            "upi_id": "rewardsclaim@ybl",
            "phone": "9000000107",
            "email": "",
            "telegram": "",
            "whatsapp": "",
            "social_handle": "",
            "amount_inr": "9500",
            "narrative": (
                "DemoBank credit card reward points expire aaguthu nu SMS vanthuchu. "
                "Claim panna hxxps://demobank-rewards(dot)example/claim open panni card PIN/OTP "
                "enter panna sonnanga, apram rewardsclaim@ybl ku token fee ketanga. Phone: 9000000107."
            ),
        },
        {
            "complaint_id": "SYN-2026-0008",
            "reported_at": "2026-12-08T10:00:00Z",
            "source": "NCRP_SYNTHETIC",
            "language": "en",
            "url": "https://support.library.example/hours",
            "upi_id": "",
            "phone": "",
            "email": "desk@library.example",
            "telegram": "",
            "whatsapp": "",
            "social_handle": "",
            "amount_inr": "",
            "narrative": (
                "User asked whether https://support.library.example/hours is official. Page only "
                "lists public library timings, reading-room rules, and contact email "
                "desk@library.example. No login form, no payment request, no urgency."
            ),
        },
        {
            "complaint_id": "SYN-2026-0009",
            "reported_at": "2026-12-09T15:30:00Z",
            "source": "NCRP_SYNTHETIC",
            "language": "mixed",
            "url": "hxxp://gov-subsidy-portal[.]example/register",
            "upi_id": "subsidyreg@okexample",
            "phone": "௯௦௦௦௦௦௦௧௦௯",
            "email": "",
            "telegram": "",
            "whatsapp": "",
            "social_handle": "",
            "amount_inr": "5000",
            "narrative": (
                "அரசு மானிய திட்டம் PM Subsidy கீழ் ௫௦,௦௦௦ ரூபாய் கிடைக்கும் என்று "
                "hxxp://gov-subsidy-portal[.]example/register link anupinanga. Registration fee "
                "Rs 5000 subsidyreg@okexample ku anupna udane approve nu sonnanga. Call: ௯௦௦௦௦௦௦௧௦௯."
            ),
        },
        {
            "complaint_id": "SYN-2026-0010",
            "reported_at": "2026-12-10T19:45:00Z",
            "source": "NCRP_SYNTHETIC",
            "language": "en",
            "url": "https://mystery-link.example/page",
            "upi_id": "",
            "phone": "",
            "email": "",
            "telegram": "",
            "whatsapp": "",
            "social_handle": "",
            "amount_inr": "",
            "narrative": (
                "Received a short forwarded link https://mystery-link.example/page from an unknown "
                "person. It felt suspicious so reporting for review; no payment was requested and "
                "no brand or message context was attached."
            ),
        },
    ]

    csv_path = FIXTURES_DIR / "ncrp_synthetic.csv"
    fieldnames = list(rows[0].keys())
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    ground_truth = {
        "SYN-2026-0001": {
            "language": "en",
            "fraud_type": "kyc_phishing",
            "website_type": "banking_portal",
            "claimed_brand": "DemoBank",
            "expected_indicators": {
                "url": ["https://demobank-kyc-update.example/verify"],
                "domain": ["demobank-kyc-update.example"],
                "upi_id": ["demokyc@okexample"],
                "phone": ["+919000000101"],
                "email": ["alert@demobank-kyc-update.example"],
                "telegram": ["@demobank_kyc_bot"],
            },
            "taxonomy_yes": [
                "requests_credentials",
                "requests_payment",
                "uses_urgency_or_threat",
                "impersonates_authority_or_bank",
                "off_platform_contact",
                "domain_brand_mismatch",
                "obfuscated_or_suspicious_links",
            ],
        },
        "SYN-2026-0002": {
            "language": "en",
            "fraud_type": "fake_loan_app",
            "website_type": "loan_app",
            "claimed_brand": None,
            "expected_indicators": {
                "url": ["http://fast-loan-approval.example/apply"],
                "domain": ["fast-loan-approval.example"],
                "upi_id": ["quickloanfee@ybl"],
                "phone": ["9000000102"],
                "email": ["hr-loans@fast-loan-approval.example"],
                "whatsapp": ["wa.me/919000000102"],
            },
            "taxonomy_yes": [
                "requests_payment",
                "unrealistic_returns_or_offers",
                "off_platform_contact",
                "obfuscated_or_suspicious_links",
            ],
        },
        "SYN-2026-0003": {
            "language": "en",
            "fraud_type": "investment_crypto_scam",
            "website_type": "investment_platform",
            "claimed_brand": "Amazon",
            "expected_indicators": {
                "url": ["https://crypto-double.example/join"],
                "domain": ["crypto-double.example", "arnazon-deals.example"],
                "upi_id": ["profitpool@okdemo"],
                "phone": ["+919000000103"],
                "telegram": ["t.me/double_profits_demo"],
                "social_handle": ["@double_profits_demo"],
            },
            "taxonomy_yes": [
                "requests_payment",
                "unrealistic_returns_or_offers",
                "off_platform_contact",
                "obfuscated_or_suspicious_links",
            ],
        },
        "SYN-2026-0004": {
            "language": "ta",
            "fraud_type": "utility_bill_scam",
            "website_type": "utility_billing",
            "claimed_brand": "TNEB",
            "expected_indicators": {
                "url": ["https://tneb-bill-pay.example/now"],
                "domain": ["tneb-bill-pay.example"],
                "upi_id": ["ebbillhelp@ybl"],
                "phone": ["9000000104"],
            },
            "taxonomy_yes": [
                "requests_payment",
                "uses_urgency_or_threat",
                "impersonates_authority_or_bank",
                "domain_brand_mismatch",
                "obfuscated_or_suspicious_links",
            ],
        },
        "SYN-2026-0005": {
            "language": "ta",
            "fraud_type": "job_task_scam",
            "website_type": "job_portal",
            "claimed_brand": None,
            "expected_indicators": {
                "upi_id": ["taskpay99@ibl"],
                "phone": ["+919000000105"],
                "telegram": ["@tn_task_income_demo"],
                "whatsapp": ["+919000000105"],
            },
            "taxonomy_yes": [
                "requests_payment",
                "unrealistic_returns_or_offers",
                "off_platform_contact",
            ],
        },
        "SYN-2026-0006": {
            "language": "mixed",
            "fraud_type": "courier_customs_scam",
            "website_type": "courier_tracking",
            "claimed_brand": "India Post",
            "expected_indicators": {
                "url": ["https://ind1apost-track.example/customs"],
                "domain": ["ind1apost-track.example"],
                "upi_id": ["customsclear@okaxis"],
                "phone": ["+919000000106"],
                "email": ["clearance@ind1apost-track.example"],
            },
            "taxonomy_yes": [
                "requests_payment",
                "uses_urgency_or_threat",
                "impersonates_authority_or_bank",
                "domain_brand_mismatch",
                "obfuscated_or_suspicious_links",
            ],
        },
        "SYN-2026-0007": {
            "language": "mixed",
            "fraud_type": "brand_reward_phishing",
            "website_type": "banking_portal",
            "claimed_brand": "DemoBank",
            "expected_indicators": {
                "url": ["https://demobank-rewards.example/claim"],
                "domain": ["demobank-rewards.example"],
                "upi_id": ["rewardsclaim@ybl"],
                "phone": ["9000000107"],
            },
            "taxonomy_yes": [
                "requests_credentials",
                "requests_payment",
                "uses_urgency_or_threat",
                "impersonates_authority_or_bank",
                "unrealistic_returns_or_offers",
                "domain_brand_mismatch",
                "obfuscated_or_suspicious_links",
            ],
        },
        "SYN-2026-0008": {
            "language": "en",
            "fraud_type": "benign_legitimate",
            "website_type": "informational_site",
            "claimed_brand": "Public Library",
            "expected_indicators": {
                "url": ["https://support.library.example/hours"],
                "domain": ["support.library.example"],
                "email": ["desk@library.example"],
            },
            "taxonomy_yes": ["benign_informational_context"],
        },
        "SYN-2026-0009": {
            "language": "mixed",
            "fraud_type": "government_scheme_scam",
            "website_type": "government_scheme",
            "claimed_brand": "PM Subsidy",
            "expected_indicators": {
                "url": ["http://gov-subsidy-portal.example/register"],
                "domain": ["gov-subsidy-portal.example"],
                "upi_id": ["subsidyreg@okexample"],
                "phone": ["9000000109"],
            },
            "taxonomy_yes": [
                "requests_payment",
                "impersonates_authority_or_bank",
                "unrealistic_returns_or_offers",
                "obfuscated_or_suspicious_links",
            ],
        },
        "SYN-2026-0010": {
            "language": "en",
            "fraud_type": "Suspicious - category undetermined",
            "website_type": "undetermined",
            "claimed_brand": None,
            "expected_indicators": {
                "url": ["https://mystery-link.example/page"],
                "domain": ["mystery-link.example"],
            },
            "taxonomy_yes": [],
        },
    }

    (FIXTURES_DIR / "ncrp_ground_truth.json").write_text(
        json.dumps(ground_truth, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def _render_snapshot_png(
    out_path: Path,
    size: Tuple[int, int],
    bg: Tuple[int, int, int],
    header_color: Tuple[int, int, int],
    title: str,
    lines: list[str],
    draw_form: bool = False,
    draw_payment: bool = False,
) -> None:
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    w, h = size
    draw.rectangle([0, 0, w, 72], fill=header_color)
    draw.text((24, 22), title, fill=(255, 255, 255), font=_load_font(26))
    y = 100
    body_font = _load_font(18)
    for line in lines:
        draw.text((24, y), line, fill=(30, 41, 59), font=body_font)
        y += 32
    if draw_form:
        y += 16
        draw.rectangle([24, y, w - 24, y + 180], fill=(255, 255, 255), outline=(220, 38, 38), width=3)
        draw.text((40, y + 16), "Account / KYC Verification Form", fill=(185, 28, 28), font=_load_font(20))
        draw.rectangle([40, y + 56, w - 40, y + 92], outline=(100, 116, 139), width=2)
        draw.text((48, y + 64), "Enter Customer ID / Password / OTP", fill=(100, 116, 139), font=_load_font(16))
        draw.rectangle([40, y + 108, w - 40, y + 150], fill=(220, 38, 38))
        draw.text((48, y + 118), "SUBMIT NOW", fill=(255, 255, 255), font=_load_font(18))
        y += 200
    if draw_payment:
        draw.rectangle([24, y + 10, w - 24, y + 150], fill=(254, 243, 199), outline=(217, 119, 6), width=3)
        draw.text((40, y + 26), "PAY RS 2,500 VIA UPI QR", fill=(146, 64, 14), font=_load_font(20))
        draw.text((40, y + 64), "upi://pay?pa=acct9912@ybl&pn=Personal", fill=(120, 53, 15), font=_load_font(16))
        draw.rectangle([40, y + 96, 220, y + 132], fill=(217, 119, 6))
        draw.text((54, y + 104), "PAY NOW", fill=(255, 255, 255), font=_load_font(16))
    img.save(out_path)


def generate_snapshots() -> None:
    SNAP_DIR.mkdir(parents=True, exist_ok=True)

    # Pair 1: Cloaked site (benign desktop vs credential/UPI mobile after redirect)
    cloaked_desktop_html = """<!doctype html>
<html lang="en"><head><title>Promo Offer Guide</title></head>
<body>
  <header><h1>Weekly Tech Blog</h1></header>
  <main>
    <p>Welcome to our general technology tips blog. Read articles on home Wi-Fi security and budgeting apps.</p>
    <p>No sign-in or payments are collected on this page.</p>
  </main>
  <footer>Contact: editor@promo-offer.example</footer>
</body></html>"""

    cloaked_mobile_html = """<!doctype html>
<html lang="en"><head><title>DemoBank Urgent KYC Verify</title></head>
<body>
  <header><h1>DemoBank KYC Update Required</h1></header>
  <main>
    <p>Your account will be suspended in 2 hours. Complete KYC and pay Rs 2500 verification fee.</p>
    <form action="https://secure-pay-verify.example/collect" method="post">
      <input type="text" name="customer_id" placeholder="Customer ID" />
      <input type="password" name="password" placeholder="Password" />
      <input type="text" name="otp" placeholder="OTP" />
      <button type="submit">Verify Account</button>
    </form>
    <a href="upi://pay?pa=acct9912@ybl&pn=Personal%20Acct&am=2500">Pay via UPI</a>
  </main>
</body></html>"""

    (SNAP_DIR / "cloaked_desktop.html").write_text(cloaked_desktop_html, encoding="utf-8")
    (SNAP_DIR / "cloaked_mobile.html").write_text(cloaked_mobile_html, encoding="utf-8")

    _render_snapshot_png(
        SNAP_DIR / "cloaked_desktop.png",
        (1280, 720),
        (248, 250, 252),
        (30, 64, 175),
        "Weekly Tech Blog - Home",
        [
            "General technology tips and reading guides.",
            "Article 1: Home Wi-Fi router basics.",
            "Article 2: Managing monthly phone data.",
            "No login or payments required.",
        ],
        draw_form=False,
        draw_payment=False,
    )
    _render_snapshot_png(
        SNAP_DIR / "cloaked_mobile.png",
        (390, 844),
        (255, 255, 255),
        (185, 28, 28),
        "DemoBank KYC Alert",
        [
            "URGENT: Account blocked in 2 hrs!",
            "Verify KYC and pay fee below.",
        ],
        draw_form=True,
        draw_payment=True,
    )

    cloaked_desktop_meta = {
        "url": "https://promo-offer.example/",
        "final_url": "https://promo-offer.example/",
        "redirect_chain": ["https://promo-offer.example/"],
        "user_agent": "desktop",
        "status_code": 200,
        "html": cloaked_desktop_html,
        "visible_text": "Weekly Tech Blog Welcome to our general technology tips blog. Read articles on home Wi-Fi security and budgeting apps. No sign-in or payments are collected on this page.",
        "forms": [],
        "payment_elements": [],
        "screenshot_path": "data/fixtures/snapshots/cloaked_desktop.png",
        "headers": {"content-type": "text/html"},
    }
    cloaked_mobile_meta = {
        "url": "https://promo-offer.example/",
        "final_url": "https://secure-pay-verify.example/kyc",
        "redirect_chain": [
            "https://promo-offer.example/",
            "https://trk-hop.example/m",
            "https://secure-pay-verify.example/kyc",
        ],
        "user_agent": "mobile",
        "status_code": 200,
        "html": cloaked_mobile_html,
        "visible_text": "DemoBank KYC Update Required Your account will be suspended in 2 hours. Complete KYC and pay Rs 2500 verification fee. Verify Account Pay via UPI",
        "forms": [
            {
                "action": "https://secure-pay-verify.example/collect",
                "method": "post",
                "inputs": [
                    {"name": "customer_id", "type": "text"},
                    {"name": "password", "type": "password"},
                    {"name": "otp", "type": "text"},
                ],
            }
        ],
        "payment_elements": ["upi://pay?pa=acct9912@ybl&pn=Personal%20Acct&am=2500"],
        "screenshot_path": "data/fixtures/snapshots/cloaked_mobile.png",
        "headers": {"content-type": "text/html"},
    }
    (SNAP_DIR / "cloaked_desktop.json").write_text(json.dumps(cloaked_desktop_meta, indent=2), encoding="utf-8")
    (SNAP_DIR / "cloaked_mobile.json").write_text(json.dumps(cloaked_mobile_meta, indent=2), encoding="utf-8")

    # Pair 2: Benign responsive site (layout differs, content/forms/redirects match)
    benign_desktop_html = """<!doctype html>
<html lang="en"><head><title>City Public Library</title></head>
<body>
  <nav class="desktop-sidebar"><a href="/catalog">Catalog</a> | <a href="/hours">Hours</a> | <a href="/events">Events</a></nav>
  <main class="three-column">
    <h1>City Public Library</h1>
    <p>Open Monday to Saturday from 9 AM to 7 PM. Free Wi-Fi and study tables available on all floors.</p>
    <p>Browse our synthetic demo catalog or join weekend reading clubs.</p>
  </main>
  <footer>desk@library.example</footer>
</body></html>"""

    benign_mobile_html = """<!doctype html>
<html lang="en"><head><title>City Public Library</title></head>
<body>
  <header class="mobile-bar"><button aria-label="menu">Menu</button><span>City Public Library</span></header>
  <main class="single-column-stack">
    <h1>City Public Library</h1>
    <p>Open Monday to Saturday from 9 AM to 7 PM. Free Wi-Fi and study tables available on all floors.</p>
    <p>Browse our synthetic demo catalog or join weekend reading clubs.</p>
    <nav class="drawer"><a href="/catalog">Catalog</a><a href="/hours">Hours</a><a href="/events">Events</a></nav>
  </main>
  <footer>desk@library.example</footer>
</body></html>"""

    (SNAP_DIR / "benign_responsive_desktop.html").write_text(benign_desktop_html, encoding="utf-8")
    (SNAP_DIR / "benign_responsive_mobile.html").write_text(benign_mobile_html, encoding="utf-8")

    _render_snapshot_png(
        SNAP_DIR / "benign_responsive_desktop.png",
        (1280, 720),
        (241, 245, 249),
        (15, 118, 110),
        "City Public Library  |  Catalog  |  Hours  |  Events",
        [
            "Open Monday to Saturday, 9 AM to 7 PM.",
            "Free Wi-Fi and study tables available on all floors.",
            "Browse our synthetic demo catalog or join weekend reading clubs.",
        ],
    )
    _render_snapshot_png(
        SNAP_DIR / "benign_responsive_mobile.png",
        (390, 844),
        (241, 245, 249),
        (15, 118, 110),
        "[=] City Public Library",
        [
            "Open Monday to Saturday,",
            "9 AM to 7 PM.",
            "Free Wi-Fi & study tables",
            "on all floors.",
            "Browse demo catalog or",
            "join weekend reading clubs.",
        ],
    )

    benign_desktop_meta = {
        "url": "https://library.example/",
        "final_url": "https://library.example/",
        "redirect_chain": ["https://library.example/"],
        "user_agent": "desktop",
        "status_code": 200,
        "html": benign_desktop_html,
        "visible_text": "Catalog Hours Events City Public Library Open Monday to Saturday from 9 AM to 7 PM. Free Wi-Fi and study tables available on all floors. Browse our synthetic demo catalog or join weekend reading clubs.",
        "forms": [],
        "payment_elements": [],
        "screenshot_path": "data/fixtures/snapshots/benign_responsive_desktop.png",
        "headers": {"content-type": "text/html"},
    }
    benign_mobile_meta = {
        "url": "https://library.example/",
        "final_url": "https://library.example/",
        "redirect_chain": ["https://library.example/"],
        "user_agent": "mobile",
        "status_code": 200,
        "html": benign_mobile_html,
        "visible_text": "Menu City Public Library Open Monday to Saturday from 9 AM to 7 PM. Free Wi-Fi and study tables available on all floors. Browse our synthetic demo catalog or join weekend reading clubs. Catalog Hours Events",
        "forms": [],
        "payment_elements": [],
        "screenshot_path": "data/fixtures/snapshots/benign_responsive_mobile.png",
        "headers": {"content-type": "text/html"},
    }
    (SNAP_DIR / "benign_responsive_desktop.json").write_text(json.dumps(benign_desktop_meta, indent=2), encoding="utf-8")
    (SNAP_DIR / "benign_responsive_mobile.json").write_text(json.dumps(benign_mobile_meta, indent=2), encoding="utf-8")


def _make_qr_png(payload: str, out_path: Path, scale: int = 8, border: int = 4) -> None:
    qr = segno.make(payload, error="m")
    qr.save(str(out_path), scale=scale, border=border, kind="png")


def generate_qrs() -> None:
    QR_DIR.mkdir(parents=True, exist_ok=True)
    p_match = "upi://pay?pa=demo-store@okexample&pn=TamilNadu%20Demo%20Mart&am=499.00&cu=INR"
    p_mismatch = "upi://pay?pa=acct9912@ybl&pn=Ravi%20Kumar%20Personal&am=15000.00&cu=INR"
    p_non_upi = "https://library.example/catalog?item=42"
    p_lowq = "upi://pay?pa=helpdesk-pay@okdemo&pn=DemoBank%20Help&am=2500.00&cu=INR"

    _make_qr_png(p_match, QR_DIR / "qr_upi_match.png", scale=8, border=4)
    _make_qr_png(p_mismatch, QR_DIR / "qr_upi_mismatch.png", scale=8, border=4)
    _make_qr_png(p_non_upi, QR_DIR / "qr_non_upi.png", scale=8, border=4)

    # Low-quality, slightly rotated, noisy, lower-contrast QR
    tmp_path = QR_DIR / "_tmp_qr_lowq.png"
    _make_qr_png(p_lowq, tmp_path, scale=6, border=2)
    img = Image.open(tmp_path).convert("RGB")
    tmp_path.unlink()
    canvas = Image.new("RGB", (img.width + 120, img.height + 120), (235, 235, 230))
    canvas.paste(img, (60, 60))
    rotated = canvas.rotate(17, expand=True, fillcolor=(230, 230, 224))
    blurred = rotated.filter(ImageFilter.GaussianBlur(radius=0.8))
    arr = np.array(blurred, dtype=np.float32)
    rng = np.random.default_rng(42)
    noise = rng.normal(0, 12, size=arr.shape)
    arr = np.clip(arr * 0.85 + 28 + noise, 0, 255).astype(np.uint8)
    Image.fromarray(arr).save(QR_DIR / "qr_low_quality_rotated.png")

    qr_gt = {
        "qr_upi_match.png": {
            "raw_payload": p_match,
            "is_upi": True,
            "pa": "demo-store@okexample",
            "pn": "TamilNadu Demo Mart",
            "am": "499.00",
            "claimed_brand": "Tamil Nadu Demo Mart",
            "expected_mismatch": False,
        },
        "qr_upi_mismatch.png": {
            "raw_payload": p_mismatch,
            "is_upi": True,
            "pa": "acct9912@ybl",
            "pn": "Ravi Kumar Personal",
            "am": "15000.00",
            "claimed_brand": "DemoBank Official",
            "expected_mismatch": True,
        },
        "qr_non_upi.png": {
            "raw_payload": p_non_upi,
            "is_upi": False,
            "pa": None,
            "pn": None,
            "am": None,
            "claimed_brand": "City Public Library",
            "expected_mismatch": None,
        },
        "qr_low_quality_rotated.png": {
            "raw_payload": p_lowq,
            "is_upi": True,
            "pa": "helpdesk-pay@okdemo",
            "pn": "DemoBank Help",
            "am": "2500.00",
            "claimed_brand": "DemoBank",
            "expected_mismatch": False,
        },
    }
    (FIXTURES_DIR / "qr_ground_truth.json").write_text(
        json.dumps(qr_gt, indent=2), encoding="utf-8"
    )


def generate_feedback_seed() -> None:
    examples = [
        {
            "example_id": "FB-001",
            "target_id": "demobank-old-kyc.example",
            "decision": "verified_fraud",
            "label_text": "Confirmed Fraud",
            "narrative": "DemoBank KYC block threat asking OTP and Rs 25000 to demokyc@okexample.",
            "claimed_brand": "DemoBank",
            "favicon_hash": "123456789",
            "upi_ids": ["demokyc@okexample"],
            "domains": ["demobank-old-kyc.example"],
            "fraud_type": "kyc_phishing",
            "analyst_notes": "Confirmed impersonation via officer review.",
        },
        {
            "example_id": "FB-002",
            "target_id": "library.example",
            "decision": "false_positive",
            "label_text": "False Positive",
            "narrative": "Public library timings page with no forms or payment requests.",
            "claimed_brand": "City Public Library",
            "favicon_hash": "-987654321",
            "upi_ids": [],
            "domains": ["library.example"],
            "fraud_type": "benign_legitimate",
            "analyst_notes": "Verified official civic site.",
        },
        {
            "example_id": "FB-003",
            "target_id": "tneb-disconnect.example",
            "decision": "verified_fraud",
            "label_text": "Confirmed Fraud",
            "narrative": "Tamil EB disconnection threat requesting urgent UPI transfer to ebbillhelp@ybl.",
            "claimed_brand": "TNEB",
            "favicon_hash": "555123456",
            "upi_ids": ["ebbillhelp@ybl"],
            "domains": ["tneb-disconnect.example"],
            "fraud_type": "utility_bill_scam",
            "analyst_notes": "Confirmed utility impersonation pattern.",
        },
    ]
    (FIXTURES_DIR / "feedback_seed.json").write_text(
        json.dumps(examples, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def generate_ocr_tamil_fixture() -> None:
    text_en = "DemoBank KYC Alert: Pay to demokyc@okexample"
    text_ta = "பணம் ௧௮௫௦௦ UPI ebbillhelp@ybl"
    img = Image.new("RGB", (900, 220), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((24, 30), text_en, fill=(15, 23, 42), font=_load_font(28, tamil=False))
    draw.text((24, 110), text_ta, fill=(15, 23, 42), font=_load_font(28, tamil=True))
    out = FIXTURES_DIR / "ocr_sample_eng_tam.png"
    img.save(out)
    (FIXTURES_DIR / "ocr_ground_truth.json").write_text(
        json.dumps({"ocr_sample_eng_tam.png": f"{text_en}\n{text_ta}"}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def main() -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    generate_ncrp_csv_and_ground_truth()
    generate_snapshots()
    generate_qrs()
    generate_feedback_seed()
    generate_ocr_tamil_fixture()
    print(f"Generated synthetic fixtures under {FIXTURES_DIR}")


if __name__ == "__main__":
    main()
