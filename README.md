# fitness-digest

An automated digest service that fetches recent articles from curated fitness and health publications, summarizes them using Anthropic's Claude API, and delivers the results to a Telegram channel. Designed to run on a schedule via GitHub Actions with zero infrastructure cost beyond a free-tier Neon Postgres database.

## Flow

```mermaid
flowchart TD
    A[GitHub Actions Cron Trigger] --> B[Load Configuration & Secrets]
    B --> C[Source Factory]
    C --> D1[Stronger by Science]
    C --> D2[Barbell Medicine]
    C --> D3[Runner's World]
    C --> D4[Precision Nutrition]
    C --> D5[Harvard Health Blog]
    D1 --> E[Aggregate Articles]
    D2 --> E
    D3 --> E
    D4 --> E
    D5 --> E
    E --> F{Already in Neon DB?}
    F -->|Yes| G[Skip]
    F -->|No| H[Extract Full Content]
    H --> I{Extraction OK?}
    I -->|Retries Exhausted| J[Drop Article]
    I -->|Success| K{Cost Cap Reached?}
    K -->|Yes| L[Abort Remaining LLM Calls]
    K -->|No| M[Summarize via Claude Haiku]
    M --> N[Record in Neon Postgres]
    N --> O[Post to Telegram Channel]
    O --> P[Done]

    style A fill:#4a9eff,color:#fff
    style M fill:#d97706,color:#fff
    style O fill:#0088cc,color:#fff
    style N fill:#00e699,color:#000
```

## What it does

1. On a configurable cron schedule, GitHub Actions triggers the pipeline.
2. A factory dispatches to each enabled RSS source.
3. Articles published within the configurable time window (default: 7 days) are collected.
4. Already-processed articles (tracked in Neon Postgres) are filtered out.
5. For each new article, the full text is extracted and sent to Claude for a concise summary.
6. A hard per-run cost cap (default: $1.00) prevents runaway token spend.
7. Each summary is posted to a Telegram channel and recorded in the database.

## Sources

| Source | Feed URL | Focus | Enabled by default |
|---|---|---|---|
| Stronger by Science | `https://www.strongerbyscience.com/feed/` | Evidence-based strength training and exercise science | ✅ |
| Barbell Medicine | `https://www.barbellmedicine.com/feed/` | Physician-led training, health, and rehab | ✅ |
| Runner's World | `https://www.runnersworld.com/rss/all.xml/` | Running, endurance training, race prep | ✅ |
| Precision Nutrition | `https://www.precisionnutrition.com/blog/feed` | Nutrition coaching and behavior change | ✅ |
| Harvard Health Blog | `https://www.health.harvard.edu/blog/feed` | Medical perspective on exercise, nutrition, and wellness | ✅ |

Each source can be toggled independently via environment variables (e.g. `SOURCE_STRONGER_BY_SCIENCE_ENABLED=false`).

### Per-source notes

- **Stronger by Science** — Standard WordPress RSS 2.0. Long-form articles (2000–6000 words); aggressive truncation via `MAX_ARTICLE_WORDS` matters most here.
- **Barbell Medicine** — WordPress RSS. The site also serves a podcast feed at a different URL; the configured URL above is the blog feed.
- **Runner's World** — Highest-volume source by far. A 7-day window may yield 20+ articles. On first run, consider starting with `LOOKBACK_DAYS=2` to seed the database without exhausting the cost cap.
- **Precision Nutrition** — Lower publish frequency (weekly-ish), long articles.
- **Harvard Health Blog** — Also offers a JSON Feed at `/blog/feed/json`, but the RSS endpoint is used for consistency across all sources. Articles tend to be short and clinical.

## Adding a new source

The source layer uses a factory pattern. To add a new source:

1. Add a new block to `pyproject.toml` under `[tool.fitness-digest.sources.<name>]` with `display_name`, `feed_url`, and `env_toggle`.
2. Add the corresponding value to the `SourceName` enum.
3. Add the toggle to `.env.example`.
4. If the source is a standard RSS/Atom feed, the existing RSS source class handles it — no new code required. If it uses a non-RSS format, implement a new class against the `Source` interface.

The rest of the pipeline — deduplication, extraction, summarization, delivery — requires no changes.

## How sources fetch data

Every source follows the same five-step flow. This uniformity is what makes the factory pattern work.

1. **HTTP GET the feed URL** using `httpx`, with a configurable `User-Agent` header (some publishers block default Python user agents).
2. **Parse the feed** with `feedparser`, which handles RSS 2.0 and Atom transparently.
3. **Extract per-entry fields**: title, link, published timestamp (with `updated` as fallback), and summary. Timestamps are normalized to UTC via `python-dateutil`.
4. **Filter by time window** (`LOOKBACK_DAYS`) before any expensive work happens.
5. **Yield `Article` dataclass instances** without `raw_content` populated. Full-article extraction is a separate module that runs against the entry's URL using `trafilatura`.

