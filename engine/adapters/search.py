"""Optional web-search discovery. Search results are leads, never confirmed openings."""

from __future__ import annotations

import os
import re
import urllib.parse
from typing import Dict, List

from .. import http

QUERIES = [
    '"Thessaloniki" "project assistant"', '"Thessaloniki" "programme assistant"', '"Thessaloniki" "administrative coordinator"',
    '"Thessaloniki" "operations coordinator" English', '"Thessaloniki" "environmental project" careers', '"Thessaloniki" "research assistant" project',
    '"Θεσσαλονίκη" "διοικητική υποστήριξη" Αγγλικά', '"Θεσσαλονίκη" "βοηθός έργου"', '"Θεσσαλονίκη" "ευρωπαϊκά προγράμματα" θέση',
    '"Θεσσαλονίκη" "ερευνητικό έργο" θέση εργασίας', '"remote Europe" Dutch immigration coordinator', '"remote EMEA" executive assistant',
    '"remote" "Greece" "project coordinator" sustainability', 'site:boards.greenhouse.io Thessaloniki', 'site:jobs.lever.co Thessaloniki',
    'site:jobs.ashbyhq.com Greece remote operations', 'site:apply.workable.com Thessaloniki assistant',
]


GREECE_QUERIES = [
    '"Θεσσαλονίκη" (γραμματεία OR "διοικητική υποστήριξη" OR "βοηθός έργου") -site:facebook.com -site:instagram.com -site:youtube.com',
    '"Thessaloniki" ("project assistant" OR "administrative assistant" OR "office administrator") (vacancy OR hiring) -site:facebook.com -site:instagram.com -site:linkedin.com',
    'site:skywalker.gr Θεσσαλονίκη (assistant OR coordinator OR γραμματεία OR διοικητικ)',
    'site:kariera.gr Θεσσαλονίκη (assistant OR coordinator OR γραμματεία OR operations)',
    '"Θεσσαλονίκη" "πρόσκληση εκδήλωσης ενδιαφέροντος" (διοικητικ OR έργου OR γραμματεία) 2026 -site:facebook.com',
]

# Sites that refuse automated readers but are indexed by Google. Their results become leads built from
# the search result itself (title, company, place); the card says so and links to the original.
LEAD_QUERIES = [
    'site:linkedin.com/jobs/view Thessaloniki (assistant OR coordinator OR administrator OR officer OR associate)',
    'site:linkedin.com/jobs/view Thessaloniki (English OR Dutch) (operations OR project OR office OR HR)',
    'site:linkedin.com/jobs/view Greece remote (Dutch OR "global mobility" OR immigration OR "executive assistant")',
    'site:linkedin.com/jobs/view (EMEA OR Europe) remote ("immigration coordinator" OR "mobility coordinator" OR "relocation coordinator")',
    'site:gr.indeed.com Θεσσαλονίκη (assistant OR coordinator OR administrator OR "back office")',
    'site:glassdoor.com Thessaloniki (assistant OR coordinator OR administrator) job',
    'site:jobfind.gr Θεσσαλονίκη (assistant OR coordinator OR γραμματεία OR "back office")',
    '"Thessaloniki" "Dutch speaking" (back office OR administrator OR coordinator OR "account")',
    '"Thessaloniki" ("sustainability" OR "environmental") (assistant OR coordinator OR officer) job 2026',
    '"Thessaloniki" (NGO OR "non-profit") ("programme assistant" OR "project officer" OR "admin") vacancy',
    'site:deloittecm.avature.net Thessaloniki (assistant OR consultant OR analyst OR coordinator)',
    'site:careers.ey.com Thessaloniki',
]


def lead_from_result(result: Dict, query: str) -> Dict:
    """Turn a search result from a site we cannot read into title, company and place."""
    url = result.get("url") or ""
    title = re.sub(r"\s*[|\-–]\s*(LinkedIn|Indeed\.com|Indeed|Glassdoor|JobFind\.gr|Kariera\.gr)\s*$", "", result.get("title") or "").strip()
    company, place = "", ""
    hiring = re.match(r"(.+?) hiring (.+?) in (.+)$", title)
    if hiring:
        company, title, place = hiring.group(1).strip(), hiring.group(2).strip(), hiring.group(3).strip()
    else:
        parts = re.split(r"\s+[-–]\s+", title)
        if len(parts) >= 3:
            title, company, place = parts[0], parts[1], parts[2]
        elif len(parts) == 2:
            title, place = parts
    place = re.sub(r"\s*\.\.\.$", "", place)
    return {"url": url, "title": title[:180], "company": company[:100], "location": place[:120] or ("Thessaloniki, Greece" if "thessalon" in query.lower() or "θεσσαλον" in query.lower() else "Greece"),
            "snippet": result.get("snippet") or result.get("description") or "", "date": result.get("date") or "", "query": query}


