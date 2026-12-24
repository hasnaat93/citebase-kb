"""Rewrite a saved DOCX zip so its bytes do not depend on when it was written (plan 3.4).

Entries copied in sorted name order, fixed ZipInfo.date_time, one compression setting, fixed
external_attr and create_system. Combined with fixed core properties this makes the bytes
reproducible on one platform; across platforms CI compares extracted text, never bytes.
"""

from __future__ import annotations

import io
import zipfile

from citebase.config import FIXED_TIMESTAMP


def normalise_docx(data: bytes) -> bytes:
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as dst:
        for name in sorted(src.namelist()):
            info = zipfile.ZipInfo(name, date_time=FIXED_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o600 << 16
            info.create_system = 3
            dst.writestr(info, src.read(name), compresslevel=6)
    return out.getvalue()