This separation means sources never need per-site HTML parsing knowledge — they only know how to read feeds. The extraction module is reused across all sources and is independently retryable, so an article that fails to extract is dropped without affecting the rest of the run.

## Configuration

All configuration is loaded from environment variables. Locally, place values in a `.env` file (see `.env.example`). In CI, supply them as GitHub Actions secrets.

### Required secrets

| Variable | Purpose |
|---|---|
| `ANTHROPIC_API_KEY` | Claude API access |
| `TELEGRAM_BOT_TOKEN` | From @BotFather |
| `TELEGRAM_CHANNEL_ID` | Target channel (bot must be admin) |
| `DATABASE_URL` | Neon Postgres connection string |

### Tunable configuration (with defaults)

| Variable | Default | Description |
|---|---|---|
| `LOOKBACK_DAYS` | `7` | How far back to search for articles |
| `ANTHROPIC_MODEL` | `claude-haiku-4-5-20251001` | Model used for summarization |
| `COST_CAP_USD` | `1.00` | Hard ceiling on total LLM spend per run |
| `MAX_ARTICLE_WORDS` | `3000` | Truncation limit before sending to LLM |
| `MAX_RETRIES` | `3` | Retry attempts per source/article on failure |
| `RETRY_BASE_DELAY_SECONDS` | `2` | Base for exponential backoff |
| `TELEGRAM_MESSAGE_DELAY_SECONDS` | `1` | Pause between Telegram messages |
| `HTTP_USER_AGENT` | `fitness-digest/0.1 (+https://github.com/radin/fitness-digest)` | User-Agent header sent to feeds and article URLs |
| `MAX_ARTICLES_PER_SOURCE` | `5` | Maximum articles processed per source per run |
| `SOURCE_STRONGER_BY_SCIENCE_ENABLED` | `true` | Toggle for this source |
| `SOURCE_BARBELL_MEDICINE_ENABLED` | `true` | Toggle for this source |
| `SOURCE_RUNNERS_WORLD_ENABLED` | `true` | Toggle for this source |
| `SOURCE_PRECISION_NUTRITION_ENABLED` | `true` | Toggle for this source |
| `SOURCE_HARVARD_HEALTH_ENABLED` | `true` | Toggle for this source |

### Per-source article limits

Each source is capped at `MAX_ARTICLES_PER_SOURCE` articles per run (default: 5). When a source publishes more articles within the time window than the cap allows, the **most recently published** ones are kept and older ones are dropped. This means every run delivers the freshest content from each source without being overwhelmed by high-volume publishers like Runner's World.

To override the limit for a specific source, add `max_articles = N` to its block in `pyproject.toml`:

```toml
[tool.fitness-digest.sources.runners_world]
display_name = "Runner's World"
feed_url = "https://www.runnersworld.com/rss/all.xml/"
env_toggle = "SOURCE_RUNNERS_WORLD_ENABLED"
max_articles = 3  # override: keep only 3 articles from this high-volume source
```

If `max_articles` is absent from the TOML block the global `MAX_ARTICLES_PER_SOURCE` env var applies.

## Cost control

Token usage is tracked per LLM call. Before each call, the projected cost is checked against `COST_CAP_USD`. If the call would push the total over the cap, the run aborts gracefully — articles already summarized are still delivered and persisted; remaining articles are deferred to the next run. Model pricing is configured per-model, not hardcoded in business logic.

## Failure handling

External fetches (RSS feeds, article pages) use exponential-backoff retries. If an article cannot be fetched after `MAX_RETRIES` attempts, it is dropped from the run and never reaches the LLM — the system never summarizes incomplete or corrupted content. Failures are logged but do not abort the pipeline. A single source failing does not affect other sources.

## Local development

```bash
# Install dependencies
uv sync

# Copy and fill in secrets
cp .env.example .env

# Apply database migrations
uv run fitness-digest migrate

# Inspect enabled sources
uv run fitness-digest list-sources

# Run the pipeline without posting to Telegram
uv run fitness-digest dry-run

# Run the full pipeline
uv run fitness-digest
```

## Deployment

The pipeline runs on GitHub Actions via `.github/workflows/digest.yml`. The default schedule is daily at 07:00 UTC and is configurable. Manual runs are available via `workflow_dispatch`.

## Architecture notes

- **Factory pattern** for sources guarantees a uniform `Article` output regardless of upstream feed format.
- **No hardcoded strings** in business logic — names, URLs, prompts, table names, and user-facing text are kept in `Enum` and dataclass definitions or in `pyproject.toml`.
- **Stateless runs** — all persistence lives in Neon Postgres. The GitHub Actions runner holds nothing between executions.
- **Separation of concerns** — sources, extraction, summarization, persistence, and delivery are independent modules.
- **Sources don't know HTML** — they only parse feeds. Full-article extraction is a shared, reusable module.

## License

MIT