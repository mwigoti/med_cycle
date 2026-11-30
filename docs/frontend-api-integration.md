# Frontend API integration

The React workspace defaults to `VITE_API_MODE=mock` so product demonstrations remain available without a backend account. Set `VITE_API_MODE=live` to use the authenticated Django APIs. Configure `VITE_API_BASE_URL` at build time; a relative `/api/v1` path works when the web server reverse proxies API traffic to Django.

Live mode uses the existing JWT token endpoint. The sign-in dialog obtains tokens from the user-entered credentials and keeps them in browser `sessionStorage` for the current tab session. Access tokens are refreshed through SimpleJWT when an API call receives a 401. No token or deployment host is embedded in frontend source.

The executive dashboard calls `GET /analytics/dashboard/`. MapLibre uses `GET /analytics/geography/{layer}/` with a bounded feature page. Available layers are `facilities`, `facility-stock`, `shortage-clusters`, `surplus`, `expiry-risk`, `priority`, `disease-signals`, `flood-exposure`, and `route-assessments`. The geographic endpoint accepts `countryCode`, `administrativeAreaId`, `bbox`, `startDate`, `endDate`, `commodityId`, `status`, `page`, and `limit` filters.

Inventory and expiry pages use `GET /inventory/batches/`; facility, priority, outbreak, alert, and logistics views use the matching GeoJSON layer. Other module tables remain clearly marked as demonstration content until their APIs are connected. Country selection is shared by the dashboard and map requests.

Every analytics response contains a `metadata` object with country, provenance, last-updated time, and whether estimates are illustrative. Map endpoints cap page size at 1,000 features; MapLibre clusters point features client-side. Administrative boundaries are not stored yet, so area-level disease signals have null geometry rather than invented point locations.

The OpenAPI schema is available at `/api/schema/` and is published as [`openapi.yaml`](../openapi.yaml).
