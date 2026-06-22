# Grafana Branding

Grafana OSS supports limited login page branding via env vars.
These are already wired into docker-compose.yml — just supply the files.

## What you can change

| Env var | What it does | Value in docker-compose |
|---|---|---|
| GF_APP_TITLE | Browser tab title | Set to "Altinity Demo" |
| GF_AUTH_LOGIN_BACKGROUND_IMAGE | Login page background | Points to a Grafana public path |

## Login background image

Grafana can show a custom background on the login page. The image must be
served from Grafana's own static file path. The easiest approach:

1. Put your image at `grafana/public/img/altinity-bg.png`
2. Mount it into the container:
   ```yaml
   - ./grafana/public/img/altinity-bg.png:/usr/share/grafana/public/img/altinity-bg.png:ro
   ```
3. Set the env var:
   ```yaml
   - GF_AUTH_LOGIN_BACKGROUND_IMAGE=img/altinity-bg.png
   ```

Recommended image size: 1920×1080 px. Grafana centers and covers it.

## What you cannot change in OSS

- The Grafana wordmark/logo on the login page (Enterprise only)
- The login form HTML structure
- Adding arbitrary links or text to the login page without overriding
  the compiled frontend (not practical)

For a demo, the background image + tab title is usually enough to signal
"this is an Altinity thing" without needing Enterprise features.
