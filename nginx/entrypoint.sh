#!/bin/sh
# este archivo es para el compose de producción

set -e

case "$ALLOWED_INGEST_IP" in
  *"<"*|*">"*|"")
    echo "ERROR: ALLOWED_INGEST_IP no fue configurado con un valor real (${ALLOWED_INGEST_IP})" >&2
    exit 1
    ;;
esac

# Punto 9.3: se restringe explícitamente la lista de variables que envsubst
# debe sustituir. Sin esa lista, envsubst reemplaza CUALQUIER $variable que
# encuentre en el template -- incluidas las propias de nginx ($host,
# $remote_addr, $scheme, $http_upgrade), que no son variables de entorno
# reales y quedarían sustituidas por cadenas vacías, rompiendo el proxy.
envsubst '${ALLOWED_INGEST_IP}' < /etc/nginx/templates/nginx.conf.template > /etc/nginx/nginx.conf
exec nginx -g "daemon off;"
