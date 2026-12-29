# The parser image with EasyOCR in the place of RapidOCR, only to compare both (ADR-025, T12).
# It is never used by the application. Build it after ``poe parser-build``:
#   docker build -f scripts/eval/easyocr/Dockerfile -t careevidence-parser-easyocr:local scripts/eval/easyocr
FROM careevidence-parser:local

USER root
COPY requirements.lock /app/easyocr.lock
RUN pip install --no-cache-dir --no-deps --only-binary :all: --require-hashes -r /app/easyocr.lock

# Only the OCR option changes, so a difference between the answers comes from the engine. The
# version in the answer still names RapidOCR; the report takes the engine from the run.
RUN sed -i \
        -e 's/import PdfPipelineOptions, RapidOcrOptions$/import EasyOcrOptions, PdfPipelineOptions/' \
        -e 's/ocr_options=RapidOcrOptions(),/ocr_options=EasyOcrOptions(lang=["en"]),/' \
        /app/convert.py \
    && test "$(grep -c EasyOcrOptions /app/convert.py)" = 2 \
    && ! grep -q RapidOcrOptions /app/convert.py
USER 65534:65534
