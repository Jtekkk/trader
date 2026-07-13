# Minimal runtime image (spec §12.3: whole stack fits a 2 vCPU / 4 GB box).
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=UTC

WORKDIR /app

# Install deps first for layer caching.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .

# Config is mounted read-only at runtime; secrets come from the environment.
ENTRYPOINT ["python", "-m", "bot.main"]
CMD ["--config", "config/paper.yaml", "--check"]
