# Deploying SPINNER to spinner.aimed-lab.org (Vercel)

SPINNER is served on Vercel as a static frontend (`src/spinner/web`) plus one
Python serverless function (`api/analyze.py`) that runs the WIPER/WINNER scoring.
It is **open and free**. Visitors are held to the limits every SDD site shares
(requests an hour, a day, a week and a month per address on `POST /api/analyze`,
HTTP 429 past them), which SPINNER reads from SDD Console; requests carrying a
valid **developer API key** bypass them.

Do these steps **while logged into the Vercel account that owns `aimed-lab.org`**
(so the subdomain attaches natively).

## 1. Link the project
```bash
npm i -g vercel@latest
vercel login            # the lab account that owns aimed-lab.org
cd /path/to/SPINNER
vercel link             # create/select a project, e.g. "spinner"
```

## 2. Provision the rate-limit store (Upstash Redis — free tier)
Visitors are counted in a small store that every copy of the function shares.
Without it the app still runs, but each copy counts by itself.
- Vercel dashboard → your project → **Storage** → **Marketplace** → **Upstash**
  → create a Redis database and **connect it to this project**.
- That auto-injects `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` as
  project env vars, which the function uses by itself once they are present.

## 3. Issue developer API keys (lab members + smartdrugdiscovery.org partners)
Generate one key per person/partner:
```bash
python3 -c "import secrets; print('spnr_'+secrets.token_urlsafe(24))"
```
Set them as a comma-separated list. Each entry is `key`, `key:label` (label is
for your own records), or `key:label:YYYY-MM-DD` to give the key an **enforced
expiry** — past that date it returns HTTP 401 (`X-API-Key-Status: expired`).
Keys with no date never expire; use that for the owner master key.
```bash
vercel env add SPINNER_API_KEYS production
# paste e.g.:
#   spnr_AbC...:jake-uab,                     <- owner, never expires
#   spnr_XyZ...:lab-member:2027-05-27,        <- expires in 6 months
#   spnr_QwE...:partner-sdd:2027-05-27
```
How many requests visitors get is not set here: an admin sets it in SDD Console
for every SDD site, and SPINNER follows within the hour.

Holders call the API with either header:
```
X-API-Key: spnr_AbC...
# or
Authorization: Bearer spnr_AbC...
```
A partner can instead get its own variable, `SPINNER_API_KEYS_<NAME>` (same
format), for example `SPINNER_API_KEYS_SDD_TARGETS`. Vercel cannot show a
sensitive value once saved, so a separate variable lets you add or revoke one
partner without retyping the shared list.

Add/revoke a key by editing `SPINNER_API_KEYS` (or deleting that partner's
variable) and redeploying. Keys are secrets —
never commit them; they live only in Vercel env vars.

### SDD Console
`SDD_CONSOLE_CLIENT_ID` and `SDD_CONSOLE_CLIENT_SECRET` are SPINNER's service client
(`spinner-service`, made on SPINNER's page in SDD Console). With them SPINNER reads
its own part of the SDD network policy, such as being paused by an admin. Without
them it still follows the visitor limits, which anyone may read.

With them SPINNER also answers AI tools through the SDD connector, `POST /api/connector`
(`api/connector.py`, tools in `src/spinner/connector.py`): the console signs each call for
`https://spinner.smartdrugdiscovery.org/api/connector` alone, and SPINNER asks it whether the
person may use SPINNER. Without them everybody gets a 503 there, and at
any other address every call gets a 401. It is set up in SDD Console under Admin › AI tools.
`src/spinner/sdd_connector.py` is a copy of `docs/kit/sdd_connector.py` in
aimed-lab/sdd-console: change it there. The function reads the guides in `docs/`, so don't
exclude that folder from it.

## 4. Deploy
```bash
vercel --prod
```
The build installs wiper-net/winner-net (+ numpy/pandas/scipy) and cryptography from
`dependencies` in `pyproject.toml` (`requirements.txt` repeats the list); no numba is used.

## 5. Attach the domain
```bash
vercel domains add spinner.aimed-lab.org   # or: project → Settings → Domains
```
Then add the DNS record at the registrar (**hostmonster**, where aimed-lab.org's
nameservers live):
```
Type: CNAME   Host: spinner   Value: cname.vercel-dns.com
```
Vercel verifies and issues TLS automatically. (If the apex already lives in this
same Vercel account, the dashboard may offer to add the record for you.)

## 6. Verify
```bash
curl -s https://spinner.aimed-lab.org/api/analyze \
  -H 'Content-Type: application/json' \
  -d '{"text":"A\tB\t0.9\nB\tC\t0.8\nA\tC\t0.4","iterations":40}' | head -c 200
# response carries X-RateLimit-Limit / X-RateLimit-Remaining headers.

# A keyed request bypasses the limit (X-RateLimit-Bypass: api-key):
curl -s https://spinner.aimed-lab.org/api/analyze \
  -H 'X-API-Key: spnr_...' -H 'Content-Type: application/json' \
  -d '{"text":"A\tB\t0.9","iterations":40}' -D - -o /dev/null
```

## Notes
- Requests are counted in UTC calendar windows (the hour, the day, the week from
  Monday, the month), like every SDD site; a rejected request is not counted. When
  the store fails, each copy of the function counts by itself: never no limit.
- Rate limiting lives in the Vercel function only. If you ever expose the
  persistent server (`spinner-web`) publicly, it is **not** limited.
- Python serverless cold starts (scipy/pandas) take a few seconds on the first
  request after idle; the frontend's client-side fallback keeps the UI responsive.
