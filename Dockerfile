FROM python:3.11-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

COPY requirements.txt requirements-web.txt ./
RUN pip install -r requirements-web.txt

COPY . .
# Build the sample index into the image. For real datasheets, mount an index
# volume or run week05/ingest.py in an entrypoint instead.
RUN python week05/ingest.py

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')" || exit 1

CMD ["uvicorn", "week11.app:app", "--host", "0.0.0.0", "--port", "8000"]
