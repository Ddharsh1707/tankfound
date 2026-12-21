# Calculation engine: FastAPI on uvicorn. Suitable for AWS App Runner / ECS Fargate (logs to CloudWatch).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
WORKDIR /app
COPY pyproject.toml ./
COPY tankfound ./tankfound
RUN pip install --no-cache-dir . && useradd --create-home app && mkdir -p /app/data && chown app /app/data
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8000/health'); sys.exit(0)"
CMD ["sh", "-c", "uvicorn tankfound.api.main:app --host 0.0.0.0 --port ${PORT} --workers 2"]
