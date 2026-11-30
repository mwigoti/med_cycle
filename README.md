# MedCycle

MedCycle is a frontend demonstration for geospatial healthcare resource intelligence. It pairs a public product story with a decision-support workspace for Kenya and Nigeria.

## Run locally

```sh
npm install
npm run dev
```

Build the static frontend with `npm run build` and preview it with `npm run preview`.

## Demo data and map

All facility, inventory, operational, impact and scenario values in this version are simulated. They are not live health system records, verified surveillance reports, measured outcomes or official facility registry extracts. Country and administrative configurations are illustrative and do not imply partnerships or integrations.

The maps use MapLibre GL JS with the public CARTO Positron style and simulated facility points. Basemap attribution is displayed by MapLibre. Set `VITE_MAP_STYLE_URL` to a MapLibre-compatible style URL to use another style. A production deployment should confirm the provider's usage terms and service limits and supply properly licensed, validated boundaries and operational data.

## Architecture

- `src/data.ts` contains typed country configuration and simulated records.
- `src/MapView.tsx` contains the reusable MapLibre map, facility clustering and status styling.
- `src/App.tsx` contains public and application experiences, routing and interactions.
- `src/styles.css` contains the responsive design system and application styling.

The data module is intentionally isolated from the screens so typed service calls can replace local mock records when an API is available. No backend, live integration, transfer execution or autonomous decision-making is configured.

## Backend planning documents

These documents describe the modular-monolith backend and the current frontend integration contracts. Live operational data sources have not been configured.

- [Architecture](docs/backend-architecture.md)
- [Database schema](docs/database-schema.md)
- [API contract](docs/api-contract.md)
- [Data dictionary](docs/data-dictionary.md)
- [Security and permissions](docs/security-and-permissions.md)
- [Implementation roadmap](docs/backend-implementation-roadmap.md)
- [Inventory API integration](docs/inventory-api-integration.md)
- [Generated API OpenAPI](docs/openapi-medcycle.yaml)
- [Surveillance and capacity API integration](docs/surveillance-capacity-api-integration.md)
- [Forecasting and expiry integration](docs/forecasting-and-expiry-integration.md)

## Backend foundation

The Django backend is a modular monolith with inventory, surveillance, facility capacity, forecasting, prioritisation, resource optimisation, logistics routing, and an auditable stock-transfer workflow. Live operational data imports and validated procurement decision models are not configured.

### Run with Docker Compose

Requirements: Docker Engine with the Compose plugin.

```sh
cp .env.example .env
docker compose up --build
```

Compose starts PostgreSQL/PostGIS and Redis, applies migrations, then starts the Django/Gunicorn API and Celery worker. The development-only values in `.env.example` are placeholders; replace them for any shared or deployed environment. `.env` is ignored by git and Docker builds.

The API is available at `http://localhost:8000/`. Swagger UI is at `/api/docs/`, ReDoc at `/api/redoc/`, OpenAPI JSON at `/api/schema/`, versioned API root at `/api/v1/`, and liveness/readiness checks at `/health/live/` and `/health/ready/`.

Run the test suite in Compose:

```sh
docker compose --profile test run --rm test
```

The test database uses the PostGIS-enabled `template_postgis` database created by the PostgreSQL init script. For a non-container local Python environment, install `requirements/dev.txt`, ensure native PostgreSQL with PostGIS and Redis are running, copy `.env.example` to `.env`, and set `DATABASE_URL`, `REDIS_URL`, and `CELERY_RESULT_BACKEND` to those local service ports. Then run `python manage.py migrate`, `python manage.py runserver`, and `pytest`. For example, this workspace’s temporary local services use `postgis://medcycle:localdev@127.0.0.1:55433/medcycle` and `redis://127.0.0.1:6380/0`.

### Settings modules and dependency sets

- `config.settings.development`: local debugging and public API documentation.
- `config.settings.testing`: test database template, eager Celery execution, and test-only values.
- `config.settings.production`: secure cookies/headers, explicit hosts and CORS origins, and required secret key.
- `requirements/base.txt`: pinned runtime dependencies.
- `requirements/dev.txt`: runtime plus pinned test dependencies.
- `requirements/analytics.txt`: optional pinned GeoPandas and Shapely dependencies for future spatial processing.

The backend uses Django 5.2 LTS and Python 3.12. Django 5.2 supports Python 3.10–3.14; 3.12 is selected as the baseline while GeoDjango native-library compatibility is validated. See the [official Django 5.2 release notes](https://docs.djangoproject.com/en/5.2/releases/5.2/).

## Product inspiration

- WHO Health Emergency Dashboard: operational map filters, map legends and context around freshness and uncertainty.
- Our World in Data: clear source/provenance practices and plain-language data presentation.
- MapLibre GL JS examples: client-side point clustering, zoom-to-expand behavior and interactive feature selection.

- [WHO Health Emergency Dashboard](https://extranet.who.int/publicemergency/)
- [Our World in Data data and sourcing guidance](https://ourworldindata.org/faqs)
- [MapLibre GL JS cluster example](https://maplibre.org/maplibre-gl-js/docs/examples/create-and-style-clusters/)
- [MapLibre GL JS capabilities](https://maplibre.org/projects/gl-js/)
