"""International, EU, UN and remote sources with public machine-readable endpoints."""

from __future__ import annotations

import json
import re
import urllib.parse
from typing import Dict, List

from .. import http
from ..model import make_job, strip_html

# She takes on-site work only in Thessaloniki; anything else must be remote/home-based. Final say is rank.geography.
NEAR = re.compile(r"thessaloniki|θεσσαλον|home[- ]based|remote|anywhere|telecommut", re.I)


# --- Oracle HCM recruiting sites (IOM, UNDP, NRC) -------------------------------------------------

def oracle_hcm(host: str, site: str, company: str, detail_limit: int = 25) -> List[Dict]:
    """Every open requisition, filtered to Greece, home-based or remote, then read in full.
    A keyword search misses jobs (it missed IOM Thessaloniki), so everything is fetched and filtered here."""
    base = f"https://{host}/hcmRestApi/resources/latest"
    listing = []
    offset = 0
    while offset < 2000:
        url = (f"{base}/recruitingCEJobRequisitions?onlyData=true&expand=requisitionList.secondaryLocations"
               f"&finder=findReqs;siteNumber={site},limit=200,offset={offset},sortBy=POSTING_DATES_DESC")
        data = http.get_json(url, timeout=60)
        block = (data.get("items") or [{}])[0]
        rows = block.get("requisitionList") or []
        listing += rows
        offset += 200
        if len(rows) < 200 or offset >= int(block.get("TotalJobsCount") or 0):
            break
    jobs = []
    fetched = 0
    for row in listing:
        places = " ".join([row.get("PrimaryLocation") or ""] + [s.get("Name", "") for s in row.get("secondaryLocations") or []])
        if not NEAR.search(places):
            continue
        body, deadline = "", ""
        if fetched < detail_limit:
            fetched += 1
            try:
                detail = http.get_json(f"{base}/recruitingCEJobRequisitionDetails?expand=all&onlyData=true&finder=ById;Id=%22{row['Id']}%22,siteNumber={site}",
                                       timeout=40)
                item = (detail.get("items") or [{}])[0]
                body = strip_html("\n".join(str(item.get(k) or "") for k in ("ExternalDescriptionStr", "CorporateDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr")))
                deadline = item.get("ExternalPostedEndDate") or ""
            except Exception:
                pass
        url = f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{row['Id']}"
        jobs.append(make_job(
            source=f"oracle:{site.lower()}:{host.split('.')[0]}", source_type="ats", title=row.get("Title") or "", company=company, url=url,
            location=places.strip(), description_text=body or row.get("ShortDescriptionStr") or "", source_job_id=str(row.get("Id")),
            date_posted=row.get("PostedDate"), valid_through=deadline, work_mode="remote" if re.search(r"home[- ]based|remote", places, re.I) else "",
            extra={"ats": "oracle_hcm"},
        ))
    return jobs


# --- EURES, the EU job-mobility portal (includes Greek public employment service vacancies) ------------

NUTS = {"EL52": "Central Macedonia, Greece", "EL522": "Thessaloniki, Greece", "EL30": "Athens, Greece", "EL": "Greece"}
EURES_SEARCHES = [
    {"keywords": [], "locationCodes": ["el"]},
    {"keywords": [{"keyword": "dutch", "specificSearchCode": "EVERYWHERE"}], "locationCodes": ["el"]},
    {"keywords": [{"keyword": "english", "specificSearchCode": "EVERYWHERE"}], "locationCodes": ["el52"]},
]


