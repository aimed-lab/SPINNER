# SPINNER: rules for every agent

What SPINNER is and how it is laid out are in `README.md`, deploying it in `DEPLOY.md`. After editing
`CHANGELOG.md`, run `python scripts/gen_whatsnew.py` and commit what it makes.

## SDD network policy (from SDD Console)

Credits, levels, plans, limits and member status are SDD Console's. This app has none of its own: don't
write one into its code, database, settings or prompts. If the console can't answer, keep to its last
answer: never let people on without a limit. Don't show what an action uses, or prices. The full rules:
`docs/network-policy.md` in aimed-lab/sdd-console.

Here that is `src/spinner/sdd_network.py`: the visitor limits and whether an admin paused SPINNER, both
read from the console. SPARCq has the same file: change both.

AI tools reach SPINNER through SDD Console's connector (`src/spinner/connector.py`): tools there only
read. `src/spinner/sdd_connector.py` is a copy from aimed-lab/sdd-console's `docs/kit`: never edit it here.

SPINNER has no sign-in, no AI and uses no credits. Before adding anything that does, give it SDD sign-in,
know people by their Keycloak `sub`, never by email, and spend through SDD Console before each such
action (`docs/kit/sdd-credits.ts` in aimed-lab/sdd-console is the helper to follow).
