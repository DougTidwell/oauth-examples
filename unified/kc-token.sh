#!/usr/bin/env bash
# Usage: kc-token <username>
# Gets a Keycloak access token (username and password are the same),
# prints it, and copies it to the clipboard.
set -euo pipefail

user="${1:?Usage: kc-token <username>}"

response=$(curl -s -X POST \
  https://doug-keycloak.ngrok.app/realms/grafana/protocol/openid-connect/token \
  -d grant_type=password \
  -d client_id=webapp-client \
  -d client_secret=webapp-secret \
  -d username="$user" \
  -d password="$user" \
  -d scope=openid)

token=$(echo "$response" | jq -r '.access_token // empty')

if [[ -z "$token" ]]; then
  echo "Failed to get a token for '$user':" >&2
  echo "$response" | jq -r '.error_description // .error // .' >&2
  exit 1
fi

echo -n "$token" | pbcopy
echo "Token for $user copied to clipboard." >&2
echo "$token"