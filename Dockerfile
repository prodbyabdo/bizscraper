# bizscraper worker: Python pipeline + Chromium (Crawl4AI) + gosom google-maps-scraper.
#   docker compose build      then      docker compose run --rm worker all
# The gosom binary and its browser come from its official image, so nothing is downloaded by hand.

FROM gosom/google-maps-scraper:latest AS gosom

FROM mcr.microsoft.com/playwright/python:v1.49.0-noble
ENV PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 \
    PLAYWRIGHT_DRIVER_PATH=/opt/ms-playwright-go PLAYWRIGHT_BROWSERS_PATH=/opt/browsers

# gosom (Go, static) + the Chromium build it was made with
COPY --from=gosom /usr/bin/google-maps-scraper /usr/local/bin/google-maps-scraper
COPY --from=gosom /opt/browsers /opt/browsers
COPY --from=gosom /opt/ms-playwright-go /opt/ms-playwright-go

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install chromium   # Crawl4AI's browser, next to gosom's in /opt/browsers

COPY . .
# data/ (contact data) and .env (keys) are mounted at run time, never baked into the image
ENTRYPOINT ["python", "run.py"]
CMD ["list"]
