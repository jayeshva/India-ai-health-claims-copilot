#!/bin/sh
# Writes the nginx config from env when the container starts (runs from /docker-entrypoint.d/).
#   PORT          port to listen on (Cloud Run sets 8080; default 80)
#   API_UPSTREAM  where /api/ goes: http://api:8000 under docker compose, or the API's https:// Cloud Run URL.
#                 Leave it empty when a load balancer routes /api/* to the API itself: this container then serves
#                 only the web app.
set -e
PORT="${PORT:-80}"
CONF=/etc/nginx/conf.d/default.conf
{
  # keep the scheme the browser used (a load balancer or Cloud Run front sends X-Forwarded-Proto: https)
  echo "map \$http_x_forwarded_proto \$claimproof_proto { default \$http_x_forwarded_proto; '' \$scheme; }"
  echo "server {"
  echo "  listen ${PORT};"
  echo "  client_max_body_size 320m;"
  echo "  root /usr/share/nginx/html;"
  echo "  location = /healthz { access_log off; return 200 'ok'; }"
  if [ -n "$API_UPSTREAM" ]; then
    HOST=$(echo "$API_UPSTREAM" | sed -E 's#^https?://##; s#/.*$##')
    echo "  location /api/ {"
    echo "    proxy_pass ${API_UPSTREAM};"
    echo "    proxy_read_timeout 300s;"
    case "$API_UPSTREAM" in
      https://*)   # another Cloud Run service: it routes by its own host name
        echo "    proxy_set_header Host ${HOST};"
        echo "    proxy_ssl_server_name on;"
        echo "    proxy_set_header X-Forwarded-Host \$host;" ;;
      *)
        echo "    proxy_set_header Host \$host;" ;;
    esac
    echo "    proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;"
    echo "    proxy_set_header X-Forwarded-Proto \$claimproof_proto;"
    echo "  }"
  fi
  echo "  location /assets/ { expires 1y; add_header Cache-Control \"public, immutable\"; }"
  echo "  location / { try_files \$uri /index.html; add_header Cache-Control \"no-cache\"; }"
  echo "}"
} > "$CONF"
echo "claimproof web: port ${PORT}, /api -> ${API_UPSTREAM:-load balancer}"
