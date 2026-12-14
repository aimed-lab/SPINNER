// SPINNER's sign-in with SDD accounts (SPINNER 1.146; SDD Console D-58).
//
// Load it before app.js. It asks GET /api/me how the site signs people in. When
// sign-in is off (the default, and always for a page opened from disk or run with
// the local `spinner-web` server) it does nothing. When it is required:
//
//   1. Someone not signed in sees a sign-in screen: "Sign in" (SDD sign-in, Keycloak
//      realm sdd, public client "spinner", PKCE S256) or "Join SDD".
//   2. Back from signing in, it swaps the code for tokens (kept in this tab's
//      sessionStorage only) and puts the page's address back as it was, deep links
//      included (#data=, #edges=, ?edges=), before app.js reads it.
//   3. It asks /api/me whether this person's SDD Console level and access reach
//      SPINNER. If not, the screen says why and what to do (join SPINNER in the
//      Console, or that it is for SDD developers for now).
//
// app.js sends `await sddAuth.headers()` with every /api/analyze call and passes
// refusals to `sddAuth.refused(body)`. The server checks every call itself; this
// screen only saves people a failed run.
(function () {
  "use strict";

  // Only the short-lived access token and its expiry are kept in this tab's sessionStorage, so a
  // reload keeps working for a few minutes. The refresh and ID tokens stay in memory: a script that
  // got into the page could read sessionStorage, and a refresh token would outlive the tab.
  const SESSION = "spinner-sdd-session"; // {access, exp, had}
  const PENDING = "spinner-sdd-pending"; // {state, verifier, back, preload}
  const RETURN_PARAMS = ["code", "state", "session_state", "iss", "error", "error_description"];
  const local = location.protocol === "file:";

  let config = null;
  let session = readJson(sessionStorage, SESSION);
  if (session) session = { access: session.access, exp: session.exp, had: true };
  let returnedCode = null;
  let returnError = null;
  let refreshing = null;
  let chip = null;
  let wall = null;

  function readJson(store, key) {
    try {
      const raw = store.getItem(key);
      return raw ? JSON.parse(raw) : null;
    } catch (_e) {
      return null;
    }
  }
  function writeJson(store, key, value) {
    try {
      if (value === null) store.removeItem(key);
      else store.setItem(key, JSON.stringify(value));
    } catch (_e) {}
  }

  // ---- Coming back from SDD sign-in: put the address back before app.js reads it.
  (function takeReturn() {
    if (local) return;
    const url = new URL(location.href);
    if (!RETURN_PARAMS.some((p) => url.searchParams.has(p))) return;
    const pending = readJson(sessionStorage, PENDING);
    const matches = pending && url.searchParams.get("state") === pending.state;
    if (matches && url.searchParams.has("code")) returnedCode = { code: url.searchParams.get("code"), verifier: pending.verifier };
    if (matches && url.searchParams.has("error")) returnError = url.searchParams.get("error");
    let back = null;
    if (matches && typeof pending.back === "string" && pending.back.startsWith("/") && !pending.back.startsWith("//")) back = pending.back;
    if (!back) {
      RETURN_PARAMS.forEach((p) => url.searchParams.delete(p));
      back = url.pathname + url.search + url.hash;
    }
    if (matches && typeof pending.preload === "string") {
      try {
        if (!localStorage.getItem("spinnerPreload")) localStorage.setItem("spinnerPreload", pending.preload);
      } catch (_e) {}
    }
    writeJson(sessionStorage, PENDING, null);
    history.replaceState(null, "", back);
  })();

  // A network handed over from GeneTerrain; app.js consumes it at once, so keep a copy for a sign-in round trip.
  let preload = null;
  try {
    preload = localStorage.getItem("spinnerPreload");
  } catch (_e) {}

  function preloadHash() {
    try {
      const cfg = preload ? JSON.parse(preload) : null;
      if (!cfg || typeof cfg.edgeText !== "string" || !cfg.edgeText.trim()) return "";
      const data = { text: cfg.edgeText };
      if (cfg.iterations != null) data.iterations = Number(cfg.iterations);
      if (cfg.device) data.device = String(cfg.device);
      if (cfg.includeNovel != null) data.includeNovel = !!cfg.includeNovel;
      const utf8 = new TextEncoder().encode(JSON.stringify(data));
      return `#data=${b64url(utf8)}`;
    } catch (_e) {
      return "";
    }
  }

  // ---- PKCE helpers
  function b64url(bytes) {
    let s = "";
    bytes.forEach((b) => (s += String.fromCharCode(b)));
    return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }
  function randomString(n) {
    const a = new Uint8Array(n);
    crypto.getRandomValues(a);
    return b64url(a);
  }
  async function challengeOf(verifier) {
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
    return b64url(new Uint8Array(digest));
  }
  const endpoint = (name) => `${config.issuer}/protocol/openid-connect/${name}`;
  const redirectUri = () => `${config.site}/`;

  async function signIn(secondFactor) {
    const verifier = randomString(48);
    const st = randomString(24);
    writeJson(sessionStorage, PENDING, { state: st, verifier, back: location.pathname + location.search + location.hash, preload });
    const q = new URLSearchParams({
      client_id: config.client_id,
      redirect_uri: redirectUri(),
      response_type: "code",
      scope: "openid",
      state: st,
      code_challenge: await challengeOf(verifier),
      code_challenge_method: "S256",
    });
    // The Console asks for a second factor for SPINNER: ask SDD sign-in for it.
    if (secondFactor === true && Array.isArray(config.mfa_acr) && config.mfa_acr.length) q.set("acr_values", config.mfa_acr.join(" "));
    location.assign(`${endpoint("auth")}?${q}`);
  }

  function signOut() {
    const idToken = session && session.idToken;
    setSession(null);
    const q = new URLSearchParams({ client_id: config.client_id, post_logout_redirect_uri: redirectUri() });
    if (idToken) q.set("id_token_hint", idToken);
    location.assign(`${endpoint("logout")}?${q}`);
  }

  function setSession(s) {
    session = s;
    writeJson(sessionStorage, SESSION, s ? { access: s.access, exp: s.exp, had: true } : null);
  }

  async function tokenRequest(fields) {
    const r = await fetch(endpoint("token"), {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ client_id: config.client_id, ...fields }),
    });
    if (!r.ok) throw new Error(`sign-in answered ${r.status}`);
    const t = await r.json();
    const now = Date.now();
    setSession({
      access: t.access_token,
      refresh: t.refresh_token || null,
      idToken: t.id_token || (session && session.idToken) || null,
      exp: now + (Number(t.expires_in) || 60) * 1000,
      refreshExp: t.refresh_expires_in ? now + Number(t.refresh_expires_in) * 1000 : 0,
    });
  }

  async function freshToken() {
    if (!session || !session.access) return null;
    if (session.exp - 30000 > Date.now()) return session.access;
    if (!session.refresh || (session.refreshExp && session.refreshExp < Date.now())) {
      setSession(null);
      return null;
    }
    if (!refreshing) {
      refreshing = tokenRequest({ grant_type: "refresh_token", refresh_token: session.refresh })
        .catch(() => setSession(null))
        .finally(() => (refreshing = null));
    }
    await refreshing;
    return session ? session.access : null;
  }

  // ---- The screen
  function framed() {
    try {
      return window.top !== window.self;
    } catch (_e) {
      return true;
    }
  }
  function button(label, onClick, primary) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = label;
    b.className = primary ? "sddWallBtn primary" : "sddWallBtn";
    b.addEventListener("click", onClick);
    return b;
  }
  function link(label, href, primary) {
    const a = document.createElement("a");
    a.textContent = label;
    a.href = href;
    a.rel = "noopener";
    a.className = primary ? "sddWallBtn primary" : "sddWallBtn";
    return a;
  }

  function showWall(code, message) {
    hideChip();
    if (!wall) {
      wall = document.createElement("div");
      wall.id = "sddWall";
      wall.setAttribute("role", "dialog");
      wall.setAttribute("aria-modal", "true");
      wall.setAttribute("aria-labelledby", "sddWallTitle");
      document.body.appendChild(wall);
    }
    wall.replaceChildren();
    const card = document.createElement("div");
    card.className = "sddWallCard";
    const title = document.createElement("h1");
    title.id = "sddWallTitle";
    const text = document.createElement("p");
    const actions = document.createElement("div");
    actions.className = "sddWallActions";
    const recheck = () => {
      hideWall();
      start(true);
    };
    if (code === "sign_in") {
      title.textContent = "Sign in to use SPINNER";
      text.textContent = message || "SPINNER is part of SmartDrugDiscovery. Sign in with your SDD account to build and score networks.";
      if (framed()) {
        // SDD sign-in won't open inside another site's frame, so sign in where SPINNER is its own page.
        text.textContent = "SPINNER needs an SDD sign-in, which can't happen inside this frame. Open SPINNER in its own tab to sign in.";
        const open = link("Open SPINNER", config.site + location.pathname + location.search + location.hash, true);
        open.target = "_blank";
        actions.append(open, link("Join SDD", config.signup_url));
      } else {
        actions.append(button("Sign in", () => signIn(false), true), link("Join SDD", config.signup_url));
      }
    } else if (code === "second_factor") {
      title.textContent = "Sign in with your second factor";
      text.textContent = message || "SPINNER asks for a second sign-in step.";
      actions.append(button("Sign in again", () => signIn(true), true), button("Sign out", signOut));
    } else if (code === "join") {
      title.textContent = "Join SPINNER";
      text.textContent = message || "Join SPINNER in SDD Console first: it takes one click.";
      actions.append(link("Join in SDD Console", config.join_url, true), button("I've joined", recheck), button("Sign out", signOut));
    } else if (code === "level") {
      title.textContent = "SPINNER isn't open to your account yet";
      text.textContent = message || "SPINNER is open to SDD developers (center members) for now.";
      actions.append(button("Check again", recheck), button("Sign out", signOut));
    } else if (code === "suspended" || code === "paused") {
      title.textContent = code === "paused" ? "SPINNER is paused" : "Your access is suspended";
      text.textContent = message;
      actions.append(button("Check again", recheck), button("Sign out", signOut));
    } else {
      title.textContent = "SPINNER can't check your sign-in";
      text.textContent = message || "Try again in a minute.";
      actions.append(button("Try again", recheck, true));
    }
    card.append(title, text, actions);
    wall.append(card);
    document.body.classList.add("sddWalled");
    const first = actions.querySelector(".primary") || actions.firstChild;
    if (first) first.focus();
  }
  function hideWall() {
    if (wall) wall.remove();
    wall = null;
    document.body.classList.remove("sddWalled");
  }
  function showChip(name) {
    hideChip();
    chip = document.createElement("div");
    chip.id = "sddAccount";
    const who = document.createElement("span");
    who.textContent = name || "Signed in";
    chip.append(who, button("Sign out", signOut));
    document.body.appendChild(chip);
  }
  function hideChip() {
    if (chip) chip.remove();
    chip = null;
  }

  // ---- Start
  async function check() {
    const hadSession = !!session;
    const token = await freshToken();
    // Signed in earlier in this tab, and the access token ran out over a reload: SDD sign-in still
    // knows them, so go straight back through it rather than asking again.
    if (!token && hadSession && !returnError && !framed()) return signIn();
    if (!token) return showWall("sign_in", returnError ? "Signing in didn't finish. Try again." : "");
    let r, body;
    try {
      r = await fetch("/api/me", { headers: { Authorization: `Bearer ${token}` }, cache: "no-store" });
      body = await r.json();
    } catch (_e) {
      return showWall("unavailable", "");
    }
    if (r.status === 401) {
      setSession(null);
      return showWall("sign_in", body.error);
    }
    if (!body.allowed) return showWall(body.code || "unavailable", body.error);
    hideWall();
    showChip(body.name);
  }

  async function start(again) {
    if (local) return;
    if (!config || again) {
      try {
        const r = await fetch("/api/me", { cache: "no-store" });
        const body = r.ok ? await r.json() : null;
        config = body && body.signIn ? body.signIn : null;
      } catch (_e) {
        config = null; // e.g. the local spinner-web server, which has no /api/me
      }
    }
    if (!config || config.sign_in !== "required") return;
    if (config.site && location.origin !== config.site) {
      // Sign-in returns only to SPINNER's own site (spinner.smartdrugdiscovery.org). A network handed
      // over from GeneTerrain sits in this site's localStorage, which the other site can't read, so
      // it travels in the address as a #data= deep link (only when the address carries none).
      location.replace(config.site + location.pathname + location.search + (location.hash || preloadHash()));
      return new Promise(() => {});
    }
    if (returnedCode) {
      const { code, verifier } = returnedCode;
      returnedCode = null;
      try {
        await tokenRequest({ grant_type: "authorization_code", code, code_verifier: verifier, redirect_uri: redirectUri() });
      } catch (_e) {
        setSession(null);
        returnError = "exchange";
      }
    }
    await check();
  }

  const ready = start(false).catch(() => {});

  window.sddAuth = {
    ready,
    /** Headers for /api/analyze: the person's SDD token when sign-in is required. */
    async headers() {
      await ready;
      if (!config || config.sign_in !== "required") return {};
      const token = await freshToken();
      return token ? { Authorization: `Bearer ${token}` } : {};
    },
    /** A refusal from /api/analyze: show why. True when it was a sign-in refusal. */
    refused(body) {
      if (!config || !body || !body.code) return false;
      if (body.code === "sign_in") setSession(null);
      if (["sign_in", "second_factor", "join", "level", "suspended", "paused", "unavailable", "not_set_up"].includes(body.code)) {
        showWall(body.code, body.error);
        return true;
      }
      return false;
    },
  };
})();
