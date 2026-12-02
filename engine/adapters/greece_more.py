"""More Greek and Thessaloniki sources: boards, university career offices, big Thessaloniki employers."""

from __future__ import annotations

import html as html_lib
import re
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Set

from .. import http
from ..model import job_from_jsonld, jobpostings_from_html, make_job, strip_html

THESS = re.compile(r"θεσσαλον|thessalon|ΘΕΣΣΑΛΟΝ|καλαμαρι|πυλαία|pylaia|θέρμη|thermi|εύοσμ|evosmos|νεάπολη|σταυρούπολ|καλοχώρ|kalochori|σίνδο|sindos|περαία|peraia", re.I)
REMOTE = re.compile(r"remote|τηλεργασ|εξ αποστάσεως|από το σπίτι|work from home", re.I)


def _rss_items(xml: str) -> List[Dict]:
    items = []
    for block in re.findall(r"<item>(.*?)</item>", xml, re.S):
        def tag(name: str) -> str:
            m = re.search(rf"<{name}[^>]*>(.*?)</{name}>", block, re.S)
            return re.sub(r"^\s*<!\[CDATA\[|\]\]>\s*$", "", m.group(1).strip(), flags=re.S).strip() if m else ""
        items.append({"title": html_lib.unescape(tag("title")), "link": html_lib.unescape(tag("link")), "description": tag("description"),
                      "content": tag("content:encoded"), "pubDate": tag("pubDate"), "region": tag("region"), "guid": tag("guid")})
    return items


def _detail(url: str, source: str) -> Dict:
    """JSON-LD JobPosting from a detail page, or {} if the page has none."""
    try:
        page = http.text(url, timeout=25)
    except Exception:
        return {}
    for item in jobpostings_from_html(page):
        return job_from_jsonld(item, source=source, url=url)
    return {"_text": strip_html(page)[:8000]}


# --- JobFind.gr (Thessaloniki-based board) --------------------------------------------------------------

def jobfind(known: Set[str], detail_limit: int = 30) -> List[Dict]:
    xml = http.text("https://www.jobfind.gr/rss/rssjobfind_recentads.ashx")
    jobs = []
    fetched = 0
    for item in _rss_items(xml):
        region = item["region"] or item["title"].rsplit(" - ", 1)[-1]
        if not (THESS.search(region) or REMOTE.search(item["title"] + " " + region)):
            continue
        title = re.sub(r"\s+-\s+[^-]+$", "", item["title"]).strip()
        ad_id = item["link"].rstrip("/").rsplit("/", 1)[-1]
        body = strip_html(item["description"])
        job = None
        if ad_id not in known and fetched < detail_limit:
            fetched += 1
            detail = _detail(item["link"], "jobfind")
            if detail.get("title"):
                job = detail
                job["title"] = job["title"] or title
                job["location_raw"] = job.get("location_raw") or "Thessaloniki, Greece"
        if job is None:
            job = make_job(source="jobfind", source_type="board", title=title, company="", url=item["link"], location=f"{region.title()}, Greece",
                           description_text=body, source_job_id=ad_id, date_posted=item["pubDate"])
        job["source"], job["source_type"] = "jobfind", "board"
        job["extra"]["board_id"] = ad_id
        jobs.append(job)
    return jobs


# --- University career offices (WordPress feeds and pages) ---------------------------------------------

def wordpress_feed(source: str, label: str, url: str, pages: int = 3) -> List[Dict]:
    """Career-office job feeds. Titles are usually 'Employer_ Role'."""
    jobs = []
    for page in range(1, pages + 1):
        try:
            xml = http.text(url + (f"?paged={page}" if page > 1 else ""), timeout=30)
        except Exception:
            if page == 1:
                raise
            break
        items = _rss_items(xml)
        for item in items:
            company, _, role = item["title"].partition("_ ")
            if not role:
                company, role = "", item["title"]
            body = strip_html(item["content"] or item["description"])
            place = "Thessaloniki, Greece" if THESS.search(role + " " + body[:3000]) else "Greece"
            jobs.append(make_job(source=source, source_type="board", title=role.strip(), company=company.strip(), url=item["link"], location=place,
                                 description_text=body, source_job_id=item["guid"] or item["link"], date_posted=item["pubDate"], extra={"via": label}))
        if len(items) < 10:
            break
    return jobs


def uom_career(known: Set[str], detail_limit: int = 15) -> List[Dict]:
    jobs = []
    fetched = 0
    for listing in ("https://careerservices.uom.gr/ergasia/theseis-ergasias", "https://careerservices.uom.gr/ergasia/theseis-ergasias-se-diethneis-organismoys"):
        abroad = "diethneis" in listing
        page = http.text(listing, check_robots=True)
        for href in dict.fromkeys(re.findall(r'href="(https://careerservices\.uom\.gr/(\d{5,})-[^"]+)"', page)):
            url, ad_id = href
            if ad_id in known or fetched >= detail_limit:
                continue
            fetched += 1
            try:
                detail = http.text(url, check_robots=True, timeout=25)
            except Exception:
                continue
            title = re.search(r"<title[^>]*>(.*?)(?:\s*[-|–]\s*[^-|–<]*)?</title>", detail, re.S) or re.search(r"<h1[^>]*>(.*?)</h1>", detail, re.S)
            text = strip_html(re.sub(r"(?is)<(header|nav|footer)\b.*?</\1>", " ", detail))
            start = text.find(strip_html(title.group(1))) if title else 0
            body = text[max(0, start): start + 6000]
            name = strip_html(title.group(1)) if title else url.rsplit("/", 1)[-1]
            job = make_job(source="uom-career", source_type="board", title=name, company="", url=url,
                           location="Thessaloniki, Greece" if THESS.search(name + " " + body[:2500]) else ("International organisation, abroad" if abroad else "Greece"), description_text=body, source_job_id=ad_id,
                           extra={"via": "University of Macedonia career office", "board_id": ad_id})
            jobs.append(job)
    return jobs


