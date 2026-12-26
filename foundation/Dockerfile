FROM python:3.12-slim
WORKDIR /app
COPY foundation/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && useradd --create-home --uid 10001 atlas && mkdir /data && chown atlas:atlas /data
COPY --chown=atlas:atlas foundation /app/foundation
USER atlas
ENV PYTHONDONTWRITEBYTECODE=1 ATLAS_DB=/data/atlas.sqlite3
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=3)"
CMD ["python","-m","uvicorn","foundation.api:create_app","--factory","--host","0.0.0.0","--port","8000","--no-access-log"]
