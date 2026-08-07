"""Build evaluation datasets modelled on real public data schemas.

These are RECONSTRUCTIONS, not downloads -- this machine has no network. Each follows the column
structure of a real published source and carries the formatting hazards those sources actually
carry: byte-order marks written by Excel, CP1252 punctuation, currency symbols, dd/mm/yyyy dates,
commas inside quoted addresses, notes containing newlines, and trailing blank lines.

Every file records its own ground truth (expected data rows and columns) so the harness can prove
nothing was lost or invented rather than assuming it.
"""

# ruff: noqa: E501  - the long literals and odd characters are the fixtures
from __future__ import annotations

import json
import sys
from pathlib import Path

from openpyxl import Workbook

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
truth: dict[str, dict[str, object]] = {}


def csv_file(
    name: str,
    header: str,
    rows: list[str],
    *,
    encoding: str = "utf-8",
    bom: bool = False,
    eol: str = "\n",
    trailing: str = "",
) -> None:
    body = eol.join([header, *rows]) + eol + trailing
    data = body.encode(encoding)
    if bom:
        data = b"\xef\xbb\xbf" + data
    (OUT / name).write_bytes(data)
    truth[name] = {
        "rows": len(rows),
        "cols": len(header.split(",")),
        "encoding": encoding,
        "note": "",
    }
    print(f"  {name:38} {len(rows):>5} rows x {len(header.split(',')):>2} cols  {encoding}")


def xlsx_file(name: str, header: list[str], rows: list[list[object]]) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(header)
    for row in rows:
        ws.append(row)
    wb.save(OUT / name)
    truth[name] = {"rows": len(rows), "cols": len(header), "encoding": "xlsx", "note": ""}
    print(f"  {name:38} {len(rows):>5} rows x {len(header):>2} cols  xlsx")


# -- 1. HR: staff list, Workday-style ------------------------------------------------------------
csv_file(
    "01_hr_workday_staff.csv",
    "Employee ID,First Name,Last Name,Work Email,Hire Date,Department,Job Title,Location,Manager",
    [
        "E00412,Amara,Okonkwo,amara.okonkwo@example.org,2019-03-14,Engineering,Senior Engineer,Leeds,E00101",
        "E00413,Séverine,Dubois,severine.dubois@example.org,2021-11-02,Finance,Analyst,Paris,E00108",
        "E00414,Liam,O'Connor,liam.oconnor@example.org,2018-07-30,Engineering,Principal Engineer,Dublin,E00101",
        "E00415,Wei,Zhang,wei.zhang@example.org,2022-01-17,Research,Data Scientist,Manchester,E00120",
        "E00416,Priya,Raghunathan,priya.r@example.org,2020-09-08,Engineering,Engineer,Bengaluru,E00101",
    ],
)

# -- 2. HR: payroll, CP1252 from Excel, £ amounts, dd/mm/yyyy -----------------------------------
csv_file(
    "02_hr_payroll_cp1252.csv",
    "Payroll Ref,Name,NI Number,Pay Period,Gross Pay,Tax,Net Pay",
    [
        'PR-0001,A. Okonkwo,QQ123456C,05/04/2026,"£3,450.00","£690.00","£2,760.00"',
        'PR-0002,S. Dubois,QQ234567D,05/04/2026,"£2,980.50","£596.10","£2,384.40"',
        'PR-0003,L. O\'Connor,QQ345678A,05/04/2026,"£4,120.00","£824.00","£3,296.00"',
    ],
    encoding="cp1252",
)

# -- 3. CRM: HubSpot-style contact export, BOM, embedded commas ----------------------------------
csv_file(
    "03_crm_hubspot_contacts.csv",
    "Record ID,First Name,Last Name,Email,Phone Number,Company Name,Street Address,City,Postal Code,Lifecycle Stage",
    [
        '5011,John,Smith,john.smith@acme.example,+44 20 7946 0958,Acme Ltd,"12 High Street, Unit 4",London,EC1A 1BB,Customer',
        '5012,Fatima,Al-Rashid,f.alrashid@globex.example,+971 4 123 4567,Globex FZE,"Office 21, Building 3",Dubai,00000,Lead',
        '5013,Hans,Müller,hans.mueller@initech.example,+49 30 12345678,Initech GmbH,"Hauptstraße 7",Berlin,10115,Opportunity',
        '5014,Yuki,Tanaka,yuki.tanaka@umbrella.example,+81 3 1234 5678,Umbrella KK,"2-4-1 Shibuya",Tokyo,150-0002,Customer',
    ],
    bom=True,
)

