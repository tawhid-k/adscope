#!/usr/bin/env python3
"""
Facebook Ad Library Caption Analyzer
Fetches ad captions from the FB Ad Library GraphQL API (no auth required)
and generates a competitive intelligence report using Claude.
"""

import re
import os
import sys
import json
import time
import argparse
import urllib.parse
import urllib.request
from datetime import datetime


# ─────────────────────────────────────────────
# STAGE 1 — FETCH
# ─────────────────────────────────────────────

#GRAPHQL_URL = "https://www.facebook.com/api/graphql/"
GRAPHQL_URL = os.getenv("FB_PROXY_URL", "https://www.facebook.com/api/graphql/")

# Stable until Facebook redeploys (typically weeks). Override with FB_DOC_ID env var.
import os as _os
DEFAULT_DOC_ID = _os.environ.get("FB_DOC_ID", "25987067537594875")

BASE_HEADERS = {
    "Content-Type": "application/x-www-form-urlencoded",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Origin": "https://www.facebook.com",
    "Referer": "https://www.facebook.com/ads/library/",
    "X-ASBD-ID": "129477",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Dest": "empty",
}






def build_search_params(query: str, country: str) -> dict:
    """Build GraphQL search parameters from a query string and country code."""
    return {
        "queryString": query,
        "countries": [country.upper()],
        "activeStatus": "active",
        "adType": "ALL",
        "mediaType": "all",
        "searchType": "keyword_unordered",
        "sortMode": "SORT_BY_TOTAL_IMPRESSIONS",
        "sortDirection": "DESCENDING",
    }


def fetch_ads_page(params: dict, doc_id: str, lsd: str, cursor: str = None, page_size: int = 30) -> dict:
    """Make a single GraphQL request and return raw JSON response."""
    variables = {
        "activeStatus": params["activeStatus"],
        "adType": params["adType"],
        "bylines": [],
        "contentLanguages": [],
        "countries": params["countries"],
        "cursor": cursor,
        "excludedIDs": None,
        "first": page_size,
        "isTargetedCountry": False,
        "location": None,
        "mediaType": params["mediaType"],
        "multiCountryFilterMode": None,
        "pageIDs": [],
        "potentialReachInput": None,
        "publisherPlatforms": [],
        "queryString": params["queryString"],
        "regions": None,
        "searchType": params["searchType"],
        "sessionID": "aaaaaaaa-0000-0000-0000-aaaaaaaaaaaa",
        "sortData": {
            "direction": params["sortDirection"],
            "mode": params["sortMode"],
        },
        "source": None,
        "startDate": None,
        "v": "23e76e",
        "viewAllPageID": "0",
    }

    post_data = {
        "av": "0",
        "__user": "0",
        "__a": "1",
        "__req": "1",
        "fb_api_req_friendly_name": "AdLibrarySearchPaginationQuery",
        "variables": json.dumps(variables),
        "doc_id": doc_id,
        "server_timestamps": "true",
    }
    if lsd:
        post_data["lsd"] = lsd

    # Facebook validates the LSD token as both a POST body field AND the X-FB-LSD header
    headers = dict(BASE_HEADERS)
    if lsd:
        headers["X-FB-LSD"] = lsd

    payload = urllib.parse.urlencode(post_data).encode("utf-8")
    req = urllib.request.Request(GRAPHQL_URL, data=payload, headers=headers, method="POST")

    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def extract_ads_from_response(response: dict) -> list:
    """Pull relevant fields from a single API response page."""
    ads = []
    try:
        edges = response["data"]["ad_library_main"]["search_results_connection"]["edges"]
    except (KeyError, TypeError):
        return ads

    for edge in edges:
        node = edge.get("node", {})
        for result in node.get("collated_results", []):
            snapshot = result.get("snapshot", {})
            body = snapshot.get("body", {})
            caption = body.get("text", "").strip() if isinstance(body, dict) else ""

            if not caption:
                continue

            ads.append({
                "ad_archive_id": result.get("ad_archive_id"),
                "page_name": snapshot.get("page_name", "Unknown"),
                "caption": caption,
                "title": snapshot.get("title", ""),
                "cta_text": snapshot.get("cta_text", ""),
                "is_active": result.get("is_active", False),
                "start_date": result.get("start_date"),
                "platforms": result.get("publisher_platform", []),
                "impressions": result.get("impressions"),
                "videos": [
                    v.get("video_hd_url") or v.get("video_sd_url") or v.get("video_preview_image_url")
                    for v in snapshot.get("videos", [])
                    if v
                ],
            })

    return ads


