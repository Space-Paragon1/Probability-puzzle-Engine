# syntax=docker/dockerfile:1
# Probability Puzzle Engine: the REST API and web UI on port 8000.

FROM python:3.13-slim AS build
WORKDIR /src
RUN pip install --no-cache-dir build
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN python -m build --wheel --outdir /dist

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN useradd --create-home --uid 10001 ppe
COPY --from=build /dist/*.whl /tmp/
RUN pip install "$(ls /tmp/*.whl)[fast]" && rm /tmp/*.whl
USER ppe
WORKDIR /home/ppe
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/v1/health', timeout=2)"
CMD ["uvicorn", "ppe.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
