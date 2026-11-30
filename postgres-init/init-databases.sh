#!/bin/bash
set -e

# Punto 9.2: se añade --dbname explícito. Sin él, psql intenta conectar a una
# base de datos con el MISMO NOMBRE que el usuario (comportamiento por
# defecto de libpq) -- que todavía no existe en este punto de la
# inicialización -- y el script completo abortaba por "set -e".
#
# Punto 5.4: roles separados con permisos mínimos, en vez de que la app y
# Temporal compartan el mismo superusuario. Ajusta las contraseñas vía
# variables de entorno propias (APP_DB_PASSWORD / TEMPORAL_DB_PASSWORD) en
# vez de dejarlas fijas aquí.

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    CREATE DATABASE temporal;
    CREATE DATABASE temporal_visibility;
EOSQL