# -- 4. Accounting: invoice ledger, European decimals, accounting negatives ----------------------
csv_file(
    "04_accounting_ledger.csv",
    "Invoice No,Customer,Issue Date,Due Date,Net,VAT,Gross,Currency,Status",
    [
        'INV-2026-0001,Acme Ltd,2026-01-05,2026-02-04,"1,000.00",200.00,"1,200.00",GBP,Paid',
        'INV-2026-0002,Globex FZE,2026-01-12,2026-02-11,"2.500,00","500,00","3.000,00",EUR,Outstanding',
        "INV-2026-0003,Initech GmbH,2026-02-01,2026-03-03,(750.00),(150.00),(900.00),EUR,Credit Note",
        'INV-2026-0004,Umbrella KK,2026-02-14,2026-03-16,"3,200,000",0,"3,200,000",JPY,Paid',
    ],
)

# -- 5. Government: spend over £25k, the classic transparency publication ------------------------
csv_file(
    "05_gov_spend_over_25k.csv",
    "Department Family,Entity,Date,Expense Type,Supplier,Transaction Number,Amount",
    [
        'Cabinet Office,Government Digital Service,31/01/2026,IT Services,"Acme Consulting Ltd",GDS0012345,"£48,750.00"',
        'Cabinet Office,Government Digital Service,15/02/2026,Professional Fees,"Globex Advisory LLP",GDS0012346,"£126,400.00"',
        'Department for Education,Standards Agency,28/02/2026,Estates,"Initech Facilities",DFE0098765,"£31,200.50"',
        'Ministry of Justice,HM Courts Service,02/03/2026,Travel,"Umbrella Travel Ltd",MOJ0054321,"£27,015.00"',
    ],
)

# -- 6. Healthcare: appointment register, NHS-number style, mixed date formats -------------------
csv_file(
    "06_healthcare_appointments.csv",
    "Appointment ID,NHS Number,Patient Surname,Date of Birth,Appointment Date,Clinic,Status",
    [
        "APP-100001,943 476 5919,Okonkwo,1985-06-12,2026-04-01,Cardiology,Attended",
        "APP-100002,943 476 5920,Dubois,1979-11-30,2026-04-01,Dermatology,Did Not Attend",
        "APP-100003,943 476 5921,O'Connor,1992-02-29,2026-04-02,Orthopaedics,Attended",
        "APP-100004,943 476 5922,Zhang,2001-08-05,2026-04-02,Cardiology,Cancelled",
        "APP-100005,943 476 5923,Raghunathan,1968-01-19,2026-04-03,Endocrinology,Attended",
    ],
)

# -- 7. eCommerce: Shopify product export, multi-line body, tags --------------------------------
csv_file(
    "07_ecommerce_shopify_products.csv",
    "Handle,Title,Body (HTML),Vendor,Type,Tags,Published,Variant SKU,Variant Price,Variant Inventory Qty",
    [
        'ceramic-mug,Ceramic Mug,"<p>Stoneware mug.\nDishwasher safe.</p>",Acme,Drinkware,"kitchen,gift",TRUE,MUG-001,12.99,340',
        'linen-throw,Linen Throw,"<p>Washed linen.\n120 x 180 cm.</p>",Globex,Home,"bedroom,linen",TRUE,THR-014,48.00,52',
        'oak-board,Oak Board,"<p>Solid oak, oiled finish.</p>",Initech,Kitchen,"kitchen,wood",FALSE,BRD-props,29.50,0',
    ],
)

