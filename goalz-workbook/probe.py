"""Report what this machine can do: python3 probe.py

Prints the Python version and which PDF text extractor is available.
dump.py uses the first one found: pypdf, pdfplumber, the pdftotext command.
"""
from __future__ import annotations

import importlib.util
import shutil
import sys


def pdf_path() -> str | None:
    for mod in ("pypdf", "pdfplumber", "PyPDF2"):
        if importlib.util.find_spec(mod) is not None:
            return mod
    if shutil.which("pdftotext"):
        return "pdftotext"
    return None


def report() -> dict:
    return {
        "python": "%d.%d.%d" % sys.version_info[:3],
        "python_ok": sys.version_info >= (3, 9),
        "openpyxl": importlib.util.find_spec("openpyxl") is not None,
        "pdf": pdf_path(),
    }


def main() -> int:
    r = report()
    print("python %s %s" % (r["python"], "ok" if r["python_ok"] else "TOO OLD: need 3.9+"))
    print("openpyxl: %s (not needed)" % ("yes" if r["openpyxl"] else "no"))
    if r["pdf"]:
        print("pdf: %s → dump.py can read text PDFs (PDF support is untested: no sample PDF yet)" % r["pdf"])
    else:
        print("pdf: none → dump.py cannot read PDFs. Ask the user for the xlsx/pptx, or a .txt export of the PDF.")
    print("xlsx, pptx: always supported (standard library)")
    return 0 if r["python_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
