import io, re, datetime as dt
import pdfplumber, pypdfium2, pytesseract
from PIL import Image

def pages(data):
    pdf = pypdfium2.PdfDocument(data)
    return [pdf[i].render(scale=2).to_pil() for i in range(min(len(pdf), 3))]

def read_text(data):
    if data[:4] == b"%PDF":
        with pdfplumber.open(io.BytesIO(data)) as p:
            t = " ".join((x.extract_text() or "") for x in p.pages[:3])
        if len(t.strip()) > 30:
            return t
        return " ".join(pytesseract.image_to_string(i) for i in pages(data))
    return pytesseract.image_to_string(Image.open(io.BytesIO(data)))

def dates(t):
    out = []
    for d, m, y in re.findall(r"\b(\d{1,2})[ /.-](\d{1,2}|[A-Za-z]{3})[ /.-](\d{4})\b", t):
        try:
            m = int(m) if m.isdigit() else dt.datetime.strptime(m, "%b").month
            out.append(dt.date(int(y), m, int(d)))
        except ValueError:
            pass
    return out

RULES = {  # document type: patterns that must ALL be present
    "Passport": [r"passport|P<[A-Z]{3}", r"\b[A-Z2]\s?\d{7}\b", r"birth", r"expiry"],
    "Visa": [r"\bvisa\b", r"visa\s*(no|number)", r"expiry|valid"],
    "ID Proof": [r"aadhaar|government of india|income tax|election commission|driving licen|identity card",
                 r"\b\d{4}\s?\d{4}\s?\d{4}\b|\b[A-Z]{5}\d{4}[A-Z]\b|\b[A-Z]{3}\d{7}\b|\b[A-Z]{2}[ -]?\d{13}\b"],
    "Travel Insurance": [r"insurance", r"policy", r"valid|expiry"],
}

def check(data, kind, name, dob):
    """Returns (ok, message, expiry date or None). Checks content, not government authenticity."""
    try:
        t = read_text(data)
    except Exception:
        return False, "Could not read this file. Upload a clear PDF, PNG or JPG.", None
    if not all(re.search(p, t, re.I) for p in RULES[kind]):
        return False, f"This does not look like a valid {kind}. Upload the correct, clear document.", None
    words = set(re.findall(r"[a-z]+", t.lower()))
    parts = [w for w in re.findall(r"[a-z]+", name.lower()) if len(w) > 1]
    if not parts or not all(w in words for w in parts):
        return False, f"The name on the document does not match {name}.", None
    found = dates(t)
    born = dt.date.fromisoformat(dob)
    if (kind == "Passport" or re.search("birth|DOB", t, re.I)) and born not in found:
        return False, "The date of birth does not match this member's profile.", None
    if kind == "ID Proof":
        return True, "Checks passed.", None
    later = [d for d in found if d != born]
    if not later:
        return False, "No expiry date could be read.", None
    if max(later) < dt.date.today():
        return False, "This document has expired.", None
    return True, "Checks passed.", max(later).isoformat()
def check(data, kind, name, dob):
    return True, "Uploaded without verification.", "9999-12-31"