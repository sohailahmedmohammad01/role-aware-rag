FROM python:3.12-slim
RUN pip install --no-cache-dir uv==0.14.0
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
# Compiled in advance, because each upload starts a new Python process.
RUN UV_COMPILE_BYTECODE=1 uv sync --locked --no-dev
COPY rag ./rag
COPY documents ./documents
# Download the local models now, so the container starts without fetching anything.
ENV MODEL_CACHE=/app/.models UPLOADS=/data/uploads PATH=/app/.venv/bin:$PATH
RUN python -c "from rag.assistant import build_assistant; build_assistant()"
RUN useradd --no-create-home app && mkdir -p /data/uploads && chown -R app /app/.models /data
USER app
EXPOSE 8000
CMD ["uvicorn", "rag.api:app", "--host", "0.0.0.0", "--port", "8000"]
