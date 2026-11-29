# MedCycle inventory API integration

**Status:** implemented inventory read/write slice. All rows in the optional local demo command are synthetic; the command is never run automatically. The API has no seeded or operational stock by default.

## Authentication and scope

Send the JWT access token in `Authorization: Bearer <access>`. Every inventory endpoint requires an active membership and an effective role grant. Country grants scope to that country; an administrative-area grant includes descendants. A query parameter can narrow a grant but cannot widen it. Platform-wide inventory access requires an explicit `platform_admin` grant (Django superusers are also permitted).

Read roles: `platform_admin`, `country_admin`, `data_steward`, `analyst`, `planner`, `transfer_approver`, `logistics_operator`, `viewer`, `auditor`.

Movement writes: `platform_admin`, `country_admin`, `data_steward`, `logistics_operator`. Movement creation is append-only; corrections use new movements. The endpoint accepts movement records for trusted/manual operational workflows, not automatic optimizer actions.

All JSON fields use camelCase. Quantities serialize as decimal strings and include a unit. List endpoints use `page`, `pageSize` (default 50, max 200), `search`, and `ordering`; responses contain `count`, `next`, `previous`, and `results`.

## Endpoints

| Method | Path | Access | Response |
| --- | --- | --- | --- |
| GET | `/api/v1/commodities/` | Inventory reader | Active commodity catalogue with category, unit, type and storage metadata |
| GET | `/api/v1/facilities/{facilityId}/inventory/` | Inventory reader in facility scope | Current batch inventory for a facility |
| GET | `/api/v1/facilities/{facilityId}/inventory/{batchId}/` | Inventory reader in facility scope | One current batch |
| GET | `/api/v1/inventory/batches/` | Inventory reader | Filtered batches with on-hand, reserved, available, expiry and derived status |
| GET | `/api/v1/inventory/batches/{batchId}/` | Inventory reader | One batch |
| GET | `/api/v1/inventory/summary/` | Inventory reader | Database aggregates grouped by commodity (default), facility or administrative area |
| GET | `/api/v1/inventory/by-commodity-area/` | Inventory reader | Balances grouped by commodity, administrative area and unit |
| GET | `/api/v1/inventory/movements/` | Inventory reader | Append-only movement history |
| POST | `/api/v1/inventory/movements/record/` | Inventory writer | Atomically record one stock movement; returns movement, or existing movement on idempotent replay |
| POST | `/api/v1/inventory/fefo-issues/` | Inventory writer | Atomically issue a requested amount across eligible lots in FEFO order |
| GET | `/api/v1/inventory/expiry-risk/` | Inventory reader | Expired batches and batches in configured or requested expiry window |
| GET | `/api/v1/inventory/stock-status/` | Inventory reader | Current per-batch status and facility/commodity days of stock |

### Common filters

Use these on batch, facility inventory, summary, area and expiry endpoints where applicable:

- `countryCode=KE|NG`
- `facilityId={uuid}`, `commodityId={uuid}`, `adminAreaId={uuid}` (admin area selects all descendants)
- `expiryFrom=YYYY-MM-DD`, `expiryTo=YYYY-MM-DD`, `expiryPeriodDays=0..3650`
- `batchStatus=EXPIRED|COMPROMISED|OUT_OF_STOCK|EXPIRING|UNKNOWN|CRITICAL|WATCH|HEALTHY`
- `inventoryCondition=COMPLIANT|COMPROMISED|UNKNOWN`
- `groupBy=commodity|facility|adminArea` on `/inventory/summary/`

`expiryPeriodDays` is an explicit request window. If omitted, expiry risk uses active country/commodity policy; expired stock is always returned. Without a configured policy, only already-expired batches qualify. `expiryDate: null` produces `expiryStatus: UNKNOWN`; no expiry is fabricated. The expiry-risk route returns a separate assessment payload with days until expiry, available quantity net of reservations, consumption-before-expiry estimates, verified-price valuation when supportable, and a review-only redistribution eligibility flag. See [forecasting-and-expiry-integration.md](forecasting-and-expiry-integration.md).

