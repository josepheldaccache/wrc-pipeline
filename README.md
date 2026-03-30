# WRC Legal Scraping Pipeline

Scrapy pipeline that scrapes decisions from [Workplace Relations Ireland](https://www.workplacerelations.ie), stores documents in MinIO (object storage) and metadata in MongoDB.

---

## Prerequisites

| Tool | Download |
|------|----------|
| Docker Desktop | https://docs.docker.com/get-docker/ |
| VS Code | https://code.visualstudio.com/ |

That's it — everything else runs inside Docker.

---

## Project Structure

```
wrc_pipeline/
├── docker-compose.yml        ← All services (run from here)
├── Dockerfile                ← App image
├── .env                      ← Edit this to change dates/settings
├── requirements.txt
├── scrapy.cfg
│
├── .vscode/
│   ├── tasks.json            ← VS Code tasks (Terminal → Run Task)
│   └── launch.json           ← Debug configs (Run & Debug panel)
│
├── config/
│   ├── settings.py           ← All config loaded from env vars
│   └── logger.py             ← Structured JSON logger
│
├── wrc_scraper/
│   ├── spiders/wrc_spider.py ← Main Scrapy spider
│   ├── pipelines/            ← Validation + Storage pipelines
│   ├── middlewares/          ← Rotating UA + Error handler
│   ├── utils/date_utils.py   ← Date partition helpers
│   ├── items.py              ← Scrapy item definitions
│   ├── storage.py            ← MongoDB + MinIO clients
│   └── scrapy_settings.py    ← Scrapy config
│
├── transformation/
│   └── transform.py          ← HTML cleaning + file renaming
│
├── orchestration/
│   └── dagster_pipeline.py   ← Dagster orchestrator + UI
│
├── tests/
│   └── test_utils.py
│
├── logs/                     ← JSON log files written here
├── ARCHITECTURE.md
└── README.md
```

---

## How to Run (VS Code Tasks — recommended)

### Step 1 — Open the project
```
File → Open Folder → select the wrc_pipeline folder
```

### Step 2 — Set your date range
Open `.env` and change:
```env
SCRAPE_START_DATE=2024-01-01
SCRAPE_END_DATE=2024-12-31
```

### Step 3 — Open the Task Runner
```
Terminal → Run Task
```

Run tasks **in this order**:

| Task Name | What it does |
|-----------|-------------|
| `1. Start Infrastructure (MongoDB + MinIO)` | Starts databases in Docker |
| `2. Run Scraper in Docker` | Scrapes WRC → saves to MongoDB + MinIO |
| `3. Run Transformer in Docker` | Cleans HTML, renames files |
| `4. Start Dagster UI in Docker` | Opens orchestrator at http://localhost:3000 |

---

## Check Results

### MongoDB — view scraped records
Run task: `Open MongoDB Shell`, then:
```js
db.landing_zone.countDocuments()
db.landing_zone.find().limit(3).pretty()
```

### MinIO — browse stored files
Open http://localhost:9001 in your browser
- Login: `minioadmin` / `minioadmin`
- `wrc-landing-zone` → raw scraped files
- `wrc-transformed-zone` → cleaned + renamed files

### Logs
All logs are written as JSON to the `logs/` folder.
Run task: `View Scraper Logs` to follow live output.

---

## Run from Terminal (alternative)

```powershell
# Start databases
docker compose --env-file .env up -d mongodb minio minio_init

# Run scraper
docker compose --env-file .env --profile scrape up --build scraper

# Run transformer
docker compose --env-file .env --profile transform up --build transformer

# Start Dagster UI (http://localhost:3000)
docker compose --env-file .env --profile dagster up --build dagster

# Stop everything
docker compose down

# Stop and delete all data
docker compose down -v
```

---

## Configuration

All settings are in `.env`. Key variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `SCRAPE_START_DATE` | `2024-01-01` | Start of scrape window |
| `SCRAPE_END_DATE` | `2024-03-31` | End of scrape window |
| `PARTITION_SIZE_DAYS` | `30` | Days per scrape partition |
| `SCRAPY_DOWNLOAD_DELAY` | `0.1` | Delay between requests (seconds) |
| `SCRAPY_CONCURRENT_REQUESTS` | `32` | Max parallel requests |
| `MONGO_USER` / `MONGO_PASSWORD` | `admin/adminpass` | MongoDB credentials |
| `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` | `minioadmin/minioadmin` | MinIO credentials |