def eures(pages: int = 6) -> List[Dict]:
    jobs: Dict[str, Dict] = {}
    for search in EURES_SEARCHES:
        for page in range(1, pages + 1):
            body = {
                "resultsPerPage": 50, "page": page, "sortSearch": "MOST_RECENT", "keywords": search["keywords"], "publicationPeriod": None,
                "occupationUris": [], "skillUris": [], "requiredExperienceCodes": [], "positionScheduleCodes": [], "sectorCodes": [],
                "educationAndQualificationLevelCodes": [], "positionOfferingCodes": [], "locationCodes": search["locationCodes"], "euresFlagCodes": [],
                "otherBenefitsCodes": [], "requiredLanguages": [], "minNumberPost": None, "sessionId": "radar",
            }
            data = http.post_json("https://europa.eu/eures/api/jv-searchengine/public/jv-search/search", body, timeout=60)
            rows = data.get("jvs") or []
            for row in rows:
                codes = [str(c) for values in (row.get("locationMap") or {}).values() for c in (values or []) if c]
                place = next((NUTS[c] for c in codes if c in NUTS and c.startswith("EL52")), None) or next((NUTS.get(c[:4], "") for c in codes if NUTS.get(c[:4])), "") or "Greece"
                if any(c.startswith("EL522") for c in codes):
                    place = "Thessaloniki, Greece"
                remote = bool(re.search(r"remote|τηλεργασ|εξ αποστάσεως|work from home|home[- ]based", (row.get("title") or "") + " " + strip_html(row.get("description") or "")[:3000], re.I))
                if not any(c.startswith("EL52") for c in codes) and not remote:
                    continue
                job = make_job(
                    source="eures", source_type="public_registry", title=row.get("title") or "", company=(row.get("employer") or {}).get("name") or "",
                    url=f"https://europa.eu/eures/portal/jv-se/jv-details/{row.get('id')}?lang=en", location=place,
                    description_html=row.get("description") or "", source_job_id=row.get("id") or "", date_posted=row.get("creationDate"), work_mode="remote" if remote else "",
                    extra={"languages": row.get("availableLanguages") or [], "nuts": codes},
                )
                jobs[job["id"]] = job
            if len(rows) < 50:
                break
    return list(jobs.values())


# --- UN Secretariat careers ------------------------------------------------------------------------

def un_careers() -> List[Dict]:
    data = http.post_json("https://careers.un.org/api/public/opening/jo/list/filteredV2/en",
                          {"filterConfig": {"keyword": ""}, "pagination": {"page": 0, "itemPerPage": 800, "sortBy": "startDate", "sortDirection": -1}},
                          timeout=60)
    rows = (data.get("data") or {}).get("list") or []
    jobs = []
    for row in rows or []:
        stations = " ".join(s.get("description", "") for s in row.get("dutyStation") or [])
        if not NEAR.search(stations):
            continue
        job_id = row.get("jobId")
        jobs.append(make_job(
            source="un-careers", source_type="ats", title=row.get("postingTitle") or row.get("jobTitle") or "", company=(row.get("dept") or {}).get("name") or "United Nations",
            url=f"https://careers.un.org/jobSearchDescription/{job_id}?language=en", location=stations, description_html=row.get("jobDescription") or "",
            source_job_id=str(job_id), date_posted=row.get("startDate"), valid_through=row.get("endDate"),
            work_mode="remote" if re.search(r"home[- ]based|remote", stations, re.I) else "", extra={"level": row.get("jobLevel") or ""},
        ))
    return jobs


# --- Remote Rocketship: remote jobs that list Greece as an allowed country ------------------------------

ROCKETSHIP_SLUGS = [
    "executive-assistant", "project-coordinator", "people-operations", "operations-coordinator", "administrative-assistant", "operations-associate",
    "program-coordinator", "hr-generalist", "recruiting-coordinator", "operations-specialist", "office-manager", "project-manager",
]


def remote_rocketship() -> List[Dict]:
    jobs: Dict[str, Dict] = {}
    for slug in ROCKETSHIP_SLUGS:
        try:
            page = http.text(f"https://www.remoterocketship.com/country/greece/jobs/{slug}", timeout=30)
        except Exception:
            continue
        match = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S)
        if not match:
            continue
        props = json.loads(match.group(1)).get("props", {}).get("pageProps", {})
        for row in props.get("initialJobOpenings") or []:
            company = row.get("company") if isinstance(row.get("company"), dict) else {}
            languages = row.get("requiredLanguages") or []
            body = "\n".join(filter(None, [row.get("jobDescriptionSummary") or "", "Responsibilities: " + "; ".join(row.get("responsibilities") or []) if row.get("responsibilities") else "",
                                           "Requirements: " + "; ".join(row.get("requirements") or []) if row.get("requirements") else "",
                                           ("Languages: " + ", ".join(languages)) if languages else ""]))
            job = make_job(
                source="remote-rocketship", source_type="board", title=row.get("roleTitle") or "", company=company.get("name") or "",
                url=row.get("url") or "", location=f"Remote; {row.get('location') or ''}; Greece", description_text=body,
                source_job_id=str(row.get("id") or row.get("url") or ""), date_posted=row.get("created_at"), work_mode="remote",
                extra={"entry_level": row.get("isEntryLevel"), "junior": row.get("isJunior")},
            )
            jobs[job["id"]] = job
    return list(jobs.values())