### Batch response

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "facilityId": "00000000-0000-4000-8000-000000000002",
  "facilityName": "Example facility",
  "countryCode": "KE",
  "administrativeAreaId": "00000000-0000-4000-8000-000000000003",
  "administrativeAreaName": "Example ward",
  "commodity": {
    "id": "00000000-0000-4000-8000-000000000004",
    "code": "DEMO-COM-001",
    "name": "Synthetic medicine pack A",
    "unitOfMeasure": "pack"
  },
  "batchIdentifier": "LOT-EXAMPLE",
  "quantityReceived": "120.000",
  "quantityOnHand": "120.000",
  "quantityReserved": "15.000",
  "quantityAvailable": "105.000",
  "unit": "pack",
  "expiryDate": "2027-06-30",
  "storageCondition": "COMPLIANT",
  "daysOfStock": null,
  "consumptionDataStatus": "MISSING",
  "consumptionWindowDays": 0,
  "stockStatus": "UNKNOWN",
  "expiryStatus": "IN_DATE",
  "asOf": null,
  "provenance": {
    "origin": "SIMULATED",
    "sourceId": "00000000-0000-4000-8000-000000000005",
    "observedAt": null,
    "quality": "synthetic"
  }
}
```

The UUIDs and example values above are documentation placeholders, not seeded facility or stock records. `daysOfStock` is `null` for missing, insufficient, or zero consumption; `consumptionDataStatus` distinguishes `MISSING`, `ZERO`, and `AVAILABLE`. A supported rate needs at least seven observed days within the trailing 90-day calculation window. Days of stock uses total eligible facility/commodity balance, not the individual batch balance.

Summary responses use `{ "groupBy": "commodity", "count": 1, "next": null, "previous": null, "results": [...], "asOf": "..." }`. Totals are kept separate by unit; area aggregation also keeps commodity identity.

### Stock movement request

```json
{
  "batchId": "00000000-0000-4000-8000-000000000001",
  "movementType": "RESERVATION",
  "quantity": "15.000",
  "provenanceId": "00000000-0000-4000-8000-000000000005",
  "sourceId": "00000000-0000-4000-8000-000000000006",
  "idempotencyKey": "00000000-0000-4000-8000-000000000007",
  "reason": "Approved planning reservation"
}
```

`quantity` is positive; movement type determines the signed on-hand/reserved deltas. `ADJUSTMENT` additionally requires `direction: INCREASE|DECREASE`. A replay using the same batch and idempotency key with identical deltas returns the existing movement without applying stock twice. Reuse with different deltas returns `409 stock_conflict`.

The FEFO issue request contains `facilityId`, `commodityId`, `quantity`, `provenanceId`, optional `sourceId`, and an operation-level `idempotencyKey`. It locks eligible batches in expiry order and writes one `ISSUE` movement per consumed lot in the same transaction. The response is the ordered movement array. An expired or compromised batch cannot be issued, including through a direct batch movement.

Movement types: `RECEIPT`, `ADJUSTMENT`, `ISSUE`, `RESERVATION`, `RELEASE`, `TRANSFER_IN`, `TRANSFER_OUT`. Issue and transfer-out consume only unreserved quantity. Reservation moves quantity from available to reserved without changing on-hand. Release moves it back. Each successful change locks the batch row, writes a movement, updates balance and creates a stock snapshot in one database transaction.

### Errors

Errors use the foundation envelope:

```json
{
  "error": {
    "code": "stock_conflict",
    "message": "Insufficient unreserved stock for this movement.",
    "details": null,
    "requestId": "00000000-0000-4000-8000-000000000008"
  }
}
```

Typical status codes: `400 validation_error`, `401 authentication_required`, `403 permission_denied`, `404 not_found`, `409 stock_conflict`. Collection scope is applied before user filters and aggregation.

## Derived behavior

- `quantityAvailable = quantityOnHand - quantityReserved`; database checks prevent negative balances and reserved greater than on-hand.
- Duplicate batches are rejected per `(facility, commodity, lotNumber)`.
- FEFO helper orders eligible issue candidates by earliest expiry, then receipt time; it excludes expired, storage-compromised, fully reserved and no-expiry batches.
- Expiry/status windows and stock thresholds are stored in `InventoryPolicy`. No live-country defaults or real facility thresholds are inserted by migrations.
- `StockMovement` and `StockSnapshot` are immutable through model operations. Use a correcting movement rather than editing a movement.
- Status is derived at request time. `CRITICAL`/`WATCH` require consumption and configured country/commodity thresholds. Insufficient/zero/missing consumption does not become zero days-of-stock.

## Frontend mapping

Replace the demo `inventoryRows` source with typed calls to `commodities`, facility inventory and summary APIs. Change facility stock fields into a relation to one or more commodity batches. Treat UUIDs as identifiers, preserve decimal strings until display formatting, show reservation separately, and render `SIMULATED`/`ESTIMATED` provenance and freshness. The endpoint does not currently include cost or value; do not calculate expiry value without an approved unit-price source. The demo command is opt-in via `python manage.py load_inventory_demo` and refuses to run when `DEBUG=False`.
