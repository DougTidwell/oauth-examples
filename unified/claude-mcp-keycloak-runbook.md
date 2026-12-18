# Connecting Claude.ai to the Altinity ClickHouse MCP Server via Keycloak OAuth

## What this is

This sets up a **custom connector** in Claude.ai that lets Claude query a ClickHouse
database (via Altinity's managed offering) directly during conversations. The MCP
server sits in front of ClickHouse and handles the actual queries; Keycloak sits in
front of the MCP server and handles authentication, so only authorized users (you)
can get Claude to run queries against the data.

**The three pieces:**

1. **ClickHouse** — the actual database (`raw.orders`, etc.)
2. **MCP server** (`doug-mcp.ngrok.app`) — translates Claude's tool calls into SQL
   queries against ClickHouse, exposed over the internet via ngrok
3. **Keycloak** (`doug-keycloak.ngrok.app`) — the OAuth authorization server that
   issues tokens proving "this request is really from Doug, via Claude"

Claude never talks to ClickHouse directly, and never sees a raw database password.
It gets a short-lived OAuth token from Keycloak and presents that token to the MCP
server on every request.

## Why OAuth at all

Without auth, anyone who discovered the ngrok URL could point their own tools at
the MCP server and query the data. OAuth means the MCP server only accepts
requests carrying a valid token, and Keycloak only issues tokens to people who
successfully log in — so the ngrok URL being public isn't enough on its own to get
access.

## The OAuth flow, end to end

1. You click **Connect** in Claude.ai's connector settings.
2. Claude redirects your browser to Keycloak's `/auth` endpoint, requesting an
   authorization code. This request includes a `redirect_uri` — the fixed URL
   Claude tells Keycloak to send you back to once you've logged in:
   `https://claude.ai/api/mcp/auth_callback`.
3. You log in on Keycloak's login page (or get silently re-authenticated if you
   already have an active session).
4. Keycloak redirects your browser back to Claude's callback URL, with a
   short-lived **authorization code** attached.
