# Facebook Ad Library Analyzer

A web app for growth marketers to fetch live Facebook ads by keyword and country, then analyze them with an AI chat assistant powered by GPT-4o-mini.

---

## Features

- **Search live ads** from the Facebook Ad Library — sorted by total impressions, descending
- **Ad cards** showing page name, caption, title, CTA, impression range, start date, and video links
- **AI Chat** — ask questions like "Which ad has the highest impressions?", "What messaging hooks appear most often?", or "Give me a competitive intelligence summary"
- **Tab interface** — toggle between Ad Results and AI Chat without scrolling
- **Session token persistence** — LSD token saved to browser localStorage

---

## Quick Start

### 1. Clone and set up the environment

```bash
git clone <repo-url>
cd test-platform

python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure secrets

```bash
cp .env.example .env
```

Edit `.env` and set your OpenAI API key:

```
OPENAI_API_KEY=sk-...your-key-here...
```

### 3. Run

**Development:**
```bash
python3 app.py
```

**Production (gunicorn):**
```bash
./start.sh
```

Open [http://localhost:5050](http://localhost:5050)

---

## Getting the Facebook Session Token (LSD)

The Facebook Ad Library API requires a short-lived session token called `lsd`. You need to grab a fresh one each browser session:

1. Open [facebook.com/ads/library](https://www.facebook.com/ads/library/) and run any search
2. Open **DevTools → Network** tab, filter by `graphql`
3. Click any request → **Payload** tab → copy the `lsd` value
4. In the app, expand **Session Token** and paste it — it's saved to `localStorage`

> If you get an HTTP 400 error, your token has expired. Repeat the steps above.

---

## Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `OPENAI_API_KEY` | Yes | — | OpenAI API key for the AI chat feature |
| `FB_DOC_ID` | No | `25987067537594875` | Facebook GraphQL operation ID |
| `FB_LSD` | No | — | Server-side fallback LSD token |
| `PORT` | No | `5050` | Port to listen on |
| `WEB_CONCURRENCY` | No | `2` | Number of gunicorn workers |

---

## API Reference

### `GET /health`
Returns `{"status": "ok"}`. Use for uptime checks.

### `POST /fetch`
Fetch ads from the Facebook Ad Library.

**Rate limit:** 30 requests/minute per IP

**Request body:**
```json
{
  "query":   "Honey Nuts",
  "country": "BD",
  "lsd":     "<token>",
  "max_ads": 10
}
```

**Response:**
```json
{
  "ads": [
    {
      "ad_archive_id": "...",
      "page_name":     "Example Brand",
      "caption":       "...",
      "title":         "...",
      "cta_text":      "Shop Now",
      "is_active":     true,
      "start_date":    1700000000,
      "platforms":     ["facebook", "instagram"],
      "impressions":   { "lower_bound": "10000", "upper_bound": "50000" },
      "videos":        ["https://..."]
    }
  ]
}
```

### `POST /chat`
Send a message to the AI analyst. The full ad dataset is injected as context on every request.

**Rate limit:** 20 requests/minute per IP

**Request body:**
```json
{
  "messages": [
    { "role": "user", "content": "Which ad has the highest impressions?" }
  ],
  "ads":     [...],
  "query":   "Honey Nuts",
  "country": "BD"
}
```

**Response:**
```json
{
  "reply": "The highest-impression ad is from..."
}
```

---

## Project Structure

```
test-platform/
├── app.py                  # Flask server — routes, rate limiting, logging
├── ad_analyzer.py          # Facebook GraphQL fetch, pagination, extraction
├── templates/
│   └── index.html          # Single-page UI
├── start.sh                # Production startup (gunicorn)
├── requirements.txt        # Python dependencies
├── .env                    # Secrets — not committed
├── .env.example            # Template for .env
├── .gitignore
├── CLAUDE.md               # Instructions for Claude Code
└── PROJECT_CONTEXT.md      # Architecture and component reference
```

---

## CLI Mode

`ad_analyzer.py` can also be run as a standalone script (no server required):

```bash
python3 ad_analyzer.py --doc-id 25987067537594875 --lsd <token> --max-ads 20
```

---

## Known Limitations

- **`lsd` and `doc_id` expire.** Facebook periodically redeploys, invalidating these tokens. Grab fresh values from DevTools if you get HTTP 400.
- **Impressions are ranges**, not exact numbers — the API returns `lower_bound` and `upper_bound`.
- **Only ads with caption text are returned.** Image/video-only ads are filtered out.
- **Rate limits** are enforced per IP: 30/min on `/fetch`, 20/min on `/chat`.
