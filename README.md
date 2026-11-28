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

These documents specify a proposed modular-monolith backend. They do not indicate that a backend or live data integration has been implemented.

- [Architecture](docs/backend-architecture.md)
- [Database schema](docs/database-schema.md)
- [API contract](docs/api-contract.md)
- [Data dictionary](docs/data-dictionary.md)
- [Security and permissions](docs/security-and-permissions.md)
- [Implementation roadmap](docs/backend-implementation-roadmap.md)

## Product inspiration

- WHO Health Emergency Dashboard: operational map filters, map legends and context around freshness and uncertainty.
- Our World in Data: clear source/provenance practices and plain-language data presentation.
- MapLibre GL JS examples: client-side point clustering, zoom-to-expand behavior and interactive feature selection.

- [WHO Health Emergency Dashboard](https://extranet.who.int/publicemergency/)
- [Our World in Data data and sourcing guidance](https://ourworldindata.org/faqs)
- [MapLibre GL JS cluster example](https://maplibre.org/maplibre-gl-js/docs/examples/create-and-style-clusters/)
- [MapLibre GL JS capabilities](https://maplibre.org/projects/gl-js/)