5. Claude's backend (not your browser) sends that code to Keycloak's `/token`
   endpoint, along with the MCP client's `client_id` and `client_secret`, and
   exchanges it for an **access token** (and, since we requested `offline_access`,
   a **refresh token** so Claude doesn't need you to re-login constantly).
6. From then on, every time Claude calls a tool on the MCP server, it attaches
   that access token. The MCP server validates the token against Keycloak before
   running any query.

This is standard OAuth 2.1 Authorization Code flow with PKCE — nothing custom
about it. PKCE means Claude also sends a `code_challenge` up front and a matching
`code_verifier` at the token exchange step, which prevents anyone who intercepts
the authorization code mid-flow from being able to redeem it themselves.

## Key configuration pieces

### Keycloak client (`mcp-client`)

Defined in the `grafana` realm. Important settings:

| Setting | Value | Why |
|---|---|---|
| Client authentication | ON (confidential client) | Claude's token exchange happens server-side at Anthropic, which can safely hold a secret — so there's no reason to weaken this to a public client |
| Standard flow enabled | ON | Enables the authorization_code + redirect flow Claude needs |
| Valid redirect URIs | includes `https://claude.ai/api/mcp/auth_callback` (and `.com` as a hedge, in case Anthropic migrates the callback domain) | Keycloak refuses to redirect anywhere not on this list — this is the check that failed early on with "Invalid parameter: redirect_url" |
| Client secret | shared value, entered into Claude's connector "Advanced settings" | Proves to Keycloak that the token exchange request really came from Claude, not an impostor holding a leaked `client_id` |

### Default role: `offline_access`

Assigned via **Realm settings → User registration → Default roles** so any user
in the realm gets it automatically. Without this, Keycloak rejects the
`offline_access` scope Claude requests, with error
`"Offline tokens not allowed for the user or client"` — this is what lets Claude
keep the connection alive without you re-approving every session.

### MCP server (`config.yaml`)

The `oauth` block points the MCP server at Keycloak as its trusted issuer:

```yaml
oauth:
  enabled: true
  issuer: "https://doug-keycloak.ngrok.app/realms/grafana"
  audience: "https://doug-mcp.ngrok.app"
  client_id: "mcp-client"
  client_secret: "mcp-secret"
  scopes: ["openid", "email", "profile"]
```

The MCP server itself never issues or validates passwords — it just checks that
incoming requests carry a token signed by this issuer, for this audience.

## Problems we hit and how we diagnosed them

Useful as a troubleshooting checklist if this breaks again:

| Symptom | Cause | Fix |
|---|---|---|
| `Invalid parameter: redirect_url` from Keycloak | Claude's callback URL wasn't in the client's Valid Redirect URIs | Added `https://claude.ai/api/mcp/auth_callback` to the list |
| `mcp-client` missing from Clients list | Was looking at the wrong realm (`master` instead of `grafana`) in the admin console | Switch realm in the top-left selector |
| `401` on `/token`, then `401`s on `/mcp` | Token exchange itself failing (client secret mismatch) — the redirect had already succeeded | Isolated with a direct `curl` against the token endpoint using `client_credentials` grant, which tests client auth independent of the full browser flow |
| `unauthorized_client` / `Invalid client or Invalid client credentials` | Stale or mistyped client secret | Re-copied secret fresh from Keycloak's Credentials tab (never retyped by hand) |
| `unauthorized_client` / `Client not enabled to retrieve service account` | Red herring — only relevant to the `client_credentials` grant used for curl testing, not the real `authorization_code` flow Claude uses | Ignored; not a real problem |
| `CODE_TO_TOKEN_ERROR`, `Offline tokens not allowed for the user or client` | User didn't have the `offline_access` realm role | Added `offline_access` as a default role for the realm |

**General debugging lesson:** ngrok's console only shows HTTP status codes, not
response bodies. When something 401s, the real answer lives in Keycloak's own
server logs (`type="CODE_TO_TOKEN_ERROR"` etc.) or in a manual `curl` reproduction
against the token endpoint — status codes alone aren't enough to diagnose OAuth
failures.

## Reproducing this from scratch (Docker Compose)

To make a fresh `docker compose up` come up in this working state automatically:

1. Export the current live Keycloak realm config (captures the redirect URI,
   default role, and other admin-console changes made outside the original
   `grafana-realm.json` file):
   ```bash
   docker exec -it <keycloak-container> \
     /opt/keycloak/bin/kc.sh export \
     --dir /tmp/export --realm grafana --users realm_file
   docker cp <keycloak-container>:/tmp/export/grafana-realm.json ./grafana-realm.json
   ```
   Re-template the exported secret back to `${MCP_CLIENT_SECRET}` before
   committing — the raw export contains the live secret in plaintext.

2. In `docker-compose.yml`, mount the realm file and set Keycloak to import it on
   startup:
   ```yaml
   services:
     keycloak:
       command: start-dev --import-realm
       volumes:
         - ./grafana-realm.json:/opt/keycloak/data/import/grafana-realm.json
       environment:
         MCP_CLIENT_SECRET: ${MCP_CLIENT_SECRET}
         MCP_HOST: ${MCP_HOST}
   ```

3. Note: most Keycloak versions only import a realm on first creation, not on
   every restart — so this reproduces a *fresh* environment correctly, but won't
   overwrite an already-running realm if you tweak the file later. Wipe the
   Keycloak DB volume (or use an overwrite import strategy) if you need
   config-file changes to take effect on an existing setup.

## Security notes for later

- `demo-secret-change-me` (the MCP server's `signing_secret`) and the Keycloak
  client secret should both be rotated before this is anything other than a
  local demo — they're currently exposed to anyone who can reach the public
  ngrok URLs.
- `mcp-client` is a confidential client on purpose. If this setup is ever
  extended to Claude Code (CLI) rather than Claude.ai, that would need its own
  public client with PKCE-only auth, since Claude Code runs locally and can't
  safely hold a secret.
- The `orders` data currently includes many `@example.org` addresses — a
  reserved placeholder domain — suggesting at least part of this dataset is
  synthetic/seed data rather than real customer records. Worth confirming
  before treating query results as representing real customers.
