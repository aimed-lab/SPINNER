// Vercel Routing Middleware for the SmartDrugDiscovery (commercial) SPINNER deployment. Production on
// Vercel is a static frontend (src/spinner/web) plus one Python function (api/analyze.py); this file
// at the repository root runs before both, so it is the one place that sees every page and every API
// call.
//
// PARKED / NOT ON main. This is the commercial SDD access layer, kept on its own branch and NOT
// merged. The academic site (spinner.aimed-lab.org) stays open and is never touched by this file.
// HOST-SCOPED: the limits and the bot rule apply ONLY to SDD hosts (default spinner.smartdrugdiscovery.org,
// overridable with SDD_LIMITED_HOSTS). Every other host — the academic domain included — passes
// straight through untouched, so this file is safe even if it ever lands in the shared project.
//
// SDD site limits and the bot rule (SDD Console's shared contract; README.md, "Limits and
// automated visitors", says what visitors see). Everything is in this one file, with no imports:
// Vercel compiles middleware.js from ESM to CommonJS file by file, so a second module would not load.
//   - On an SDD host, automated visitors (crawlers, scripts, HTTP libraries, headless browsers) get
//     403 on everything except "/", robots.txt and icons. Link-preview fetchers (Slack, LinkedIn,
//     X...) still get the page someone shared, 100 an hour per family.
//   - People get 100 requests an hour, 200 a day, 500 a week and 2,000 a month per network address
//     (SPINNER has no sign-in). A page or an analysis is one request; the page's own background
//     fetches a quarter. Counted with SDD Console when its service client is set
//     (SDD_CONSOLE_CLIENT_ID, SDD_CONSOLE_CLIENT_SECRET; optional SDD_RATE_SECRET), else per instance.
//   - A request with a valid SPINNER developer key (X-API-Key or Authorization: Bearer, the keys in
//     SPINNER_API_KEYS and SPINNER_API_KEYS_<NAME>) is neither refused as a bot nor counted, as
//     before; api/analyze.py still checks the key and its expiry.
//   - robots.txt is served from this middleware, host-scoped: SDD hosts get the "home page only"
//     robots; other hosts get nothing here (their own allow-all default stands).
//   - SDD_SITE_LIMITS=off turns all of this off; SDD_LIMITED_HOSTS chooses which hosts it applies to.
// Not run for built files (styles, scripts, pictures, fonts).

// ── the rules ───────────────────────────────────────────────────────────────

// SDD site limits and the bot rule for SPINNER (spinner.smartdrugdiscovery.org).
//
// The SmartDrugDiscovery owner's rule (2026-12-19): every SDD site holds free users to 100 requests
// an hour, higher levels get their own caps from SDD Console, and no automated visitors are served
// except on SDD web, SDD Wiki and SDD Public. On 2026-12-20 the rule grew day, week and month caps:
// 2, 5 and 20 times the hourly cap, in UTC calendar windows (the day, the ISO week from Monday, the
// month).
//
// SPINNER's side of SDD Console's shared contract (GET /api/v1/limits, POST /api/v1/limits/sync).
//
//   - Free users (visitors, counted per network address) get 100 requests an hour, 200 a day,
//     500 a week and 2,000 a month. SPINNER has no sign-in, so everyone is a visitor here.
//   - A page or an action is 1 request (4 quarters); the page's own data fetches and prefetches
//     a quarter each.
//   - No automated visitors: a crawler, script or headless browser gets 403 on everything but the
//     home page, robots.txt and icons. Link-preview fetchers (Slack, LinkedIn, X...) still get the
//     page someone shared, 100 an hour per family.
//   - Each server instance counts locally and tells SDD Console what it counted every few
//     seconds; Console keeps the totals for every window and answers each key's effective limit.
//     Without service credentials, or when Console can't be reached, the free cap still holds,
//     counted on each instance: never unlimited.

/** A page or an action, in quarters. */
export const PAGE_COST = 4;
/** Requests an hour for free users, the cap until Console answers. */
export const FREE_PER_HOUR = 100;
/** Link previews, per family (Slack, LinkedIn, X...), an hour. */
export const PREVIEW_PER_HOUR = 100;
export const HOUR_MS = 3_600_000;

