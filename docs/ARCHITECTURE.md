# Architecture

## Where things run

| Part | Runs on | Why |
| --- | --- | --- |
| Discovery, ranking, radar, documents, email | GitHub Actions, every 10 minutes | Keeps running when the Mac is asleep or offline |
| Phone dashboard | GitHub Pages at `studio-kenotomia.com/madeline-jobs/` | Static files plus an encrypted payload |
| Fetch relay | Supabase edge function `job-fetch` | Reads sites that refuse GitHub's servers (Skywalker, DYPA, Pfizer Workday) from Supabase's network; token-checked, allow-listed hosts only. Any 403/429/timeout on an allow-listed host retries through it. |
| Mac dashboard mirror | `server.py` on `127.0.0.1:8787` | Same web app, cached for offline use, sends commands |
| Apply Bridge | `bridge/bridge.mjs` (Playwright) on the Mac | Logins and cookies stay on the Mac |

Exactly one scheduler sends email: the Actions job runs `run.py --primary`. The Mac never runs discovery.

## Data flow

1. `run.py` loads `state/state.enc` from the `state` branch (one force-pushed commit, so history does not grow).
2. Open GitHub issues from the owner are applied as commands (status, feedback, facts, import, prepare).
3. Due sources run in parallel. Each source has its own interval and exponential backoff after failures.
4. Jobs are normalised, ranked, merged with existing records, versioned when the text changes, and closed when they disappear or pass their deadline.
5. The company graph and Opportunity Radar update; heavy radar signals run once a day.
6. CV and cover-letter models are rebuilt only when the job or the profile changes. Word and PDF files are rendered for the short list.
7. Exceptional alerts and the three-day digest go out through Resend with idempotency keys.
8. The site payload and files are encrypted with `DASH_KEY` (AES-256-GCM, PBKDF2-SHA256, 120k iterations) and deployed to Pages.

## Writing from the phone

The Pages site is static. Buttons open a prefilled GitHub issue. The `issues` trigger runs the workflow in `inbox` mode, which applies the command, closes the issue and redeploys within a couple of minutes. Only issues opened by the repository owner are honoured. The Mac dashboard creates the same issues through the API, so there is one writer.

## Privacy

The repository is public so Actions minutes are free. It contains no contact details, no CV text and no photo in plain form:

- `data/profile.enc` and `data/photo.enc` are sealed with `DASH_KEY` and unsealed only inside the runner.
- The state branch and the Pages payload are ciphertext.
- `profile.json`, the photo, caches, packages and the Playwright profile are gitignored.

## Coverage (Dec 2026)

About 90 sources: employer ATS boards (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Workday with Greece/Thessaloniki facets, Oracle HCM for IOM and UNDP, UltiPro, SuccessFactors RSS, Avature for Deloitte), Greek boards (Kariera, Skywalker, JobFind, xe.gr, DYPA, university career offices of AUTH, UoM and IHU, AUTH research calls, Diavgeia), EURES, UN careers, remote boards (Remotive, Jobicy, Himalayas, Remote Rocketship, 80,000 Hours, ...), Indeed Greece and LinkedIn through python-jobspy, and Google (Serper) for LinkedIn/Indeed/Glassdoor/JobFind leads.

Hard rules: on-site only in Thessaloniki and its near suburbs (Peraia counts; Michaniona, Epanomi and further do not); remote only where Greece is allowed. No customer support or content moderation. No sales, except at a company close to her background (migration, environment, EU bodies), capped and flagged.

## Not built, and why

- No LLM is used. Classification and tailoring are deterministic so nothing can invent a fact. A model adapter can be added later behind the same linter.
- Elevate Greece has no public data feed, so it is a manual watch.
- UN Jobs, Impactpool, Climatebase and Glassdoor block automated readers; Glassdoor and LinkedIn are covered through Google leads.
