"""
Web application demonstrating OAuth + ClickHouse access control.

The browser talks to this Flask app (same origin, no CORS).
Flask holds the OAuth tokens server-side and queries ClickHouse
on the user's behalf, forwarding their Bearer token so ClickHouse
enforces role-based access control exactly as it does for Grafana.
"""

import os
from functools import wraps
from urllib.parse import urlencode

import requests
from flask import Flask, redirect, request, session, url_for, render_template

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET", "dev-secret-change-in-production")

# ── OAuth / Keycloak config ────────────────────────────────────────────────────

# KC_INTERNAL: used for server-to-server calls (token exchange, userinfo).
# Reachable from inside Docker via the service name.
KC_INTERNAL     = os.environ.get("KEYCLOAK_INTERNAL_URL", "http://keycloak:8080")

# KC_EXTERNAL: used for browser redirects (the authorization URL).
# Must be reachable from the user's browser, i.e. localhost.
KC_EXTERNAL     = os.environ.get("KEYCLOAK_EXTERNAL_URL", "http://localhost:8080")

REALM           = os.environ.get("KEYCLOAK_REALM", "grafana")
CLIENT_ID       = os.environ.get("OAUTH_CLIENT_ID", "webapp-client")
CLIENT_SECRET   = os.environ.get("OAUTH_CLIENT_SECRET", "webapp-secret")
REDIRECT_URI    = os.environ.get("OAUTH_REDIRECT_URI", "http://localhost:5001/callback")

KC_REALM_INT    = f"{KC_INTERNAL}/realms/{REALM}/protocol/openid-connect"
KC_REALM_EXT    = f"{KC_EXTERNAL}/realms/{REALM}/protocol/openid-connect"

AUTH_URL        = f"{KC_REALM_EXT}/auth"        # browser follows this
TOKEN_URL       = f"{KC_REALM_INT}/token"       # Flask calls this
USERINFO_URL    = f"{KC_REALM_INT}/userinfo"    # Flask calls this
LOGOUT_URL      = f"{KC_REALM_EXT}/logout"      # browser follows this

# ── ClickHouse config ──────────────────────────────────────────────────────────

CH_URL = os.environ.get("CLICKHOUSE_URL", "http://clickhouse:8123")

# ── Auth helpers ───────────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "access_token" not in session:
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


def ch_query(sql):
    """Run a SQL query against ClickHouse using the session's access token."""
    resp = requests.get(
        CH_URL,
        params={"query": sql},
        headers={"Authorization": f"Bearer {session['access_token']}"},
        timeout=10,
    )
    if resp.status_code == 200:
        return resp.text.strip(), None
    return None, resp.text.strip()


# ── Routes ─────────────────────────────────────────────────────────────────────

@app.route("/")
@login_required
def index():
    return render_template(
        "index.html",
        user=session.get("user"),
        groups=session.get("groups", []),
    )


@app.route("/login")
def login():
    params = {
        "client_id": CLIENT_ID,
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "scope": "openid profile email",
    }
    return redirect(f"{AUTH_URL}?{urlencode(params)}")


@app.route("/callback")
def callback():
    code = request.args.get("code")
    if not code:
        return "Missing authorization code", 400

    # Exchange code for tokens — server-to-server, uses internal URL
    resp = requests.post(TOKEN_URL, data={
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": REDIRECT_URI,
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
    })
    resp.raise_for_status()
    tokens = resp.json()

    session["access_token"] = tokens["access_token"]
    session["refresh_token"] = tokens.get("refresh_token")

    # Fetch user info — server-to-server, uses internal URL
    userinfo = requests.get(
        USERINFO_URL,
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    ).json()

    session["user"] = userinfo.get("preferred_username")
    session["groups"] = userinfo.get("groups", [])

    return redirect(url_for("index"))


@app.route("/logout")
def logout():
    refresh_token = session.pop("refresh_token", None)
    session.clear()
    if refresh_token:
        requests.post(f"{KC_REALM_INT}/logout", data={
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "refresh_token": refresh_token,
        })
    params = {
        "client_id": CLIENT_ID,
        "post_logout_redirect_uri": os.environ.get("OAUTH_REDIRECT_URI", "http://localhost:5001/callback").replace("/callback", "/"),
    }
    return redirect(f"{LOGOUT_URL}?{urlencode(params)}")


@app.route("/query")
@login_required
def query():
    sql = request.args.get("sql", "SELECT currentUser()").strip()

    first_word = sql.split()[0].upper() if sql.split() else ""
    if first_word not in ("SELECT", "WITH", "SHOW", "DESCRIBE", "EXPLAIN"):
        return render_template(
            "index.html",
            user=session.get("user"),
            groups=session.get("groups", []),
            sql=sql,
            error="Only SELECT queries are allowed.",
        )

    result, error = ch_query(sql)
    return render_template(
        "index.html",
        user=session.get("user"),
        groups=session.get("groups", []),
        sql=sql,
        result=result,
        error=error,
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