// ── automated visitors (the same classes as SDD Public's lib/server/agentAccess/rules.ts) ──

const SEARCH_UA = /(googlebot|google-inspectiontool|bingbot|bingpreview|duckduckbot|yandex(bot)?|baiduspider|applebot(?!-extended)|slurp|seznambot|qwantify|ecosia)/i;
const AI_UA = /(meta-webindexer|meta-externalagent|meta-externalfetcher|facebookcatalog|gptbot|chatgpt-user|oai-searchbot|openai|claudebot|claude-user|claude-searchbot|anthropic|perplexity|cohere|bytespider|ccbot|amazonbot|applebot-extended|google-extended|diffbot|youbot|ai2bot|mistral|timpibot|imagesiftbot|omgili|petalbot)/i;
const PREVIEW_UA = /(facebookexternalhit|twitterbot|linkedinbot|slackbot|slack-imgproxy|discordbot|telegrambot|whatsapp|skypeuripreview|microsoftpreview|redditbot|embedly|iframely|mastodon|bluesky|cardyb|substack|snap url preview|vkshare|viber|kakaotalk-scrap)/i;
const SCRIPT_UA = /(bot\b|bot\/|crawler|crawl|spider|headless|phantom|selenium|puppeteer|playwright|python|curl\/|wget\/|httpie|axios\/|node-fetch|undici|go-http-client|java\/|okhttp|scrapy|httpx|aiohttp|libwww|postman|ahrefs|semrush|mj12|dotbot)/i;

/** "person", "search", "ai", "preview" or "script". */
export function agentKind(userAgent) {
  const ua = (userAgent ?? "").trim();
  if (!ua) return "script";
  if (AI_UA.test(ua)) return "ai";
  if (PREVIEW_UA.test(ua)) return "preview";
  if (SEARCH_UA.test(ua)) return "search";
  if (SCRIPT_UA.test(ua) || !/^mozilla\//i.test(ua)) return "script";
  return "person";
}

/** A crawler's family ("slackbot", "gptbot"...), so one spread over many addresses counts once. */
export function agentFamily(userAgent) {
  const ua = (userAgent ?? "").toLowerCase();
  const m = ua.match(AI_UA) ?? ua.match(PREVIEW_UA) ?? ua.match(SEARCH_UA) ?? ua.match(SCRIPT_UA);
  return m ? m[0].replace(/[^a-z0-9-]/g, "") || "bot" : "unknown";
}

/** What an automated visitor who is not signed in may open: the home page, robots.txt and icons. */
export function openToAgents(path) {
  return (
    path === "/" ||
    path === "/robots.txt" ||
    path === "/favicon.ico" ||
    /^\/(icon|apple-icon|apple-touch-icon)(-[a-z0-9-]+)?(\.[a-z]+)?$/i.test(path) ||
    /^\/icons\//i.test(path)
  );
}

/** The bot rule. Signed-in people are never refused as bots. A link preview is served and counted
 *  by its family (`preview`). Every other automated visitor gets 403 outside openToAgents. */
export function botRule({ path, userAgent, signedIn = false }) {
  const kind = agentKind(userAgent);
  if (kind === "person" || signedIn || openToAgents(path)) return { serve: true };
  if (kind === "preview") return { serve: true, preview: agentFamily(userAgent) };
  return { serve: false, status: 403 };
}

// ── what a request costs ────────────────────────────────────────────────────

/** Quarters a request costs: a page or an action 4; the page's own data fetches (sec-fetch-dest:
 *  empty) and prefetches (sec-purpose / purpose: prefetch) 1. A CORS preflight (OPTIONS) costs
 *  nothing: it carries no work, and the request it asks about is counted. */
export function requestCost(method, headers) {
  const m = String(method || "GET").toUpperCase();
  if (m === "OPTIONS") return 0;
  if (m !== "GET" && m !== "HEAD") return PAGE_COST;
  const purpose = `${headers.get("sec-purpose") ?? ""} ${headers.get("purpose") ?? ""}`.toLowerCase();
  if (purpose.includes("prefetch")) return 1;
  return (headers.get("sec-fetch-dest") ?? "").toLowerCase() === "empty" ? 1 : PAGE_COST;
}

/** A request from this machine (a local run): never counted, and no bot rule. */
export function isLocalAddress(ip) {
  const a = (ip ?? "").trim().toLowerCase();
  return !a || a === "unknown" || a === "::1" || a === "localhost" || a.startsWith("127.") || a.startsWith("::ffff:127.");
}

/** The visitor's address from the headers Vercel sets. */
export function clientIpOf(headers) {
  return headers.get("x-real-ip") || (headers.get("x-forwarded-for") || "").split(",")[0].trim() || null;
}

// ── windows (hour, day, ISO week, month, all UTC) ───────────────────────────

export const WINDOWS = ["hour", "day", "week", "month"];
/** How a refusal names each window. */
export const WINDOW_PHRASE = { hour: "this hour", day: "today", week: "this week", month: "this month" };
export const hourOf = (now) => Math.floor(now / HOUR_MS);
/** Seconds until a time in ms (at least 1). */
export const secondsUntil = (at, now = Date.now()) => Math.max(1, Math.ceil((at - now) / 1000));
/** Seconds to the next UTC clock hour (at least 1). */
export const secondsToNextHour = (now = Date.now()) => secondsUntil((hourOf(now) + 1) * HOUR_MS, now);

// ── visitors' keys ──────────────────────────────────────────────────────────

const hex = (buf) => Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, "0")).join("");
const hmacKeys = new Map();

