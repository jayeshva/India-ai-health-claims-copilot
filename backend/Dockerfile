# One image for every backend role: api, worker, beat, migrate (see docker/start.sh).
# The same image runs under docker compose and on Cloud Run; only environment variables differ.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/backend
RUN pip install --no-cache-dir uv
COPY backend/pyproject.toml ./
RUN uv pip install --system --no-cache -r pyproject.toml --extra aws --extra gcs
COPY backend/app ./app
COPY backend/docker/start.sh /usr/local/bin/claimproof
COPY backend/config ./config
# our own evaluation datasets (e.g. m7: change request M7 cases), next to the code that loads them
COPY evals/datasets /app/evals/datasets
RUN chmod +x /usr/local/bin/claimproof && useradd --uid 10001 --create-home app && mkdir -p /data /app/evals/reports \
    && chown -R app /data /app/evals/reports /app/backend/config
USER app
EXPOSE 8000
ENTRYPOINT ["claimproof"]
CMD ["api"]
