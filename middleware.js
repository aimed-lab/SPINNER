// Vercel Routing Middleware for spinner.smartdrugdiscovery.org. Production on Vercel is a static
// frontend (src/spinner/web) plus one Python function (api/analyze.py); this file at the repository
// root runs before both, so it is the one place that sees every page and every API call.
//
// SDD site limits and the bot rule (SDD Console's shared contract; the rules are in
// lib/site-limits.mjs, and README.md, "Limits and automated visitors", says what visitors see):
//   - Automated visitors (crawlers, scripts, HTTP libraries, headless browsers) get 403 on
//     everything except "/", robots.txt and icons. Link-preview fetchers (Slack, LinkedIn, X...)
//     still get the page someone shared, 100 an hour per family.
//   - People get 100 requests an hour, 200 a day, 500 a week and 2,000 a month per network address
//     (SPINNER has no sign-in). A page or an analysis is one request; the page's own background
//     fetches a quarter. Counted with SDD Console when its service client is set
//     (SDD_CONSOLE_CLIENT_ID, SDD_CONSOLE_CLIENT_SECRET; optional SDD_RATE_SECRET), else per instance.
//   - A request with a valid SPINNER developer key (X-API-Key or Authorization: Bearer, the keys in
//     SPINNER_API_KEYS and SPINNER_API_KEYS_<NAME>) is neither refused as a bot nor counted, as
//     before; api/analyze.py still checks the key and its expiry.
//   - SDD_SITE_LIMITS=off turns all of this off.
// Not run for built files (styles, scripts, pictures, fonts) or robots.txt.
import {
  agentsRefused,
  botRule,
  clientIpOf,
  consoleUrlFrom,
  createSiteLimiter,
  isLocalAddress,
  makeLog,
  makeServiceToken,
  PAGE_COST,
  PREVIEW_PER_HOUR,
  rateSecret,
  requestCost,
  syncSiteLimits,
  tooManyRequests,
  visitorKey,
} from "./lib/site-limits.mjs";

export const config = {
  runtime: "nodejs",
  matcher: ["/((?!.*\\.(?:css|js|mjs|map|png|jpe?g|gif|svg|ico|webp|avif|woff2?|ttf|otf|txt|xml|webmanifest)$).*)"],
};

const env = (k) => (typeof process !== "undefined" && process.env ? process.env[k] || "" : "");
const limiter = createSiteLimiter();
const sync = { app: "spinner", consoleUrl: consoleUrlFrom(env), token: makeServiceToken({ env }), log: makeLog() };
const CORS = {
  "access-control-allow-origin": "*",
  "access-control-allow-headers": "Content-Type, Authorization, X-API-Key",
  "access-control-allow-methods": "POST, OPTIONS",
};

/** Continue to the site (what @vercel/functions' next() returns). */
const next = () => new Response(null, { headers: { "x-middleware-next": "1" } });

/** True when the request carries a SPINNER developer key that is listed and not expired, read the
 *  same way as api/analyze.py's _key_status. */
export function hasDeveloperKey(headers, environment = typeof process !== "undefined" ? process.env : {}, today = new Date()) {
  let key = (headers.get("x-api-key") || "").trim();
  if (!key) {
    const auth = (headers.get("authorization") || "").trim();
    if (auth.toLowerCase().startsWith("bearer ")) key = auth.slice(7).trim();
  }
  if (!key) return false;
  const names = ["SPINNER_API_KEYS", ...Object.keys(environment || {}).filter((n) => n.startsWith("SPINNER_API_KEYS_")).sort()];
  const day = today.toISOString().slice(0, 10);
  for (const part of names.map((n) => environment[n] || "").join(",").split(",")) {
    const fields = part.trim().split(":");
    const known = (fields[0] || "").trim();
    if (!known || known !== key) continue;
    const expiry = (fields[2] || "").trim();
    // A malformed date is ignored (the key keeps working), as in api/analyze.py.
    return !(/^\d{4}-\d{2}-\d{2}$/.test(expiry) && day > expiry);
  }
  return false;
}

export default async function middleware(request, context) {
  if (env("SDD_SITE_LIMITS").toLowerCase() === "off") return next();
  const url = new URL(request.url);
  const ip = clientIpOf(request.headers);
  if (isLocalAddress(ip)) return next();
  if (hasDeveloperKey(request.headers)) return next();
  const api = url.pathname === "/api" || url.pathname.startsWith("/api/");
  const extra = api ? CORS : {};
  const bot = botRule({ path: url.pathname, userAgent: request.headers.get("user-agent"), signedIn: false });
  if (!bot.serve) return agentsRefused(!api, extra);
  const cost = bot.preview ? PAGE_COST : requestCost(request.method, request.headers);
  if (cost === 0) return next();
  const now = Date.now();
  const d = bot.preview
    ? limiter.decide(`p:${bot.preview}`, PAGE_COST, now, PREVIEW_PER_HOUR * PAGE_COST)
    : limiter.decide(await visitorKey(ip, rateSecret(env)), cost, now);
  if (limiter.shouldSync(now)) {
    const p = syncSiteLimits(limiter, sync, now);
    if (typeof context?.waitUntil === "function") context.waitUntil(p);
  }
  if (d.allow) return next();
  const wantsPage = !api && request.method.toUpperCase() === "GET" && (request.headers.get("accept") || "").includes("text/html");
  return tooManyRequests({
    page: wantsPage,
    window: d.window,
    cap: d.cap,
    resetsAt: d.resetsAt,
    consoleUrl: sync.consoleUrl,
    siteName: "SPINNER",
    now,
    extraHeaders: extra,
  });
}