/** A visitor's key: "v:" + HMAC-SHA256(address, secret) in 64 lowercase hex. The address itself
 *  never leaves this server. */
export async function visitorKey(ip, secret) {
  let key = hmacKeys.get(secret);
  if (!key) {
    key = crypto.subtle.importKey("raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
    if (hmacKeys.size > 8) hmacKeys.clear();
    hmacKeys.set(secret, key);
  }
  const sig = await crypto.subtle.sign("HMAC", await key, new TextEncoder().encode(String(ip).trim().toLowerCase()));
  return "v:" + hex(sig);
}

/** Keys Console counts: visitors ("v:<hex>") and SDD accounts ("a:<sub>"). Anything else ("u:"
 *  signed in without an SDD account, "p:" link previews) is counted on this instance only. */
export const syncable = (key) => /^v:[0-9a-f]{64}$/.test(key) || /^a:[A-Za-z0-9._-]{1,128}$/.test(key);

// ── the counter (one per server instance) ───────────────────────────────────

const LEVELS = ["visitor", "L0", "L1", "L2", "L3", "L4", "owner"];

/**
 * The counter. Per key: this hour's quarters as Console last said (`used`), quarters counted here
 * and not yet sent (`pending`) or sent and not yet answered (`inflight`), and the effective limit
 * (quarters, null for none): Console's answer, the free cap until it comes. A key held by a day,
 * week or month window stays held across the hour change (what was left in that window carries
 * over, at most an hour's cap) until Console answers again or the window starts again.
 */
export function createSiteLimiter(o = {}) {
  const pageCost = o.pageCost ?? PAGE_COST;
  let free = (o.freePerHour ?? FREE_PER_HOUR) * pageCost;
  const maxKeys = o.maxKeys ?? 20_000;
  const syncEveryMs = o.syncEveryMs ?? 5_000;
  const syncAtPending = o.syncAtPending ?? 50;
  const maxHits = o.maxHits ?? 2_000;
  const entries = new Map();
  let pendingTotal = 0;
  let newKey = false;
  let inFlight = false;
  let lastSync = 0;

  /** A day, week or month window still holds this entry after its hour. */
  const heldOver = (e, now) => e.limit !== null && e.window !== "hour" && e.resetsAt > now;

  function fresh(key, now, limit) {
    const hour = hourOf(now);
    return {
      hour,
      used: 0,
      pending: 0,
      inflight: 0,
      limit,
      level: key.startsWith("v:") ? "visitor" : key.startsWith("a:") ? null : "L0",
      answered: false,
      held: false,
      window: "hour",
      resetsAt: (hour + 1) * HOUR_MS,
      hourCap: limit,
      windowCap: limit,
    };
  }

  /** Moves an entry into the hour of `now`. */
  function roll(key, e, now) {
    const hour = hourOf(now);
    if (syncable(key)) pendingTotal = Math.max(0, pendingTotal - e.pending);
    if (heldOver(e, now)) {
      const left = Math.max(0, e.limit - e.used - e.pending - e.inflight);
      const cap = e.hourCap ?? free;
      const binds = left < cap;
      e.limit = Math.min(cap, left);
      if (!binds) {
        e.window = "hour";
        e.windowCap = cap;
      }
      e.held = true;
      newKey = true;
    } else {
      // A new clock hour: the count starts again; the level's hourly cap still holds.
      if (e.hourCap !== undefined) e.limit = e.hourCap;
      e.window = "hour";
      e.windowCap = e.limit;
      e.held = false;
    }
    if (e.window === "hour") e.resetsAt = (hour + 1) * HOUR_MS;
    e.hour = hour;
    e.used = 0;
    e.pending = 0;
    e.inflight = 0;
  }

  function prune(now) {
    const hour = hourOf(now);
    entries.forEach((e, k) => {
      if (e.hour === hour) return;
      if (syncable(k) && heldOver(e, now)) roll(k, e, now);
      else {
        if (syncable(k)) pendingTotal = Math.max(0, pendingTotal - e.pending);
        entries.delete(k);
      }
    });
  }

  function entryFor(key, now, limit) {
    let e = entries.get(key);
    if (e) {
      if (e.hour !== hourOf(now)) roll(key, e, now);
      return e;
    }
    if (entries.size >= maxKeys) {
      prune(now);
      if (entries.size >= maxKeys) {
        const oldest = entries.keys().next().value;
        if (oldest !== undefined) {
          const old = entries.get(oldest);
          if (syncable(oldest)) pendingTotal = Math.max(0, pendingTotal - old.pending);
          entries.delete(oldest);
        }
      }
    }
    e = fresh(key, now, limit === undefined ? free : limit);
    entries.set(key, e);
    if (syncable(key)) newKey = true;
    return e;
  }

  return {
    /** Counts a request of `cost` quarters, unless it would pass the key's limit; a refused request
     *  adds nothing. `limit` (quarters) is for keys counted here only, such as link previews. */
    decide(key, cost, now = Date.now(), limit) {
      const e = entryFor(key, now, limit);
      const total = e.used + e.pending + e.inflight;
      const out = { key, limit: e.limit, level: e.level, window: e.window, resetsAt: e.resetsAt, cap: e.windowCap, hourCap: e.hourCap };
      if (e.limit !== null && total + cost > e.limit) return { allow: false, used: total, ...out };
      e.pending += cost;
      if (syncable(key)) pendingTotal += cost;
      return { allow: true, used: total + cost, ...out };
    },
    /** True when a sync should start: none in flight, and a key Console hasn't seen (or one a longer
     *  window holds), 50 quarters waiting, or 5 s since the last with something to send. */
    shouldSync(now = Date.now()) {
      if (inFlight) return false;
      if (newKey) return true;
      if (pendingTotal <= 0) return false;
      return pendingTotal >= syncAtPending || now - lastSync >= syncEveryMs;
    },
    /** Starts a sync: what to send, moved from pending to in flight. Empty when nothing is due. */
    takeBatch(now = Date.now()) {
      prune(now);
      const hits = [];
      entries.forEach((e, key) => {
        if (hits.length >= maxHits || !syncable(key)) return;
        if (e.pending > 0 || !e.answered || e.held) {
          const n = Math.min(e.pending, 100_000);
          hits.push({ key, n });
          pendingTotal = Math.max(0, pendingTotal - n);
          e.pending -= n;
          e.inflight += n;
        }
      });
      newKey = false;
      lastSync = now;
      inFlight = hits.length > 0;
      return hits;
    },
    /** Console's answer: each key's hour total (which includes what was sent), its effective limit,
     *  and, when given, the binding window, when it resets and each window's cap. */
    applyAnswer(hits, answer, now = Date.now()) {
      inFlight = false;
      if (Number.isFinite(answer.free_per_hour) && answer.free_per_hour >= 0) free = Math.floor(answer.free_per_hour) * pageCost;
      const byKey = new Map();
      for (const a of answer.entries ?? []) byKey.set(a.key, a);
      const answeredHour = answer.hour ? hourOf(Date.parse(answer.hour)) : hourOf(now);
      for (const h of hits) {
        const e = entries.get(h.key);
        if (!e) continue;
        const sameHour = answeredHour === e.hour;
        if (sameHour) e.inflight = Math.max(0, e.inflight - h.n);
        const a = byKey.get(h.key);
        if (!a) {
          // Not in the answer: send it again next time.
          if (sameHour) {
            e.pending += h.n;
            pendingTotal += h.n;
          }
          continue;
        }
        e.limit = a.limit;
        if (a.level && LEVELS.includes(a.level)) e.level = a.level;
        e.answered = true;
        e.held = false;
        const at = a.resets_at ? Date.parse(a.resets_at) : NaN;
        const longer = a.window && a.window !== "hour" && WINDOWS.includes(a.window) && Number.isFinite(at);
        e.window = longer ? a.window : "hour";
        e.resetsAt = longer ? at : (e.hour + 1) * HOUR_MS;
        const caps = a.windows ?? null;
        e.hourCap = caps && caps.hour && caps.hour.limit !== undefined ? caps.hour.limit : a.limit;
        e.windowCap = longer && caps && caps[a.window] && caps[a.window].limit !== undefined ? caps[a.window].limit : e.hourCap;
        if (sameHour && Number.isFinite(a.used)) e.used = Math.max(0, a.used);
      }
    },
    /** Console couldn't be reached: what was sent is counted here again, to send next time, and the
     *  last limits stay (never everyone locked out, never unlimited). */
    failBatch(hits, now = Date.now()) {
      inFlight = false;
      for (const h of hits) {
        const e = entries.get(h.key);
        if (!e || e.hour !== hourOf(now)) continue;
        e.inflight = Math.max(0, e.inflight - h.n);
        e.pending += h.n;
        pendingTotal += h.n;
      }
    },
    size: () => entries.size,
    freeQuarters: () => free,
    /** For tests and logs. */
    peek: (key) => entries.get(key),
  };
}

const quarters = (v) => (v === null ? null : typeof v === "number" && Number.isFinite(v) && v >= 0 ? Math.floor(v) : undefined);

/** Console's sync answer, checked; null when it isn't one. A limit that isn't a number or null
 *  skips the entry (never read as "no limit"). */
export function parseSyncAnswer(body) {
  if (!body || typeof body !== "object" || !Array.isArray(body.entries)) return null;
  const entries = [];
  for (const x of body.entries) {
    if (!x || typeof x !== "object" || typeof x.key !== "string") continue;
    const limit = quarters(x.limit);
    if (limit === undefined) continue;
    const e = { key: x.key, used: quarters(x.used) ?? 0, limit, level: typeof x.level === "string" ? x.level : undefined };
    if (typeof x.window === "string" && WINDOWS.includes(x.window)) e.window = x.window;
    if (typeof x.resets_at === "string") e.resets_at = x.resets_at;
    if (x.windows && typeof x.windows === "object") {
      const w = {};
      for (const name of WINDOWS) {
        const c = x.windows[name];
        if (c && typeof c === "object") {
          const l = quarters(c.limit);
          if (l !== undefined) w[name] = { used: quarters(c.used) ?? 0, limit: l };
        }
      }
      e.windows = w;
    }
    entries.push(e);
  }
  const free = Number(body.free_per_hour);
  return {
    hour: typeof body.hour === "string" ? body.hour : undefined,
    free_per_hour: body.free_per_hour !== undefined && Number.isFinite(free) ? free : undefined,
    entries,
  };
}

// ── refusals ────────────────────────────────────────────────────────────────

const AFTER = { hour: "after the hour", day: "tomorrow (UTC)", week: "next week (from Monday, UTC)", month: "next month" };
const fmt = (n) => String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

/** Seconds until a refused key may try again: to its window's reset. */
export function retryAfterOf(d, now = Date.now()) {
  return d.window && d.window !== "hour" && Number.isFinite(d.resetsAt) ? secondsUntil(d.resetsAt, now) : secondsToNextHour(now);
}

/**
 * The 429 for a request over its limit, worded by the window that binds. `page`: a short HTML page;
 * otherwise JSON ({ error: "rate_limited", window, retry_after }). `extraHeaders` (such as CORS)
 * are added.
 */
export function tooManyRequests({ page, window = "hour", cap = null, member = false, consoleUrl, signInUrl, siteName = "Home", now = Date.now(), resetsAt, extraHeaders = {} }) {
  const retry = retryAfterOf({ window, resetsAt }, now);
  const phrase = WINDOW_PHRASE[window] ?? WINDOW_PHRASE.hour;
  const headers = { "retry-after": String(retry), "cache-control": "no-store", "x-robots-tag": "noindex", ...extraHeaders };
  if (!page) {
    return new Response(JSON.stringify({ error: "rate_limited", window, retry_after: retry, message: `Too many requests ${phrase}.` }), {
      status: 429,
      headers: { ...headers, "content-type": "application/json; charset=utf-8" },
    });
  }
  const n = cap === null || cap === undefined ? null : Math.floor(cap / PAGE_COST);
  const capText = n === null ? "" : ` (${fmt(n)})`;
  const keys = `${String(consoleUrl || "https://console.smartdrugdiscovery.org").replace(/\/$/, "")}/profile/keys`;
  const body = member
    ? `<p>Your account made more requests on this site ${phrase} than its level allows${capText}. Please try again ${AFTER[window]}. <a href="${esc(keys)}">See your level and its caps</a>.</p>`
    : `<p>More requests were made from your network ${phrase} than SmartDrugDiscovery sites allow without an account${capText}. ${
        signInUrl ? `<a href="${esc(signInUrl)}">Sign in with SmartDrugDiscovery</a> to keep going, or try` : "Please try"
      } again ${AFTER[window]}.</p>`;
  const html = `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex"><title>Too many requests</title>
<style>body{font:16px/1.5 system-ui,sans-serif;max-width:36rem;margin:4rem auto;padding:0 1rem;color:#1f2937}h1{font-size:1.4rem}a{color:#047857}</style></head>
<body><h1>Too many requests ${phrase}</h1>
${body}
<p><a href="/">${esc(siteName)}</a></p></body></html>`;
  return new Response(html, { status: 429, headers: { ...headers, "content-type": "text/html; charset=utf-8" } });
}

/** The 403 for an automated visitor who is not signed in. */
export function agentsRefused(page, extraHeaders = {}) {
  const message = "Automated visitors are not served on this site. People can use it in a browser; SDD Public (public.smartdrugdiscovery.org) is open to crawlers.";
  const headers = { "cache-control": "no-store", "x-robots-tag": "noindex", ...extraHeaders };
  return page
    ? new Response(message + "\n", { status: 403, headers: { ...headers, "content-type": "text/plain; charset=utf-8" } })
    : new Response(JSON.stringify({ error: "agents_not_served", message }), { status: 403, headers: { ...headers, "content-type": "application/json; charset=utf-8" } });
}

// ── robots.txt ──────────────────────────────────────────────────────────────

/** Link-preview fetchers by their robots.txt names: they may fetch a shared page. */
export const PREVIEW_ROBOTS = ["Slackbot", "Slackbot-LinkExpanding", "LinkedInBot", "Twitterbot", "facebookexternalhit", "Discordbot", "WhatsApp", "TelegramBot", "SkypeUriPreview"];

/** robots.txt for a site that is not open to crawlers: the home page only, previews allowed. */
export function robotsTxt(siteName) {
  return [
    `# ${siteName}. Crawlers are not served here beyond the home page; SDD Public`,
    "# (public.smartdrugdiscovery.org) is the SmartDrugDiscovery site open to crawlers.",
    "",
    ...PREVIEW_ROBOTS.map((n) => `User-agent: ${n}`),
    "Allow: /",
    "",
    "User-agent: *",
    "Allow: /$",
    "Disallow: /",
    "",
  ].join("\n");
}

// ── the sync with SDD Console ───────────────────────────────────────────────

/** SDD Console's address, from SDD_CONSOLE_URL or the default. */
export const consoleUrlFrom = (env) => (env("SDD_CONSOLE_URL") || "https://console.smartdrugdiscovery.org").replace(/\/$/, "");

/** The service client's id and secret: SDD_CONSOLE_CLIENT_ID / _SECRET, or the names the other SDD
 *  apps use (SDD_SERVICE_CLIENT_ID / _SECRET). Null when either is missing. */
export function serviceClientFrom(env) {
  const id = env("SDD_CONSOLE_CLIENT_ID") || env("SDD_SERVICE_CLIENT_ID");
  const secret = env("SDD_CONSOLE_CLIENT_SECRET") || env("SDD_SERVICE_CLIENT_SECRET");
  return id && secret ? { id, secret } : null;
}

/** Keycloak's token address: SDD_AUTH_TOKEN_URL, else SDD_AUTH_ISSUER + the token path, else the
 *  sdd realm's (as SDD Skills and SDD Connect use). */
export function tokenUrlFrom(env) {
  if (env("SDD_AUTH_TOKEN_URL")) return env("SDD_AUTH_TOKEN_URL");
  const issuer = (env("SDD_AUTH_ISSUER") || "https://auth.smartdrugdiscovery.org/realms/sdd").replace(/\/$/, "");
  return `${issuer}/protocol/openid-connect/token`;
}

/** The app's client-credentials token for SDD Console. The returned function gives null when the
 *  service client isn't set (counting stays local, with the free cap). */
export function makeServiceToken({ env, fetch: doFetch = (...a) => fetch(...a) }) {
  let cached = null;
  return async function token() {
    const client = serviceClientFrom(env);
    if (!client) return null;
    if (cached && cached.id === client.id && cached.until > Date.now()) return cached.token;
    const r = await doFetch(tokenUrlFrom(env), {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ grant_type: "client_credentials", client_id: client.id, client_secret: client.secret }).toString(),
      signal: AbortSignal.timeout(5000),
    });
    if (!r.ok) throw new Error(`Keycloak token: ${r.status}`);
    const j = await r.json();
    if (!j || !j.access_token) throw new Error("Keycloak token: no access_token in the answer");
    cached = { id: client.id, token: j.access_token, until: Date.now() + Math.max((Number(j.expires_in) || 60) - 30, 10) * 1000 };
    return cached.token;
  };
}