# --- xe.gr (Χρυσή Ευκαιρία): sitemap of listings, Thessaloniki only -------------------------------------

def xe_jobs(known: Set[str], days: int = 10, detail_limit: int = 40) -> List[Dict]:
    xml = http.text("https://www.xe.gr/sitemap/jobs/listings", timeout=60)
    since = (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()
    jobs = []
    fetched = 0
    for loc, lastmod in re.findall(r"<loc>(.*?)</loc>\s*(?:<lastmod>(.*?)</lastmod>)?", xml, re.S):
        decoded = urllib.parse.unquote(loc)
        if (lastmod or "9999")[:10] < since or not THESS.search(decoded):
            continue
        ad_id = re.sub(r"\W+", "", decoded.rstrip("/").rsplit("/", 1)[-1])[-60:]
        if ad_id in known or fetched >= detail_limit:
            continue
        fetched += 1
        detail = _detail(loc, "xe")
        if not detail.get("title"):
            continue
        detail["source"], detail["source_type"] = "xe", "board"
        detail["location_raw"] = detail.get("location_raw") or "Thessaloniki, Greece"
        detail["extra"]["board_id"] = ad_id
        jobs.append(detail)
    return jobs


# --- Europe Language Jobs (language-speaker roles) ------------------------------------------------------

def europe_language_jobs() -> List[Dict]:
    jobs: Dict[str, Dict] = {}
    for path in ("jobs-in-thessaloniki", "jobs-with-dutch-in-greece", "jobs-with-english-in-thessaloniki"):
        try:
            data = http.get_json(f"https://www.europelanguagejobs.com/api/{path}?latests=false&autoApply=false&_mode=all&_platform=desktop&_minisite=false", check_robots=True)
        except Exception:
            continue
        for row in ((data.get("jobs") or {}).get("data") or []):
            city = (row.get("city") or {}).get("name") or ""
            place = ", ".join(filter(None, [city, (row.get("country") or {}).get("name")]))
            category = (row.get("category") or {}).get("name") or ""
            languages = ", ".join(f"{l.get('name')} ({l.get('level_string')})" for l in row.get("languages") or [])
            job = make_job(
                source="europelanguagejobs", source_type="board", title=row.get("title") or "", company=(row.get("company") or {}).get("name") or "",
                url="https://www.europelanguagejobs.com" + (row.get("url") or ""), location=place,
                description_text=f"Category: {category}. Languages: {languages}. {strip_html(row.get('description') or row.get('short_description') or '')}",
                source_job_id=str(row.get("id")), date_posted=row.get("published_at") or row.get("created_at") or "",
                work_mode="remote" if row.get("remote") else ("hybrid" if row.get("hybrid") else ""),
            )
            jobs[job["id"]] = job
    return list(jobs.values())


# --- Deloitte Central Mediterranean (Avature), Thessaloniki office ---------------------------------------

def deloitte_thessaloniki(known: Set[str], detail_limit: int = 20) -> List[Dict]:
    found: Dict[str, str] = {}
    for offset in range(0, 156, 12):
        page = http.text(f"https://deloittecm.avature.net/en_US/careers/SearchJobs/?search=Thessaloniki&jobRecordsPerPage=12&jobOffset={offset}", timeout=40)
        links = re.findall(r'href="(https://deloittecm\.avature\.net/en_US/careers/JobDetail/[^"]+/(\d+))"[^>]*>\s*([^<]{5,200}?)\s*</a>', page)
        for url, job_id, title in links:
            found.setdefault(job_id, (url, html_lib.unescape(title.strip())))
        if len(links) < 12:
            break
    jobs = []
    fetched = 0
    for job_id, (url, title) in found.items():
        if "thessaloniki" not in title.lower() and "θεσσαλον" not in title.lower():
            continue
        body = ""
        if job_id not in known and fetched < detail_limit:
            fetched += 1
            try:
                body = strip_html(http.text(url, timeout=30))
                body = body[body.find(title[:30]):][:8000] if title[:30] in body else body[:8000]
            except Exception:
                pass
        jobs.append(make_job(source="deloitte-cm", source_type="ats", title=re.sub(r"\s*@\s*Thessaloniki.*$", "", title), company="Deloitte Greece",
                             url=url, location="Thessaloniki, Greece", description_text=body or title, source_job_id=job_id, extra={"board_id": job_id}))
    return jobs


# --- SuccessFactors RSS (EY, Vodafone, ...) --------------------------------------------------------------

def successfactors_rss(host: str, company: str, keywords: str, locale: str = "en_US") -> List[Dict]:
    xml = http.text(f"https://{host}/services/rss/job/?locale={locale}&keywords={urllib.parse.quote(keywords)}", timeout=40)
    jobs = []
    for item in _rss_items(xml):
        place = re.search(r"\(([^()]*)\)\s*$", item["title"])
        title = re.sub(r"\s*\([^()]*\)\s*$", "", item["title"])
        jobs.append(make_job(source=f"sf:{host.split('.')[-2]}", source_type="ats", title=title, company=company, url=item["link"],
                             location=place.group(1) if place else keywords, description_html=item["description"], source_job_id=item["guid"] or item["link"],
                             date_posted=item["pubDate"], extra={"ats": "successfactors"}))
    return jobs
