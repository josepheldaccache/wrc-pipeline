FROM python:3.11-slim

# System deps for lxml
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libxml2-dev libxslt1-dev zlib1g-dev libffi-dev curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps first (layer cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy project
COPY . .

# Create logs dir
RUN mkdir -p logs

# Default command (overridden in docker-compose per service)
CMD ["python", "-m", "scrapy", "crawl", "wrc", \
     "-s", "SCRAPY_SETTINGS_MODULE=wrc_scraper.scrapy_settings"]
