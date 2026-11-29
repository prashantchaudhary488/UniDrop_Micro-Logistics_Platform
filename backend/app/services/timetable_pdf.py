"""Bounded PDFium text extraction and raster fallback, run as a subprocess."""
import base64
from contextlib import closing
from io import BytesIO
import json
import math
import sys

import pypdfium2 as pdfium


def pages(data):
    with pdfium.PdfDocument(data) as document:
        if not 1 <= len(document) <= 3:
            raise ValueError("PDF must have between one and three pages")
        for index in range(len(document)):
            page = document[index]
            if pdfium.raw.FPDF_GetSecurityHandlerRevision(document) != -1:
                raise ValueError("Encrypted PDF")
            width,height = page.get_size()
            if not all(math.isfinite(n) and 0 < n <= 2000 for n in (width,height)):
                raise ValueError("Unsupported PDF page dimensions")
            with closing(page.get_textpage()) as content:
                if content.count_chars()>25000:
                    raise ValueError("PDF page text exceeds limit")
                text = content.get_text_bounded()
            row = {"text":text}
            scale=min(2.5,1900/max(width,height))
            with closing(page.render(scale=scale,may_draw_forms=False)) as bitmap:
                image=BytesIO()
                bitmap.to_pil().save(image,format="PNG")
                row["image"]=base64.b64encode(image.getvalue()).decode("ascii")
            page.close()
            yield row


if __name__ == "__main__":
    try:
        data=sys.stdin.buffer.read(5*1024*1024+1)
        if len(data)>5*1024*1024:
            raise ValueError()
        print(json.dumps(list(pages(data))))
    except Exception:
        sys.exit(1)