def site_search_url(result: Dict) -> str:
    """A link that opens the listing's own site searched for this title, for results we may not follow."""
    lead = lead_from_result(result, result.get("query", ""))
    words = " ".join(x for x in (lead["title"], lead["company"]) if x)
    query = result.get("query", "")
    place = "Thessaloniki" if re.search(r"thessalon|θεσσαλον", query, re.I) else "Greece"
    if "linkedin.com" in query:
        return "https://www.linkedin.com/jobs/search/?" + urllib.parse.urlencode({"keywords": words, "location": place})
    if "indeed.com" in query:
        return "https://gr.indeed.com/jobs?" + urllib.parse.urlencode({"q": words, "l": place})
    if "glassdoor" in query:
        return "https://www.glassdoor.com/Job/jobs.htm?" + urllib.parse.urlencode({"sc.keyword": words})
    if "jobfind.gr" in query:
        return "https://www.jobfind.gr/JobAds/all/Thessaloniki/GR/Theseis_Ergasias?" + urllib.parse.urlencode({"keywords": words})
    return "https://www.google.com/search?" + urllib.parse.urlencode({"q": f'"{lead["title"]}" {lead["company"]} {place}'.strip()})


def relative_date(value: str) -> str:
    """Google's '3 days ago' or 'Nov 28, 2026' as an ISO date."""
    from datetime import datetime, timedelta, timezone
    value = (value or "").strip().lower()
    now = datetime.now(timezone.utc).date()
    match = re.match(r"(\d+)\s+(minute|hour|day|week|month)s?\s+ago", value)
    if match:
        n, unit = int(match.group(1)), match.group(2)
        days = {"minute": 0, "hour": 0, "day": n, "week": 7 * n, "month": 30 * n}[unit]
        return (now - timedelta(days=days)).isoformat()
    for fmt in ("%b %d, %Y", "%d %b %Y"):
        try:
            return datetime.strptime(value.title(), fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def enabled() -> bool:
    return bool(os.environ.get("SERPER_API_KEY") or os.environ.get("BRAVE_API_KEY"))


def serper(limit_queries: int = 2, offset: int = 0, queries: List[str] = None, recency: str = "qdr:m") -> List[Dict]:
    """Google results via Serper. Each query costs one credit, so callers rotate a few queries per run."""
    key = os.environ.get("SERPER_API_KEY")
    if not key:
        return []
    pool = queries or GREECE_QUERIES
    leads = []
    chosen = pool[offset % len(pool):] + pool[: offset % len(pool)]
    for query in chosen[:limit_queries]:
        data = http.post_json(
            "https://google.serper.dev/search",
            {"q": query, "gl": "gr", "hl": "en" if "site:linkedin" in query or "site:glassdoor" in query else "el", "num": 10, "tbs": recency},
            headers={"X-API-KEY": key}, check_robots=False,
        )
        for result in data.get("organic") or []:
            leads.append({"url": result.get("link"), "title": result.get("title"), "query": query, "snippet": result.get("snippet", ""), "date": result.get("date", "")})
    return leads


def brave(limit_queries: int = 6, offset: int = 0) -> List[Dict]:
    key = os.environ.get("BRAVE_API_KEY")
    if not key:
        return []
    leads = []
    chosen = QUERIES[offset % len(QUERIES):] + QUERIES[: offset % len(QUERIES)]
    for query in chosen[:limit_queries]:
        url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": query, "count": 10, "freshness": "pw"})
        data = http.get_json(url, headers={"X-Subscription-Token": key, "Accept": "application/json"}, check_robots=False)
        for result in (data.get("web") or {}).get("results") or []:
            leads.append({"url": result.get("url"), "title": result.get("title"), "query": query, "snippet": result.get("description", "")})
    return leads