# -- 8. Education: school census style ----------------------------------------------------------
csv_file(
    "08_education_school_census.csv",
    "URN,School Name,Local Authority,Phase,Pupils on Roll,FSM Eligible %,Ofsted Rating,Last Inspection",
    [
        '100001,"St Mary\'s CofE Primary",Camden,Primary,412,23.4,Good,14/03/2024',
        '100002,"Northgate Academy",Leeds,Secondary,1187,31.8,Outstanding,02/11/2023',
        '100003,"Riverside Community School",Bristol,Primary,298,18.2,Requires Improvement,27/06/2025',
        '100004,"The Grange Sixth Form",Manchester,Post-16,642,12.5,Good,09/01/2024',
    ],
)

# -- 9. Trailing blank lines, as every spreadsheet export produces -------------------------------
csv_file(
    "09_hr_trailing_blanks.csv",
    "Staff ID,Name,Start Date",
    ["S001,Amara Okonkwo,2019-03-14", "S002,Wei Zhang,2022-01-17"],
    trailing="\n\n\n",
)

# -- 10. CRM with genuine duplicates differing only by id ---------------------------------------
csv_file(
    "10_crm_duplicates.csv",
    "Account ID,Company,Contact Email,Annual Value",
    [
        "A1001,Acme Ltd,john.smith@acme.example,45000",
        "A1002,Acme Ltd.,JOHN.SMITH@ACME.EXAMPLE,45000",
        "A1003,Globex FZE,jane.doe@globex.example,38500",
        "A1004,Initech GmbH,hans.mueller@initech.example,22750",
    ],
)

# -- 11. CRLF line endings, as Windows exports use ----------------------------------------------
csv_file(
    "11_accounting_crlf.csv",
    "Ref,Description,Amount",
    ["JRN-001,Opening balance,10000.00", "JRN-002,Bank charges,-12.50", "JRN-003,Interest,3.75"],
    eol="\r\n",
)

# -- 12. Semicolon-delimited, as German/French Excel produces -----------------------------------
(OUT / "12_accounting_semicolon.csv").write_bytes(
    "Belegnummer;Kunde;Datum;Betrag\nRE-001;Müller GmbH;05.01.2026;1.234,56\n"
    "RE-002;Schmidt AG;12.01.2026;987,00\nRE-003;Weber KG;19.01.2026;2.500,00\n".encode("cp1252")
)
truth["12_accounting_semicolon.csv"] = {
    "rows": 3,
    "cols": 4,
    "encoding": "cp1252",
    "note": "semicolon",
}
print(f"  {'12_accounting_semicolon.csv':38} {3:>5} rows x {4:>2} cols  cp1252 (semicolon)")

# -- 13-15. Excel workbooks ---------------------------------------------------------------------
xlsx_file(
    "13_hr_staff.xlsx",
    ["Employee ID", "Name", "Hire Date", "Salary", "Active"],
    [
        ["E00412", "Amara Okonkwo", "2019-03-14", 62500, "Y"],
        ["E00413", "Séverine Dubois", "2021-11-02", 48000, "Y"],
        ["E00414", "Liam O'Connor", "2018-07-30", 81000, "N"],
    ],
)
xlsx_file(
    "14_ecommerce_orders.xlsx",
    ["Order ID", "Customer", "Order Date", "Items", "Total", "Currency"],
    [
        ["ORD-1001", "John Smith", "2026-03-01", 3, 84.97, "GBP"],
        ["ORD-1002", "Fatima Al-Rashid", "2026-03-02", 1, 48.00, "GBP"],
        ["ORD-1003", "Hans Müller", "2026-03-02", 7, 213.45, "EUR"],
        ["ORD-1004", "Yuki Tanaka", "2026-03-03", 2, 29.98, "GBP"],
    ],
)
xlsx_file(
    "15_healthcare_referrals.xlsx",
    ["Referral ID", "NHS Number", "Referred On", "Specialty", "Priority"],
    [
        ["REF-0001", "943 476 5919", "2026-02-10", "Cardiology", "Routine"],
        ["REF-0002", "943 476 5920", "2026-02-11", "Dermatology", "Urgent"],
        ["REF-0003", "943 476 5921", "2026-02-12", "Orthopaedics", "Routine"],
    ],
)

(OUT / "_ground_truth.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")
print(f"\n{len(truth)} datasets written to {OUT}")
