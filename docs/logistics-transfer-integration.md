# Logistics routing and transfer workflow

## Routing inputs and evidence

The `logistics` Django app stores route assessments, returned alternatives and segments, disruption records/reviews, transport capacity, logistics constraints, and transfer workflow audit. Graph ranking is independent in `engines/logistics/` and uses NetworkX. The current graph contains the directed alternatives returned for one origin/destination pair; it does not claim to model all roads in a country.

Road routing is opt-in through `OSRM_BASE_URL`, `OSRM_PROFILE` and `OSRM_TIMEOUT_SECONDS`. No public router is configured by default. An OSRM-compatible `/route/v1/{profile}/{coordinates}` service is asked for up to five alternatives, full GeoJSON geometry and step details. Its alternatives are not guaranteed; the response may contain none. See the official [OSRM Route service documentation](https://project-osrm.org/docs/v5.24.0/api/#route-service).

When routing is unavailable, no distance/time is inferred by default. A request may explicitly set `allowApproximation: true`; then the API returns a direct geodesic distance using a mean-earth-radius haversine calculation, labels it `STRAIGHT_LINE_APPROX`, marks `isApproximate: true`, and leaves travel time null. Approximate geometry cannot be attached as a dispatch route. This is a planning hint, not a road route.

NetworkX selects the minimum-duration accessible returned route. Alternatives intersecting an active, confirmed road closure, inaccessible bridge, weather disruption or flood-related road disruption are marked `BLOCKED` and excluded from selection. Flood-exposure features are kept as contextual exposure metadata and never treated as confirmed closure. If every returned road alternative is blocked, the output reports `POTENTIAL` isolation with a warning; it does not assert that a facility is disconnected from the complete road network. Route alternatives are currently returned by OSRM, and NetworkX applies shortest-path ranking among those edges; it does not synthesize roads or detours.

## Route assessment APIs

### `POST /api/v1/logistics/route-assessments/`

```json
{
  "originFacilityId": "70f67a81-6112-43fc-8214-5a5048d4e377",
  "destinationFacilityId": "7fadcbf8-00a3-4b45-a0c9-caf2a6de83c7",
  "profile": "driving",
  "alternatives": 2,
  "allowApproximation": false
}
```

Returns `202 Accepted` with an assessment UUID, task ID, status and any completed route alternatives. Under normal worker operation, poll `GET /api/v1/logistics/route-assessments/{id}/` until `COMPLETED` or `FAILED`. Both facility coordinates must exist and both facilities must be within the caller's active route-planning scope.

`GET /api/v1/logistics/routes/{id}/geojson/` returns a bounded GeoJSON FeatureCollection for MapLibre. Feature properties include the method, approximation flag, accessibility, distance/time, selection and disruption/hazard evidence identifiers. `GET /api/v1/logistics/disruptions/` accepts `countryCode`, `kind` and `verification` filters under the caller's country/area scope.

### Disruptions

`POST /api/v1/logistics/disruptions/create/` accepts GeoJSON geometry and provenance, and always creates a `REPORTED` record. A logistics operator or data steward cannot assert confirmation at submission. `POST /api/v1/logistics/disruptions/{id}/review/` accepts `verification: CONFIRMED|REJECTED` and a reason, records the reviewer, and can transition a report once. Confirmation of a `FLOOD_EXPOSURE` identifies verified exposure data; it still does not declare a road closed.

## Transfer workflow

Transfer orders are created only from persisted optimisation recommendations. A recommendation remains advisory. Creating an order does not reserve, move or dispatch stock. A transfer has one recommendation-backed batch item in this API version.

### Create and submit

`POST /api/v1/transfers/create/`

```json
{
  "recommendationId": "301c335d-bb67-420a-9dd0-d9b6825e72a1",
  "idempotencyKey": "239807ce-d315-4780-9d1b-122e9c5bd8c9",
  "routeId": "8ef03ff1-ad4b-4600-8e31-c681ca7d39c2"
}
```

`routeId` must identify an accessible OSRM road-network alternative for the recommendation's exact facilities; a straight-line approximation cannot be used for transfer approval/dispatch. The idempotency key replays the creator's existing request. A recommendation can produce only one transfer order. `POST /api/v1/transfers/{id}/submit/` changes `DRAFT` to `PENDING_APPROVAL`.

### Review and movement events

1. `POST /api/v1/transfers/{id}/approve/` requires `transfer_approver`, a reason, and a different user from the creator. In one database transaction it locks the order/item/batch, policy, route-capacity and receiving-capacity evidence; revalidates current country and area policy, route validity/disruptions, source shelf life and compliant storage, current consumption-based source surplus and destination need, outstanding inbound orders, transport capacity, receiver capacity and cold-chain evidence; then records an inventory `RESERVATION` movement and marks the order `APPROVED`. A failed check rolls back the approval record and reservation. Capacity rows are locked so simultaneous approvals cannot reserve the same reported route/receiving space.
2. `POST /api/v1/transfers/{id}/reject/` uses the same maker-checker rule, records the review and moves to `REJECTED`; it creates no stock movement.
3. A scoped `logistics_operator` calls `/prepare/` to move `APPROVED` to `PREPARING`, then `/dispatch/` to move `PREPARING` to `IN_TRANSIT`. Dispatch releases the reservation and records `TRANSFER_OUT` atomically. An attached route must be a road-network OSRM assessment and still be marked accessible; an approximation is insufficient.
4. A scoped destination-side logistics operator calls `/receive/` with `receivedQuantity`. The value may be below dispatched quantity but cannot exceed it. A mismatch requires a reason and is stored as `discrepancy_quantity`; receipt creates a destination batch movement for the quantity actually received and moves the order to `RECEIVED`.
5. `/cancel/` is available before the transfer enters `IN_TRANSIT`; if approved, it releases the outstanding reservation in the same transaction. In-transit transfer cancellation requires an explicit future reverse-transfer workflow.

All transitions create append-only timeline events. Review decisions are stored separately from the event timeline. Actions lock order and item rows, use database transactions, and reject stale/duplicate transitions with HTTP 409. Movement rows use deterministic idempotency UUIDs derived from the order. A partial receipt is recorded as a discrepancy, not automatically reconciled or returned to stock.

### Transfer endpoints

| Method and path | Purpose |
| --- | --- |
| `POST /api/v1/transfers/create/` | Create an advisory recommendation-backed draft |
| `GET /api/v1/transfers/` | Paginated, both-facilities-in-scope order list |
| `GET /api/v1/transfers/{id}/` | Scoped order and item status |
| `POST /api/v1/transfers/{id}/submit/` | Submit a draft for review |
| `POST /api/v1/transfers/{id}/approve/` | Maker-checker approval and stock reservation |
| `POST /api/v1/transfers/{id}/reject/` | Record review rejection |
| `POST /api/v1/transfers/{id}/prepare/` | Record preparation start |
| `POST /api/v1/transfers/{id}/dispatch/` | Authorized dispatch confirmation and stock issue |
| `POST /api/v1/transfers/{id}/receive/` | Authorized receipt and discrepancy record |
| `POST /api/v1/transfers/{id}/cancel/` | Cancel before dispatch, releasing reservation when present |
| `GET /api/v1/transfers/{id}/timeline/` | Return ordered event and approval history |

## Authorization and errors

Route assessment creation is limited to platform/country administrators, planners and logistics operators. Disruption submission is limited to platform/country administrators, data stewards and logistics operators; verification is limited to platform/country administrators and data stewards. Transfer creation/submission is limited to platform/country administrators, planners and logistics operators. Only `transfer_approver` grants authorize a decision. Only logistics operators authorize preparation, dispatch and receipt. Scope is applied to each origin and destination, not inferred from a submitted country code. Hidden IDs return 404.

Validation failures use the common `error` envelope with 400; unauthorized actions use 403 or concealed 404; invalid or duplicate state transitions and insufficient stock use 409; unavailable Celery submission uses 503. No Celery task creates or approves transfer orders or dispatches stock.

## Operational setup and limitations

Set the OSRM-compatible base URL in `.env`, run migrations, and start a Celery worker. The deployment owner must validate service terms, network dataset version, geographic coverage, profile semantics, availability, privacy and cost before use. Route geometry reflects the provider response at assessment time; it is not a guarantee of current road conditions. Disruption overlays are only as current as their separately sourced and reviewed records. No facility inventory, disruption, route or transfer demonstration records are seeded as operational facts.

NetworkX's shortest-path behavior follows its documented weighted graph API; see [NetworkX shortest paths](https://networkx.org/documentation/stable/reference/algorithms/shortest_paths.html).
