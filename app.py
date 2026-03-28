#!/usr/bin/env python3
import os
import re
import json
import time
import logging
import urllib.request
from flask import Flask, render_template, request, jsonify
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from dotenv import load_dotenv
from ad_analyzer import build_search_params, fetch_ads_page, extract_ads_from_response, format_captions_for_analysis, DEFAULT_DOC_ID

load_dotenv()

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
log = logging.getLogger(__name__)

# ── App ───────────────────────────────────────────────────────────────────────
app = Flask(__name__)

OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
if not OPENAI_API_KEY:
    log.warning("OPENAI_API_KEY is not set — /chat will fail")

# ── Rate limiting ─────────────────────────────────────────────────────────────
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri="memory://",
)

# ── Constants ─────────────────────────────────────────────────────────────────
MAX_ADS_LIMIT   = 50
MAX_QUERY_LEN   = 200
COUNTRY_RE      = re.compile(r"^[A-Z]{2,4}$")


# ── Routes ───────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/fetch", methods=["POST"])
@limiter.limit("30 per minute")
def fetch():
    data    = request.get_json(silent=True) or {}
    query   = (data.get("query") or "").strip()[:MAX_QUERY_LEN]
    country = (data.get("country") or "").strip().upper()
    lsd     = (data.get("lsd") or os.environ.get("FB_LSD", "")).strip()
    max_ads = min(int(data.get("max_ads") or 3), MAX_ADS_LIMIT)

    if not query:
        return jsonify({"error": "Keyword is required."}), 400
    if not COUNTRY_RE.match(country):
        return jsonify({"error": "Invalid country code (expected 2–4 letters, e.g. US, BD)."}), 400

    log.info("fetch query=%r country=%s max_ads=%d", query, country, max_ads)

    params = build_search_params(query, country)
    all_ads, cursor = [], None

    while len(all_ads) < max_ads:
        try:
            response = fetch_ads_page(params, DEFAULT_DOC_ID, lsd, cursor=cursor)
        except urllib.request.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            log.error("Facebook API %d: %s", e.code, body[:200])
            return jsonify({"error": f"HTTP {e.code}: {body[:300]}"}), 502
        except Exception as e:
            log.exception("fetch_ads_page failed")
            return jsonify({"error": str(e)}), 500

        page_ads = extract_ads_from_response(response)
        all_ads.extend(page_ads)

        try:
            page_info = response["data"]["ad_library_main"]["search_results_connection"]["page_info"]
            has_next  = page_info.get("has_next_page", False)
            cursor    = page_info.get("end_cursor")
        except (KeyError, TypeError):
            break

        if not has_next or not cursor:
            break

        time.sleep(0.8)

    result = all_ads[:max_ads]
    log.info("fetch returned %d ads for query=%r country=%s", len(result), query, country)
    return jsonify({"ads": result})


def build_system_prompt(ads: list, query: str, country: str) -> str:
    ads_text = format_captions_for_analysis(ads)
    return f"""You are a senior growth marketing analyst and competitive intelligence specialist. You are direct, data-driven, and opinionated.

You have been given {len(ads)} Facebook ads for the keyword "{query}" in {country}, sorted by impressions descending.

--- AD DATA ---
{ads_text}
--- END AD DATA ---

Rules:
- When citing impressions, always reference both lower and upper bounds
- When comparing ads, identify the company by page name and quote a brief caption snippet
- Keep responses concise (2–4 paragraphs) unless a full breakdown is explicitly requested
- When asked for recommendations, be specific and actionable for a growth marketer building a competing campaign"""


@app.route("/chat", methods=["POST"])
@limiter.limit("20 per minute")
def chat():
    if not OPENAI_API_KEY:
        return jsonify({"error": "OPENAI_API_KEY is not configured on the server."}), 503

    data     = request.get_json(silent=True) or {}
    messages = data.get("messages", [])
    ads      = data.get("ads", [])
    query    = str(data.get("query", ""))[:MAX_QUERY_LEN]
    country  = str(data.get("country", ""))[:10]

    if not isinstance(messages, list):
        return jsonify({"error": "messages must be a list."}), 400
    if len(messages) > 100:
        return jsonify({"error": "Conversation too long."}), 400

    system_prompt = build_system_prompt(ads, query, country)

    payload = json.dumps({
        "model": "gpt-4o-mini",
        "messages": [{"role": "system", "content": system_prompt}] + messages,
        "max_tokens": 1024,
        "temperature": 0.7,
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {OPENAI_API_KEY}"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode())
            reply = result["choices"][0]["message"]["content"]
            log.info("chat ok query=%r tokens_used=%s", query, result.get("usage", {}).get("total_tokens"))
            return jsonify({"reply": reply})
    except urllib.request.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        log.error("OpenAI API %d: %s", e.code, body[:200])
        return jsonify({"error": f"OpenAI {e.code}: {body[:300]}"}), 502
    except Exception as e:
        log.exception("OpenAI request failed")
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    app.run(debug=False, host="0.0.0.0", port=port)
