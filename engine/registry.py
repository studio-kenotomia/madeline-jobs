"""Every automated source, how often it runs, and how it is called."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, List

from . import crypto, http
from .adapters import ats, boards, greece_more, greek, intl, pages, search

ROOT = Path(__file__).resolve().parent.parent
RELAY_URL = "https://raw.githubusercontent.com/studio-kenotomia/madeline-jobs/mac-relay/feed.enc"


def relay() -> List[Dict]:
    """Jobs the Mac fetched from sites that refuse GitHub's servers. Stale feeds raise so nothing gets closed."""
    blob = http.text(RELAY_URL + f"?t={datetime.now().timestamp():.0f}", check_robots=False)
    feed = crypto.decrypt_json(os.environ.get("DASH_KEY", ""), blob)
    at = datetime.fromisoformat(feed["at"])
    if datetime.now(timezone.utc) - at > timedelta(hours=6):
        raise RuntimeError(f"Mac relay is stale (last update {feed['at'][:16]} UTC). The Mac has been off or asleep.")
    return feed["jobs"]


def companies() -> List[Dict]:
    return json.loads((ROOT / "data" / "companies.json").read_text())


def build() -> List[Dict]:
    sources: List[Dict] = []

    def add(source_id: str, label: str, minutes: int, fn: Callable, kind: str = "ats", note: str = "") -> None:
        sources.append({"id": source_id, "label": label, "interval": minutes, "fn": fn, "kind": kind, "note": note})

    for company in companies():
        kind, token, name = company["ats"], company["token"], company["name"]
        if kind == "greenhouse":
            add(f"greenhouse:{token}", name, 20, lambda ctx, t=token, n=name: ats.greenhouse(t, n))
        elif kind == "lever":
            add(f"lever:{token}", name, 40 if token == "jobgether" else 20, lambda ctx, t=token, n=name: ats.lever(t, n))
        elif kind == "ashby":
            add(f"ashby:{token}", name, 20, lambda ctx, t=token, n=name: ats.ashby(t, n))
        elif kind == "smartrecruiters":
            add(f"smartrecruiters:{token}", name, 20, lambda ctx, t=token, n=name: ats.smartrecruiters(t, n))
        elif kind == "workday":
            wid = f"workday:{token}" if not any(x["id"] == f"workday:{token}" for x in sources) else f"workday:{token}:{company['site'].lower()}"
            add(wid, name, 60, lambda ctx, c=company: ats.workday(c["token"], c["site"], c["host"], c["name"], c.get("search", ""), facets=c.get("facets")))
        elif kind == "workable":
            add(f"workable:{token}", name, 60, lambda ctx, t=token, n=name: ats.workable_account(t, n))
        elif kind == "recruitee":
            add(f"recruitee:{token}", name, 60, lambda ctx, t=token, n=name: ats.recruitee(t, n))
        elif kind == "personio":
            add(f"personio:{token}", name, 60, lambda ctx, t=token, n=name: ats.personio(t, n))
        elif kind == "manatal":
            add(f"manatal:{token}", name, 60, lambda ctx, c=company: ats.manatal(c["token"], c["name"], c.get("location", "Thessaloniki, Greece")), kind="page")

    add("workable-search", "Workable job search (Thessaloniki, Greece, remote)", 20, lambda ctx: boards.workable_search(), kind="board")
    add("remotive", "Remotive", 60, lambda ctx: boards.remotive(), kind="board")
    add("jobicy", "Jobicy", 60, lambda ctx: boards.jobicy(), kind="board")
    add("arbeitnow", "Arbeitnow", 120, lambda ctx: boards.arbeitnow(), kind="board")
    add("remoteok", "Remote OK", 60, lambda ctx: boards.remoteok(), kind="board")
    add("himalayas", "Himalayas", 60, lambda ctx: boards.himalayas(), kind="board")
    add("weworkremotely", "We Work Remotely", 60, lambda ctx: boards.weworkremotely(), kind="board")
    add("workingnomads", "Working Nomads", 120, lambda ctx: boards.workingnomads(), kind="board")
    add("kariera", "Kariera.gr (office categories)", 40, lambda ctx: greek.kariera(ctx.get("known", set())), kind="board")
    add("skywalker", "Skywalker.gr", 40, lambda ctx: greek.skywalker(), kind="board", note="Read through the cloud relay because Skywalker blocks GitHub's servers.")
    add("dypa", "DYPA Hot Jobs (public employment service)", 180, lambda ctx: greek.dypa_hotjobs(), kind="public", note="Read through the cloud relay because DYPA times out from GitHub's servers.")
    # Greece and Thessaloniki, added 2 Dec 2026
    add("jobfind", "JobFind.gr (Thessaloniki ads)", 30, lambda ctx: greece_more.jobfind(ctx.get("known", set())), kind="board")
    add("xe", "xe.gr / Χρυσή Ευκαιρία (Thessaloniki ads)", 60, lambda ctx: greece_more.xe_jobs(ctx.get("known", set())), kind="board")
    add("auth-career", "AUTH career office job feed", 60, lambda ctx: greece_more.wordpress_feed("auth-career", "Aristotle University career office", "https://career.auth.gr/jobs/feed/"), kind="board")
    add("ihu-career", "International Hellenic University career office", 180, lambda ctx: greece_more.wordpress_feed("ihu-career", "IHU career office", "https://career.ihu.gr/efkairies/feed/", pages=1), kind="board")
    add("uom-career", "University of Macedonia career office", 120, lambda ctx: greece_more.uom_career(ctx.get("known", set())), kind="board")
    add("rc-auth", "AUTH research committee: project staff calls", 180, lambda ctx: pages.html_announcements("rc-auth", "Aristotle University (ELKE / Research Committee)", "https://rc.auth.gr/proskliseis-gia-apasholisi-se-erga", "Thessaloniki, Greece", r"/proskliseis-gia-apasholisi-se-erga/\d+"), kind="public")
    add("europelanguagejobs", "Europe Language Jobs (Thessaloniki, Dutch in Greece)", 120, lambda ctx: greece_more.europe_language_jobs(), kind="board")
    # International, EU and UN, added 2 Dec 2026
    add("eures", "EURES, EU job portal (Thessaloniki and remote in Greece)", 120, lambda ctx: intl.eures(), kind="public")
    add("oracle:iom", "IOM, UN Migration (Thessaloniki and home-based)", 60, lambda ctx: intl.oracle_hcm("fa-evlj-saasfaprod1.fa.ocs.oraclecloud.com", "CX_1001", "IOM (UN Migration)"), kind="ats")
    add("oracle:undp", "UNDP / UNV (home-based)", 180, lambda ctx: intl.oracle_hcm("estm.fa.em2.oraclecloud.com", "CX_1", "UNDP"), kind="ats")
    add("un-careers", "UN Secretariat careers (home-based)", 180, lambda ctx: intl.un_careers(), kind="ats")
    add("remote-rocketship", "Remote Rocketship (remote jobs open to Greece)", 120, lambda ctx: intl.remote_rocketship(), kind="board")
    add("80000hours", "80,000 Hours job board (remote, junior)", 240, lambda ctx: intl.eighty_thousand_hours(), kind="board")
    add("euaa", "EUAA, EU Agency for Asylum vacancies", 360, lambda ctx: intl.eu_agency_page("euaa", "EUAA (EU Agency for Asylum)", "https://careers.euaa.europa.eu/", "Greece (EU Agency for Asylum; check the duty station)"), kind="page")
    add("diavgeia", "Diavgeia public notices (Thessaloniki universities, CERTH, region, city)", 180, lambda ctx: greek.diavgeia(), kind="public")
    add("cedefop", "Cedefop, EU agency in Thessaloniki", 120, lambda ctx: pages.cedefop(), kind="page")
    add("euraxess", "EURAXESS research jobs in Greece", 180, lambda ctx: pages.euraxess(ctx.get("known", set())), kind="page")
    add("bstdb", "Black Sea Trade and Development Bank", 180, lambda ctx: pages.bstdb(), kind="page")
    add("certh", "CERTH project positions", 180, lambda ctx: pages.certh(), kind="page")
    add("isea", "iSea careers", 120, lambda ctx: pages.isea(), kind="page")
    add("ekby", "EKBY calls", 180, lambda ctx: pages.html_announcements("ekby", "EKBY / Goulandris", "https://ekby.gr/news/prokirikseis-proskliseis/", "Thermi, Thessaloniki", r"prosklisi|proslipsi|θέσ"), kind="page")
    add("afs", "American Farm School / Perrotis", 180, lambda ctx: pages.html_announcements("afs", "American Farm School", "https://afs.edu.gr/en/human-resources/", "Thessaloniki, Greece", r"opening|position|vacanc|θέση|officer|assistant|coordinator", r"faculty|lecturer|teacher|professor"), kind="page")
    if search.enabled():
        add("web-search", "Web search, Greece and Thessaloniki", 360, lambda ctx: web_search(ctx), kind="search", note="Two Google searches every six hours. Each result is read on the original page before it counts.")
        add("search-leads", "LinkedIn, Indeed, Glassdoor and JobFind through Google", 240, lambda ctx: search_leads(ctx), kind="search", note="Three Google searches every four hours on sites that refuse automated readers. Cards are built from the search result.")
    return sources