# --- 80,000 Hours job board (public Algolia search key embedded in their page) --------------------------

def eighty_thousand_hours() -> List[Dict]:
    filters = ('(tags_location_80k:"Remote, Global" OR tags_location_80k:"Remote, Europe" OR tags_location_80k:"Greece") '
               'AND (tags_exp_required:"Entry-level" OR tags_exp_required:"Junior (1-4 years experience)")')
    data = http.post_json("https://W6KM1UDIB3-dsn.algolia.net/1/indexes/jobs_prod/query", {"query": "", "filters": filters, "hitsPerPage": 300},
                          headers={"X-Algolia-Application-Id": "W6KM1UDIB3", "X-Algolia-API-Key": "d1d7f2c8696e7b36837d5ed337c4a319"})
    jobs = []
    for hit in data.get("hits") or []:
        locations = hit.get("tags_location_80k") or []
        jobs.append(make_job(
            source="80000hours", source_type="board", title=hit.get("title") or "", company=hit.get("company_name") or "",
            url=hit.get("url_external") or "", location="; ".join(locations), description_html=hit.get("description") or hit.get("description_short") or "",
            source_job_id=str(hit.get("objectID") or ""), date_posted=hit.get("posted_at"), valid_through=hit.get("closes_at"),
            work_mode="remote" if any("Remote" in l for l in locations) else "", remote_regions=[l.replace("Remote, ", "") for l in locations if l.startswith("Remote")],
        ))
    return jobs


# --- UltiPro (UKG) job boards: CIBT / Newland Chase ------------------------------------------------------

def ultipro(tenant: str, board: str, company: str) -> List[Dict]:
    base = f"https://recruiting.ultipro.com/{tenant}/JobBoard/{board}"
    body = {"opportunitySearch": {"Top": 200, "Skip": 0, "QueryString": "", "OrderBy": [{"Value": "postedDateDesc", "PropertyName": "PostedDate", "Ascending": False}], "Filters": []},
            "matchCriteria": {"PreferredJobs": [], "Educations": [], "LicenseAndCertifications": [], "Skills": [], "hasNoLicenses": False, "SkippedSkills": []}}
    data = http.post_json(f"{base}/JobBoardView/LoadSearchResults", body)
    jobs = []
    for row in data.get("opportunities") or []:
        places = "; ".join(", ".join(filter(None, [(l.get("Address") or {}).get("City"), ((l.get("Address") or {}).get("Country") or {}).get("Name")])) for l in row.get("Locations") or [])
        jobs.append(make_job(
            source=f"ultipro:{tenant.lower()}", source_type="ats", title=row.get("Title") or "", company=company, url=f"{base}/OpportunityDetail?opportunityId={row.get('Id')}",
            location=places, description_html=row.get("BriefDescription") or "", source_job_id=row.get("Id") or "", date_posted=row.get("PostedDate"),
            work_mode="remote" if row.get("IsRemote") or "remote" in places.lower() else "",
        ))
    return jobs


# --- EU agency vacancy pages (HTML) ---------------------------------------------------------------------

def eu_agency_page(source: str, company: str, url: str, location: str) -> List[Dict]:
    """Vacancy links on an EU agency careers page. An empty page is normal between calls."""
    page = http.text(url, timeout=40)
    jobs, seen = [], set()
    for href, label in re.findall(r'<a[^>]+href="([^"#]+)"[^>]*>(.*?)</a>', page, re.S):
        name = re.sub(r"\s+", " ", strip_html(label)).strip()
        full = urllib.parse.urljoin(url, href)
        if full in seen or len(name) < 12 or len(name) > 220:
            continue
        if not re.search(r"vacanc|assistant|officer|coordinator|administrator|associate|trainee|traineeship|agent|expert|specialist|/\w+-\d{4}-\d+|ref\.", name + " " + full, re.I):
            continue
        if re.search(r"privacy|cookie|apply now|how to apply|faq|data protection|subscribe|login|selection procedure rules|general implementing", name, re.I):
            continue
        seen.add(full)
        jobs.append(make_job(source=source, source_type="page", title=name, company=company, url=full, location=location, description_text=name, source_job_id=full))
    return jobs