/** One logger per instance that says each kind of trouble once a minute, and "unconfigured" once. */
export function makeLog(log = (m) => console.error(m)) {
  let last = 0;
  let saidUnconfigured = false;
  return {
    once(m) {
      if (saidUnconfigured) return;
      saidUnconfigured = true;
      log(m);
    },
    say(m) {
      if (Date.now() - last < 60_000) return;
      last = Date.now();
      log(m);
    },
  };
}

/**
 * One sync, if one is due: POST {console}/api/v1/limits/sync with the app's client-credentials
 * token. Never throws: when Console can't be reached the counts stay here and go with the next sync.
 * deps: { app, consoleUrl, token: () => Promise<string | null>, fetch?, timeoutMs?, log? (makeLog) }
 * Returns "skipped" | "ok" | "failed" | "unconfigured".
 */
export async function syncSiteLimits(limiter, deps, now = Date.now()) {
  if (!limiter.shouldSync(now)) return "skipped";
  const hits = limiter.takeBatch(now);
  if (!hits.length) return "skipped";
  const log = deps.log ?? makeLog();
  let token;
  try {
    token = await deps.token();
  } catch (e) {
    limiter.failBatch(hits, now);
    log.say(`Site limits: no SDD Console token (${e instanceof Error ? e.message : "no answer"}); counting here with the last limits`);
    return "failed";
  }
  if (!token) {
    limiter.failBatch(hits, now);
    log.once("Site limits: SDD Console service client not set; enforcing the free cap on this instance only");
    return "unconfigured";
  }
  try {
    const r = await (deps.fetch ?? fetch)(`${deps.consoleUrl.replace(/\/$/, "")}/api/v1/limits/sync`, {
      method: "POST",
      headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
      body: JSON.stringify({ app: deps.app, hits }),
      signal: AbortSignal.timeout(deps.timeoutMs ?? 1_500),
    });
    const answer = r.ok ? parseSyncAnswer(await r.json().catch(() => null)) : null;
    if (!answer) {
      limiter.failBatch(hits, now);
      log.say(`Site limits: SDD Console answered ${r.status} to the sync; counting here with the last limits`);
      return "failed";
    }
    limiter.applyAnswer(hits, answer, Date.now());
    return "ok";
  } catch (e) {
    limiter.failBatch(hits, now);
    log.say(`Site limits: SDD Console can't be reached (${e instanceof Error ? e.name : "error"}); counting here with the last limits`);
    return "failed";
  }
}

