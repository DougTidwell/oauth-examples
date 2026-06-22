# Altinity ClickHouse OAuth Demo

Three examples showing the same Keycloak realm, ClickHouse roles, and access control
working across different clients: Grafana dashboards, a web application, and an LLM
via the Altinity MCP server.

## Quick start

All three examples share one Keycloak server and one ClickHouse server. Start what you need:

```bash
# All three examples
docker compose --profile grafana --profile webapp --profile mcp up

# Just the Grafana example
docker compose --profile grafana up

# Just the web app
docker compose --profile webapp up

# Just the MCP server (for Claude Desktop)
docker compose --profile mcp up

# Just Keycloak + ClickHouse (for token_demo.sh)
docker compose up
```

## Users

| User  | Password | ClickHouse access (via token) | Grafana role  |
|-------|----------|-------------------------------|---------------|
| amara | amara    | raw + analytics + reports     | Admin         |
| helen | helen    | analytics + reports           | Editor        |
| mateo | mateo    | reports only                  | Viewer        |
| priya | priya    | analytics + reports (token)   | Editor        |
| priya | priya    | reports only (password)       | —             |
| demo  | demo     | raw + analytics + reports     | Admin         |

Priya is also defined as a native ClickHouse user with password auth. Her token-based
access (via Keycloak group `clickhouse-analysts`) gives her more than her local grant.

## Example 1: Grafana — http://localhost:3000

Log in via Keycloak. Each user sees only the dashboards their role permits:
- Mateo (Viewer): Executive Overview only
- Helen / Priya (Editor): Executive Overview + Analytics Dashboard
- Amara / demo (Admin): all three dashboards including raw data

## Example 2: Web app — http://localhost:5000

A minimal Flask app that authenticates via Keycloak and runs ClickHouse queries
server-side using the user's Bearer token. No CORS — the browser only talks to
Flask, Flask talks to ClickHouse.

Log in as different users and run the suggested queries to see access control
enforced at the ClickHouse level: same app, same queries, different results
depending on who's logged in.

## Example 3: MCP server — Claude Desktop

The Altinity MCP server runs in OAuth forward mode: it passes the user's Bearer
token directly to ClickHouse without validating it locally. ClickHouse enforces
the same role-based access control as the other two examples.

Add this to your Claude Desktop config (`~/Library/Application Support/Claude/claude_desktop_config.json`
on macOS, `%APPDATA%\Claude\claude_desktop_config.json` on Windows):

```json
{
  "mcpServers": {
    "clickhouse-oauth": {
      "url": "http://localhost:8081/mcp",
      "transport": "http"
    }
  }
}
```

Restart Claude Desktop. It will discover the OAuth configuration automatically,
open a browser window for Keycloak login, and then connect. Ask Claude to query
the database — it can only see what the logged-in user's Keycloak groups permit.

Try logging in as different users and asking the same question ("how many orders
are in the database?") to see ClickHouse return different results or reject the
query entirely based on the user's roles.

## Token demo (CLI)

```bash
bash token_demo.sh
```

Shows token-based auth for all users via `clickhouse-client --jwt`, including
the Priya contrast (password vs token access).

## How access control works

```
Keycloak group          roles_transform      ClickHouse role         Access
──────────────────────  ───────────────────  ──────────────────────  ──────────────────────
clickhouse-readers   →  clickhouse_readers → reader_role          →  reports.* only
clickhouse-analysts  →  clickhouse_analysts→ analytics + reports  →  analytics.* + reports.*
clickhouse-admins    →  clickhouse_admins  → everything           →  raw.* + analytics.* + reports.*
```

The same Keycloak realm serves all three examples. Adding a user to a Keycloak group
immediately affects their access in Grafana, the web app, and via the MCP server —
no changes needed in ClickHouse.

## Data

2,000 synthetic e-commerce orders (2024-01-01 to 2024-12-30) loaded into:
- `raw.orders` — full rows with customer PII and cost data (admins only)
- `analytics.orders` — derived revenue and margin columns (analysts+)
- `reports.monthly_revenue` — aggregated by month/region/category (all users)
- `reports.product_performance` — one row per product (all users)
- `reports.channel_summary` — one row per channel (all users)
