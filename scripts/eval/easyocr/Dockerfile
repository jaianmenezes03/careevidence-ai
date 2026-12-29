# The parser image with EasyOCR in the place of RapidOCR, only to compare both (ADR-025, T12).
# It is never used by the application. Build it after ``poe parser-build``:
#   docker build -f scripts/eval/easyocr/Dockerfile -t careevidence-parser-easyocr:local scripts/eval/easyocr
FROM careevidence-parser:local

USER root
COPY requirements.lock /app/easyocr.lock
RUN pip install --no-cache-dir --no-deps --only-binary :all: --require-hashes -r /app/easyocr.lock \
    && mv /app/convert.py /app/parser_convert.py
COPY convert.py /app/convert.py
USER 65534:65534