/** The secret visitors' addresses are hashed with: SDD_RATE_SECRET, else the service client's
 *  secret, else one made for this instance (Console isn't asked then anyway). */
let instanceSecret = null;
export function rateSecret(env) {
  const client = serviceClientFrom(env);
  return (
    env("SDD_RATE_SECRET") ||
    (client && client.secret) ||
    (instanceSecret ??= hex(crypto.getRandomValues(new Uint8Array(32))))
  );
}

// ── the middleware ──────────────────────────────────────────────────────────

export const config = {
  runtime: "nodejs",
  // robots.txt is served here (host-scoped), so it is matched; other built files are not.
  matcher: ["/robots.txt", "/((?!.*\\.(?:css|js|mjs|map|png|jpe?g|gif|svg|ico|webp|avif|woff2?|ttf|otf|txt|xml|webmanifest)$).*)"],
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

/** The request's hostname, lower-cased and without any port: the Host header (what Vercel sets to the
 *  domain the visitor hit), falling back to the URL's host. */
export function hostOf(request, url) {
  const h = (request.headers.get("host") || (url && url.host) || "").trim().toLowerCase();
  return h.replace(/:\d+$/, "");
}

/** True when the SDD site limits and the bot rule apply to this host. Default: the SmartDrugDiscovery
 *  domain only — every other host (the open academic site spinner.aimed-lab.org included) is left
 *  untouched. Override with SDD_LIMITED_HOSTS (comma-separated exact hostnames). */
export function isLimitedHost(host, environment = typeof process !== "undefined" ? process.env : {}) {
  const h = (host || "").trim().toLowerCase().replace(/:\d+$/, "");
  if (!h) return false;
  const configured = String((environment && environment.SDD_LIMITED_HOSTS) || "")
    .split(",")
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean);
  if (configured.length) return configured.includes(h);
  return h === "spinner.smartdrugdiscovery.org";
}

export default async function middleware(request, context) {
  if (env("SDD_SITE_LIMITS").toLowerCase() === "off") return next();
  const url = new URL(request.url);
  // Host-scoped: only SDD hosts are limited. The academic site and everything else pass through.
  if (!isLimitedHost(hostOf(request, url))) return next();
  // On an SDD host, serve the "home page only" robots.txt from here (there is no static one).
  if (url.pathname === "/robots.txt") {
    return new Response(robotsTxt("SPINNER"), {
      status: 200,
      headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "public, max-age=3600" },
    });
  }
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