def web_search(ctx: Dict) -> List[Dict]:
    from .model import job_from_jsonld, jobpostings_from_html
    offset = int(datetime.now(timezone.utc).timestamp() // 43200)
    leads = search.serper(limit_queries=2, offset=offset) or search.brave(limit_queries=2, offset=offset)
    jobs = []
    for lead in leads:
        url = lead.get("url") or ""
        if not url or not http.public_url(url) or any(host in url for host in ("facebook.com", "instagram.com", "tiktok.com", "youtube.com", "linkedin.com", "twitter.com")):
            continue
        try:
            page = http.text(url, timeout=20)
        except Exception:
            continue
        for item in jobpostings_from_html(page)[:1]:
            job = job_from_jsonld(item, source="web-search", url=url)
            job["extra"]["found_by_query"] = lead.get("query")
            jobs.append(job)
    return jobs


def search_leads(ctx: Dict) -> List[Dict]:
    """Jobs on LinkedIn, Indeed, Glassdoor and JobFind, found through Google's index of them."""
    from .model import make_job
    offset = int(datetime.now(timezone.utc).timestamp() // 14400) * 3
    jobs = []
    results = search.serper(limit_queries=3, offset=offset, queries=search.LEAD_QUERIES, recency="qdr:w")
    for result in results:
        url = result.get("url") or ""
        if "google.com/goto" in url or "google.com/url" in url:
            # Search results now come as Google redirect links, which robots.txt says not to follow.
            # Link the card to a search on the original site for this exact title instead.
            url = search.site_search_url(result)
        elif not re.search(r"linkedin\.com/jobs/view/|indeed\.com/(viewjob|rc/clk|m/basecamp/viewjob)|glassdoor\.[a-z.]+/(job-listing|Job/)|jobfind\.gr/JobAd|kariera\.gr/(en/)?jobs/|skywalker\.gr/el/aggelia-ergasias/|workable\.com|lever\.co|greenhouse\.io|europelanguagejobs|myworkdayjobs|avature\.net|careers\.ey\.com", url):
            continue
        result = dict(result, url=url)
        lead = search.lead_from_result(result, result.get("query", ""))
        if not lead["title"] or re.search(r"^\d+\+? .*jobs? in|jobs in |θέσεις εργασίας σε", lead["title"], re.I):
            continue
        site = re.search(r"https?://(?:[a-z]+\.)?([a-z0-9-]+)\.", url)
        jobs.append(make_job(
            source="search-leads", source_type="lead", title=lead["title"], company=lead["company"], url=url, location=lead["location"],
            description_text=f"{lead['snippet']}\n\nFound through Google on {site.group(1).title() if site else 'the web'}. The full advert is on the original page.",
            source_job_id=re.sub(r"[#].*$", "", url) if "search" in url or "jobs?" in url else re.sub(r"[?#].*$", "", url), date_posted=search.relative_date(lead["date"]),
            extra={"found_by_query": lead["query"], "lead": True},
        ))
    if not jobs:
        sample = "; ".join((r.get("url") or "")[:70] for r in results[:3])
        raise RuntimeError(f"Google returned {len(results)} results for this round and none were job pages. {sample}")
    return jobs


MANUAL_WATCHES = [
    {"name": "LinkedIn, Thessaloniki office roles", "url": "https://www.linkedin.com/jobs/search/?keywords=%22project%20assistant%22%20OR%20%22administrative%22%20OR%20%22coordinator%22%20OR%20%22executive%20assistant%22&location=Thessaloniki%2C%20Greece&f_TPR=r86400", "why": "LinkedIn's robots.txt blocks crawlers, so this is a one-tap search."},
    {"name": "LinkedIn, remote Europe", "url": "https://www.linkedin.com/jobs/search/?keywords=%22executive%20assistant%22%20OR%20%22operations%20coordinator%22%20OR%20%22immigration%20coordinator%22&location=European%20Economic%20Area&f_WT=2&f_TPR=r86400", "why": "Check that Greece is allowed before applying."},
    {"name": "Glassdoor", "url": "https://www.glassdoor.com/Job/thessaloniki-administrative-assistant-jobs-SRCH_IL.0,12_IC2516514_KO13,38.htm", "why": "Login wall."},
    {"name": "UN Jobs, Thessaloniki", "url": "https://unjobs.org/duty_stations/thessaloniki", "why": "Its robots.txt disallows crawlers."},
    {"name": "Elevate Greece startup registry", "url": "https://elevategreece.gov.gr/the-startup-database/", "why": "No public data feed. Browse for Central Macedonia startups."},
    {"name": "ReliefWeb jobs, Greece", "url": "https://reliefweb.int/jobs?advanced-search=%28C107%29", "why": "Its API needs an approved app name; not requested yet."},
    {"name": "Impactpool", "url": "https://www.impactpool.org/search?q=&locations=Greece", "why": "Blocks automated readers."},
    {"name": "Climatebase, Europe", "url": "https://climatebase.org/jobs?l=Europe&q=assistant", "why": "No public API."},
    {"name": "Conservation Careers", "url": "https://www.conservation-careers.com/job-search/?search_keywords=assistant&search_location=europe", "why": "No public API."},
    {"name": "EU Careers (EPSO)", "url": "https://eu-careers.europa.eu/en/job-opportunities", "why": "Mostly Brussels and Luxembourg. Cedefop in Thessaloniki is automated separately."},
]
