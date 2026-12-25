"""Builds the M7 evaluation cases: a typed hospital bill and discharge summary (PDF) per claim, and evals/datasets/m7.json.

The claims are synthetic. They reuse policy numbers and member names from the claims pack, so the Starr core returns
a real member record (plan, cover start). Expected answers are worked out by hand from the M7 brief and the policy
wording, not from the rules engine: the arithmetic is in each case's "working" line.

    backend/.venv/bin/python evals/datasets/m7/generate.py
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
FONT = "/System/Library/Fonts/Supplemental/Arial.ttf"
BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
W, H = 1240, 1754                     # A4 at 150 dpi

CASES = [
    {
        "claim_id": "M7-01", "policy_number": "STH2401443", "patient": "Naveen Das", "network": True,
        "hospital": "Sunrise Multispeciality Hospital, Pune", "bill_no": "SMH/27/00412",
        "admission": "04/03/2027", "discharge": "04/03/2027", "admission_type": "Day Care",
        "diagnosis": "Carcinoma left breast", "procedure": "Chemotherapy, cycle 3 (day care)",
        "room": "Day care room charges 1 day @ Rs 9,000",
        "lines": [("Day care room charges", 1, 9000), ("Nursing charges", 1, 2000), ("Doctor visit charges", 1, 3000),
                  ("Chemotherapy drugs", 1, 40000), ("Diagnostics", 1, 4000), ("Consumables", 1, 1500),
                  ("Admission kit", 1, 600), ("Documentation charges", 1, 400)],
        "expected": {"decision": "approve", "payable_amount": 59500, "policy_clauses": ["5.1"], "claim_type": "daycare"},
        "working": "Family, day-care (discharge says Day Care), network. 60,500 billed - 1,000 non-payable (5.1) = 59,500. "
                   "No room cap or proportionate deduction for day-care; no co-pay. 1.65% deducted -> approve.",
    },
    {
        "claim_id": "M7-02", "policy_number": "STH2400962", "patient": "Geeta Saxena", "network": False,
        "hospital": "Lakeview General Hospital, Bhopal", "bill_no": "LGH-2027-1187",
        "admission": "12/01/2027", "discharge": "16/01/2027", "admission_type": "Emergency",
        "diagnosis": "Lower respiratory tract infection", "procedure": None,
        "room": "Semi-private room 4 days @ Rs 4,000",
        "lines": [("Room rent", 4, 4000), ("Nursing charges", 4, 1000), ("Doctor visit charges", 4, 1500),
                  ("Pharmacy", 1, 14000), ("Diagnostics", 1, 8000), ("Consumables", 1, 2000), ("Toiletries", 1, 500)],
        "expected": {"decision": "partial", "payable_amount": 35000, "policy_clauses": ["5.1", "6.1", "6.2"],
                     "claim_type": "inpatient"},
        "working": "Senior, inpatient, non-network: the brief's example. 50,500 - 500 toiletries (5.1) = 50,000. "
                   "Co-pay 20% (6.1) + 15% (6.2) = 35%, capped at 30% -> 15,000. Pays 35,000.",
    },
    {
        "claim_id": "M7-03", "policy_number": "STH2401443", "patient": "Naveen Das", "network": False,
        "hospital": "Green Valley Hospital, Nashik", "bill_no": "GVH/IP/27/0093",
        "admission": "08/02/2027", "discharge": "11/02/2027", "admission_type": "Planned",
        "diagnosis": "Acute pyelonephritis", "procedure": None,
        "room": "Private room 3 days @ Rs 5,000",
        "lines": [("Room rent", 3, 5000), ("Nursing charges", 3, 1000), ("Doctor visit charges", 3, 1500),
                  ("Pharmacy", 1, 9000), ("Diagnostics", 1, 6000), ("Consumables", 1, 2500)],
        "expected": {"decision": "partial", "payable_amount": 34000, "policy_clauses": ["6.2"], "claim_type": "inpatient"},
        "working": "Family, inpatient, non-network. 40,000 billed, room 5,000/day within 6,000. "
                   "Non-network co-pay 15% (6.2) = 6,000. Pays 34,000.",
    },
    {
        "claim_id": "M7-04", "policy_number": "STH2400814", "patient": "Lalitha Joshi", "network": False,
        "hospital": "Riverside Kidney Care Centre, Indore", "bill_no": "RKC-DC-27-2210",
        "admission": "19/01/2027", "discharge": "19/01/2027", "admission_type": "Day Care",
        "diagnosis": "Chronic kidney disease stage 5", "procedure": "Haemodialysis (day care)",
        "room": "Day care bed 1 day @ Rs 7,000",
        "lines": [("Day care bed charges", 1, 7000), ("Nursing charges", 1, 1500), ("Doctor visit charges", 1, 2500),
                  ("Dialysis procedure charges", 1, 12000), ("Consumables", 1, 2000), ("Pharmacy", 1, 3000),
                  ("Gloves", 1, 300)],
        "expected": {"decision": "partial", "payable_amount": 19600, "policy_clauses": ["5.1", "6.1", "6.2"],
                     "claim_type": "daycare"},
        "working": "Senior, day-care AND non-network. 28,300 - 300 gloves (5.1) = 28,000; no room cap for day-care. "
                   "Co-pay 20% + 15% capped at 30% = 8,400. Pays 19,600.",
    },
    {
        "claim_id": "M7-05", "policy_number": "STH2401702", "patient": "Naveen Joshi", "network": False,
        "hospital": "Clearsight Eye Hospital, Jaipur", "bill_no": "CEH/27/3381",
        "admission": "02/02/2027", "discharge": "02/02/2027", "admission_type": "Day Care",
        "diagnosis": "Senile cataract right eye", "procedure": "Phacoemulsification with IOL, right eye",
        "room": "Day care ward 1 day @ Rs 6,000",
        "lines": [("Day care room charges", 1, 6000), ("Surgeon fee", 1, 20000), ("OT charges", 1, 6000),
                  ("IOL lens implant", 1, 9000), ("Pharmacy", 1, 2500), ("Consumables", 1, 1500), ("Admission kit", 1, 500)],
        "expected": {"decision": "partial", "payable_amount": 21000, "policy_clauses": ["4.3", "5.1", "6.1", "6.2"],
                     "claim_type": "daycare"},
        "working": "Senior cataract, day-care AND non-network. 45,500 - 500 admission kit (5.1) = 45,000; cataract "
                   "sub-limit 30,000 per eye (4.3); co-pay 20% + 15% capped at 30% = 9,000. Pays 21,000.",
    },
    {
        "claim_id": "M7-06", "policy_number": "STH2400555", "patient": "Arvind Chauhan", "network": True,
        "hospital": "Sunrise Multispeciality Hospital, Pune", "bill_no": "SMH/27/00988",
        "admission": "10/02/2027", "discharge": "10/02/2027", "admission_type": None,
        "diagnosis": "Chronic tonsillitis", "procedure": "Tonsillectomy",
        "room": "Short-stay bed 1 day @ Rs 8,000",
        "lines": [("Short stay bed charges", 1, 8000), ("Surgeon fee", 1, 15000), ("Anaesthetist fee", 1, 5000),
                  ("OT charges", 1, 7000), ("Pharmacy", 1, 3000), ("Consumables", 1, 1000), ("Documentation charges", 1, 300)],
        "expected": {"decision": "partial", "payable_amount": 31200, "policy_clauses": ["5.1", "6.1"], "claim_type": "daycare"},
        "working": "Senior, day-care by date only (admitted and discharged the same day, no day-care wording), network. "
                   "39,300 - 300 documentation (5.1) = 39,000; no room cap; co-pay 20% (6.1) = 7,800. Pays 31,200.",
    },
    {
        "claim_id": "M7-07", "policy_number": "STH2400555", "patient": "Arvind Chauhan", "network": False,
        "hospital": "Lakeview General Hospital, Bhopal", "bill_no": "LGH-2026-9934",
        "admission": "30/12/2026", "discharge": "03/01/2027", "admission_type": "Emergency",
        "diagnosis": "Community acquired pneumonia", "procedure": None,
        "room": "Semi-private room 4 days @ Rs 4,000",
        "lines": [("Room rent", 4, 4000), ("Nursing charges", 4, 1000), ("Doctor visit charges", 4, 1500),
                  ("Pharmacy", 1, 14000), ("Diagnostics", 1, 8000), ("Consumables", 1, 2000), ("Toiletries", 1, 500)],
        "expected": {"decision": "partial", "payable_amount": 40000, "policy_clauses": ["5.1", "6.1"], "claim_type": "inpatient"},
        "working": "Cut-off control: admitted 30 Dec 2026, so today's rules apply although discharged in 2027 and "
                   "non-network. 50,500 - 500 (5.1) = 50,000; co-pay 20% (6.1) only = 10,000. Pays 40,000.",
    },
]


def font(size, bold=False):
    return ImageFont.truetype(BOLD if bold else FONT, size)


def header(d, c, title):
    d.text((80, 70), c["hospital"].split(",")[0], font=font(40, True), fill="black")
    d.text((80, 122), c["hospital"].split(",")[1].strip() + " · NABH accredited · Ph 0000-000000", font=font(22), fill="#333")
    d.line((80, 165, W - 80, 165), fill="black", width=3)
    d.text((80, 185), title, font=font(32, True), fill="black")


def rupees(v):
    return f"{v:,.2f}"


def bill(c, out: Path):
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    header(d, c, "FINAL BILL")
    y = 245
    total = sum(q * r for _, q, r in c["lines"])
    meta = [("Bill No", c["bill_no"]), ("Bill Date", c["discharge"]), ("Patient Name", c["patient"]),
            ("Policy No", c["policy_number"]), ("Date of Admission", c["admission"]), ("Date of Discharge", c["discharge"])]
    if c["admission_type"]:
        meta.append(("Admission Type", c["admission_type"]))
    meta.append(("Room", c["room"]))
    for k, v in meta:
        d.text((80, y), f"{k}:", font=font(24, True), fill="black")
        d.text((380, y), v, font=font(24), fill="black")
        y += 38
    y += 20
    cols = (80, 160, 720, 840, 1010)
    d.line((80, y, W - 80, y), fill="black", width=2)
    for x, t in zip(cols, ("S.No", "Particulars", "Qty", "Rate", "Amount (Rs)")):
        d.text((x, y + 10), t, font=font(23, True), fill="black")
    y += 50
    d.line((80, y, W - 80, y), fill="black", width=1)
    for i, (desc, q, r) in enumerate(c["lines"], 1):
        y += 12
        for x, t in zip(cols, (str(i), desc, str(q), rupees(r), rupees(q * r))):
            d.text((x, y), t, font=font(23), fill="black")
        y += 34
    y += 10
    d.line((80, y, W - 80, y), fill="black", width=2)
    d.text((720, y + 15), "TOTAL", font=font(26, True), fill="black")
    d.text((1010, y + 15), rupees(total), font=font(26, True), fill="black")
    d.text((80, y + 110), "This is a computer generated bill. Authorised signatory: Billing Department", font=font(20), fill="#444")
    img.save(out, "PDF", resolution=150)
    return total


def discharge(c, out: Path):
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    header(d, c, "DISCHARGE SUMMARY")
    y = 245
    rows = [("Patient Name", c["patient"]), ("Policy No", c["policy_number"]), ("IP / DC No", c["bill_no"].replace("/", "-")),
            ("Date of Admission", c["admission"]), ("Date of Discharge", c["discharge"])]
    if c["admission_type"]:
        rows.append(("Type of Admission", c["admission_type"]))
    rows += [("Final Diagnosis", c["diagnosis"])]
    if c["procedure"]:
        rows.append(("Procedure Done", c["procedure"]))
    for k, v in rows:
        d.text((80, y), f"{k}:", font=font(25, True), fill="black")
        d.text((420, y), v, font=font(25), fill="black")
        y += 44
    y += 30
    d.text((80, y), "Course in hospital:", font=font(25, True), fill="black")
    course = ("Patient was admitted, evaluated and treated as per protocol. Procedure was uneventful."
              if c["procedure"] else "Patient was admitted, treated with IV antibiotics and supportive care, and improved.")
    d.text((80, y + 40), course, font=font(23), fill="black")
    d.text((80, y + 80), "Condition at discharge: stable. Advised review after 7 days.", font=font(23), fill="black")
    d.text((80, y + 200), "Dr. A. Mehta, MD (Consultant)", font=font(23, True), fill="black")
    img.save(out, "PDF", resolution=150)


def main():
    cases = []
    for c in CASES:
        folder = HERE / c["claim_id"]
        folder.mkdir(exist_ok=True)
        total = bill(c, folder / "bill.pdf")
        discharge(c, folder / "discharge.pdf")
        exp = {**c["expected"], "fraud_flags": [], "reason": c["working"],
               "fields": {"patient_name": c["patient"], "admission_date": iso(c["admission"]),
                          "discharge_date": iso(c["discharge"]), "diagnosis": c["diagnosis"], "total_billed": total}}
        cases.append({"claim_id": c["claim_id"], "policy_number": c["policy_number"], "network": c["network"],
                      "files": [f"m7/{c['claim_id']}/discharge.pdf", f"m7/{c['claim_id']}/bill.pdf"], "expected": exp})
    out = {"description": "Change request M7: day-care, non-network and both, plus a 1 Jan 2027 cut-off control (7 cases)",
           "cases": cases}
    (HERE.parent / "m7.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"wrote {len(cases)} cases")


def iso(dmy: str) -> str:
    d, m, y = dmy.split("/")
    return f"{y}-{m}-{d}"


if __name__ == "__main__":
    main()
