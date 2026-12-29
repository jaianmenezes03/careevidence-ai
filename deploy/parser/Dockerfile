# Parser image (ADR-025). Build it from the repository root:
#   docker build -f deploy/parser/Dockerfile -t careevidence-parser .
# The models are not in the image: they are mounted read-only and checked on every start.
FROM python:3.12-slim-trixie@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

COPY deploy/parser/requirements.lock /app/requirements.lock
RUN pip install --no-cache-dir --no-deps --only-binary :all: --require-hashes -r /app/requirements.lock

COPY scripts/parser/convert.py scripts/parser/model_files.py scripts/parser/models.json /app/

# Only /tmp can be written, and no library may look for a model on the network.
ENV HOME=/tmp HF_HUB_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
USER 65534:65534
CMD ["python", "/app/convert.py"]
