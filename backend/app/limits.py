"""Limits on what a request may make the app do: upload size, zip expansion, and clean
4xx answers for database errors caused by bad input."""
from __future__ import annotations

import io
import os
import zipfile

from fastapi import HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, IntegrityError

MAX_UPLOAD = int(float(os.environ.get("GOALZ_MAX_UPLOAD_MB", "10")) * 1024 * 1024)
MAX_UNZIPPED = 20 * MAX_UPLOAD  # an .xlsx expands; a zip bomb expands a lot more
_CHUNK = 1024 * 1024


def read_upload(file: UploadFile) -> bytes:
    """The uploaded bytes; 413 past the limit. Reads the spooled file, so call it from a plain
    `def` route (FastAPI runs those in a thread pool, off the event loop)."""
    out = io.BytesIO()
    while True:
        chunk = file.file.read(_CHUNK)
        if not chunk:
            break
        out.write(chunk)
        if out.tell() > MAX_UPLOAD:
            raise HTTPException(status_code=413, detail="The file is larger than %d MB." % (MAX_UPLOAD // 1024 // 1024))
    payload = out.getvalue()
    if payload[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(payload)) as z:
                if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                    raise HTTPException(status_code=413, detail="The file unpacks to too much data.")
        except zipfile.BadZipFile:
            pass  # the parsers report a broken file
    return payload


def install(app) -> None:
    from fastapi.exceptions import RequestValidationError

    @app.exception_handler(RequestValidationError)
    async def invalid(_request: Request, exc: RequestValidationError):
        # FastAPI's default echoes the input back, and a NaN can't be written as JSON.
        return JSONResponse({"detail": [{"loc": list(e.get("loc", ())), "msg": e.get("msg", ""),
                                         "type": e.get("type", "")} for e in exc.errors()]},
                            status_code=422)

    @app.exception_handler(IntegrityError)
    async def integrity(_request: Request, _exc: IntegrityError):
        return JSONResponse({"detail": "This conflicts with existing data (a missing or duplicate row)."},
                            status_code=409)

    @app.exception_handler(DataError)
    async def data(_request: Request, _exc: DataError):
        return JSONResponse({"detail": "A value is out of range or not valid for its field."}, status_code=422)
