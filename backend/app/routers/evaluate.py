"""Evaluate an exported metric workbook.

The workbook is scored in memory and thrown away — nothing here touches the
database. Extraction happens at two aggregation levels: objective-level and
key-result-level, and the response is shaped like the dashboard so the page can
render objectives with their key results underneath.

The rules live in app.evaluation; this module only guards the upload.
"""

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.limits import read_upload

from app.evaluation import ExtractionNotConfigured, extract

router = APIRouter(prefix="/api")

_XLSX_MIME = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/octet-stream",  # some browsers send this for .xlsx
)


@router.post("/evaluate")
def evaluate(
    file: UploadFile = File(...),
    product_id: int = Form(...),
    year: int = Form(...),
    quarter: int = Form(...),
):
    name = (file.filename or "").lower()
    if not name.endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Expected an .xlsx file.")
    if file.content_type and file.content_type not in _XLSX_MIME:
        raise HTTPException(status_code=400, detail="Unsupported file type.")
    payload = read_upload(file)
    try:
        return extract(payload, product_id=product_id, year=year, quarter=quarter)
    except (ExtractionNotConfigured, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
