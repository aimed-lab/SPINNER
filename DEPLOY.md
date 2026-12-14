# Deploying SPINNER to spinner.aimed-lab.org (Vercel)

SPINNER is served on Vercel as a static frontend (`src/spinner/web`) plus two
Python serverless functions: `api/analyze.py`, which runs the WIPER/WINNER
scoring, and `api/me.py`, which tells the page how people sign in.
Until sign-in is required (step 7) it is **open and free**: automated / agentic
traffic is **rate limited to 100 requests/hour per IP** on `POST /api/analyze`
(HTTP 429 when exceeded); requests carrying a valid **developer API key** bypass
the limit.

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
Rate limiting needs a small shared counter store. Without it the app still runs,
just unlimited.
- Vercel dashboard → your project → **Storage** → **Marketplace** → **Upstash**
  → create a Redis database and **connect it to this project**.
- That auto-injects `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` as
  project env vars. (Rate limiting turns on automatically once they are present.)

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
Optional: `vercel env add SPINNER_RATE_LIMIT production` to change the 100/hour
default for anonymous callers.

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

## 4. Deploy
```bash
vercel --prod
```
First build installs wiper-net/winner-net (+ numpy/pandas/scipy) from
`requirements.txt`; no numba is used.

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

## 7. Require sign-in with SDD accounts
With this on, only people signed in with their SDD account whose SDD Console
level and access reach SPINNER can use it, plus developer and partner keys.

1. **SDD Console** (a console admin, freshly signed in): Admin › Apps › SPINNER ›
   Setup › **Set up sign-in in Keycloak**. That makes two Keycloak clients in
   realm `sdd`: `spinner` (the page's sign-in: public, PKCE, return address
   `https://spinner.smartdrugdiscovery.org/`) and `spinner-service` (SPINNER's
   server asking the Console about levels and access). Then **Check now**. If the
   console can't make clients, the same page has a Keycloak import file.
2. **Keycloak** › realm `sdd` › Clients › `spinner-service` › Credentials: copy
   the client secret (the Console page links there; it never shows secrets).
3. **Vercel** › project `spinner` › Settings › Environment Variables
   (Production), then redeploy:
   ```
   SDD_SERVICE_CLIENT_SECRET=<from step 2>   # sensitive
   SPINNER_SIGN_IN=required
   ```
   The other names have working defaults; set them only to change them:
   `SDD_AUTH_ISSUER` (https://auth.smartdrugdiscovery.org/realms/sdd),
   `SDD_AUTH_CLIENT_ID` (`spinner`), `SDD_SERVICE_CLIENT_ID` (`spinner-service`),
   `SDD_APP` (`spinner`), `SDD_CONSOLE_URL`
   (https://console.smartdrugdiscovery.org), `SPINNER_SITE`
   (https://spinner.smartdrugdiscovery.org).
4. Check: open the site signed out (sign-in screen), sign in (SPINNER runs, or
   says why not), and confirm a partner key still works (step 6).

To switch it off again, remove `SPINNER_SIGN_IN` and redeploy. Who may use
SPINNER is set in SDD Console: its level (SDD developers today) and access
(people join from the Console, or an admin invites them).

## Notes
- The limiter is a Redis sliding-window log; a rejected request is not counted,
  and any store error **fails open** (never blocks the free service).
- Rate limiting and required sign-in live in the Vercel functions only. If you
  ever expose the persistent server (`spinner-web`) publicly, it is **not**
  limited and asks no one to sign in.
- With sign-in required, the gate **fails closed**: if SDD sign-in or the
  Console can't be reached, signed-in people get 503 and can try again.
  Developer keys don't depend on either.
- Python serverless cold starts (scipy/pandas) take a few seconds on the first
  request after idle; the frontend's client-side fallback keeps the UI responsive.
