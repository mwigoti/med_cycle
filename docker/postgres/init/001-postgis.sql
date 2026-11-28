CREATE EXTENSION IF NOT EXISTS postgis;
CREATE DATABASE template_postgis TEMPLATE template0;
\connect template_postgis
CREATE EXTENSION IF NOT EXISTS postgis;
ALTER DATABASE template_postgis IS_TEMPLATE true;
