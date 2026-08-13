# Parivartan AI backend — long-running container for Railway / Render / Fly.io.
#
# BUILD CONTEXT = repository root (not /backend):
#   docker build -f backend/Dockerfile -t parivartan-backend .
# Railway:  New Project -> Deploy from Repo -> set "Dockerfile Path" to
#           backend/Dockerfile and build context to the repo root.
# Render:   New Web Service -> Docker -> Dockerfile Path "backend/Dockerfile".
#
# Live scraping with Scrapling's headless browsers is heavy (~1 GB). Enable it
# only if you need /scrape-jds against live job boards:
#   docker build --build-arg INSTALL_SCRAPLING=true -f backend/Dockerfile .

FROM python:3.12-slim

ARG INSTALL_SCRAPLING=false

WORKDIR /app

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Optional: headless-browser scraping stack (StealthyFetcher, Spider).
RUN if [ "$INSTALL_SCRAPLING" = "true" ]; then \
      pip install --no-cache-dir "scrapling[fetchers]" && scrapling install; \
    fi

COPY parivartan ./parivartan
COPY examples ./examples
COPY backend/app ./app

ENV WORKED_EXAMPLES=/app/examples/worked_examples.json \
    FRONTEND_ORIGINS=http://localhost:3000 \
    PORT=8000

EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