def fetch_all_ads(query: str, country: str, doc_id: str, lsd: str = "", max_ads: int = 100, delay: float = 1.0) -> list:
    """Stage 1 — Paginate through all results and collect ads with captions."""
    params = build_search_params(query, country)
    print(f"\nFetching ads for: '{params['queryString']}' in {params['countries']}")
    print(f"Using doc_id: {doc_id}")

    all_ads = []
    cursor = None
    page = 1

    while len(all_ads) < max_ads:
        print(f"  -> Page {page} (collected so far: {len(all_ads)})...", end=" ", flush=True)

        try:
            response = fetch_ads_page(params, doc_id, lsd, cursor=cursor)
        except urllib.request.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            print(f"\nHTTP {e.code} error: {body[:400]}")
            break
        except Exception as e:
            print(f"\nRequest failed: {e}")
            break

        page_ads = extract_ads_from_response(response)
        all_ads.extend(page_ads)
        print(f"got {len(page_ads)} ads with captions.")

        try:
            page_info = response["data"]["ad_library_main"]["search_results_connection"]["page_info"]
            has_next = page_info.get("has_next_page", False)
            cursor = page_info.get("end_cursor")
        except (KeyError, TypeError):
            break

        if not has_next or not cursor:
            print("  -> No more pages.")
            break

        page += 1
        time.sleep(delay)

    print(f"\nTotal ads with captions fetched: {len(all_ads)}\n")
    return all_ads[:max_ads]


# ─────────────────────────────────────────────
# STAGE 2 — EXTRACT & FORMAT
# ─────────────────────────────────────────────

def format_captions_for_analysis(ads: list) -> str:
    """Stage 2 — Format collected ad data into a clean readable block."""
    lines = []
    for i, ad in enumerate(ads, 1):
        lines.append(f"--- Ad #{i} ---")
        lines.append(f"Page: {ad['page_name']}")
        if ad.get("title"):
            lines.append(f"Title: {ad['title']}")
        if ad.get("cta_text"):
            lines.append(f"CTA: {ad['cta_text']}")
        imp = ad.get("impressions")
        if imp:
            lower = imp.get("lower_bound", "?")
            upper = imp.get("upper_bound", "?")
            lines.append(f"Impressions: {lower} – {upper}")
        videos = [v for v in ad.get("videos", []) if v]
        if videos:
            lines.append("Videos:")
            for url in videos:
                lines.append(f"  {url}")
        lines.append(f"Caption:\n{ad['caption']}")
        lines.append("")
    return "\n".join(lines)


# ─────────────────────────────────────────────
# STAGE 3 — ANALYZE WITH CLAUDE (commented out until API key available)
# ─────────────────────────────────────────────

# ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
# CLAUDE_MODEL = "claude-sonnet-4-20250514"
#
# def analyze_with_claude(captions_text: str, query: str, api_key: str) -> str:
#     system_prompt = """You are a senior marketing strategist and competitive intelligence analyst.
# You analyze Facebook ad copy and produce clear, actionable reports."""
#
#     user_prompt = f"""Analyze these Facebook ad captions for keyword: "{query}"
# Produce a report covering:
# 1. Overall Messaging Themes
# 2. Emotional Triggers
# 3. Offers & Hooks
# 4. CTA Patterns
# 5. Content Style
# 6. Standout Ads
# 7. Strategic Gaps
# 8. Recommended Actions (3 specific ones)
#
# {captions_text}"""
#
#     payload = json.dumps({
#         "model": CLAUDE_MODEL,
#         "max_tokens": 2000,
#         "system": system_prompt,
#         "messages": [{"role": "user", "content": user_prompt}],
#     }).encode("utf-8")
#
#     headers = {
#         "Content-Type": "application/json",
#         "x-api-key": api_key,
#         "anthropic-version": "2023-06-01",
#     }
#
#     req = urllib.request.Request(ANTHROPIC_API_URL, data=payload, headers=headers, method="POST")
#     with urllib.request.urlopen(req, timeout=60) as resp:
#         data = json.loads(resp.read().decode("utf-8"))
#         return data["content"][0]["text"]


# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Analyze Facebook Ad Library captions"
    )
    parser.add_argument(
        "--doc-id", required=True,
        help="Facebook GraphQL doc_id. Get from DevTools > Network > graphql request > Payload > doc_id"
    )
    parser.add_argument(
        "--lsd", required=False, default="",
        help="Facebook lsd token (optional). Get from DevTools > Network > graphql request > Payload > lsd"
    )
    parser.add_argument("--api-key", required=False, help="Anthropic API key (for LLM analysis, not needed now)")
    parser.add_argument("--max-ads", type=int, default=3, help="Max ads to fetch (default: 3)")
    parser.add_argument("--output", help="Save captions to a text file (optional)")
    args = parser.parse_args()

    query = input("Enter search keyword (e.g. company name): ").strip()
    country = input("Enter country code (e.g. BD, US, GB): ").strip()

    if not query or not country:
        print("Error: keyword and country code are required.")
        sys.exit(1)

    # Stage 1 — Fetch
    ads = fetch_all_ads(query, country, doc_id=args.doc_id, lsd=args.lsd, max_ads=args.max_ads)

    if not ads:
        print("No ads with captions found. Try a different keyword or country code.")
        sys.exit(1)

    # Stage 2 — Extract & Print
    captions_text = format_captions_for_analysis(ads)
    print(f"Extracted captions from {len(ads)} ads.\n")
    print(captions_text)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(captions_text)
        print(f"\nCaptions saved to: {args.output}")

    # Stage 3 — uncomment when API key is ready
    # params = parse_ad_library_url(args.url)
    # report = analyze_with_claude(captions_text, params["queryString"], args.api_key)
    # print(report)


if __name__ == "__main__":
    main()