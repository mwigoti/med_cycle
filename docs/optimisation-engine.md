# MedCycle resource optimisation

## Scope and status

The first redistribution optimiser is an advisory, single-commodity-per-run engine. It proposes feasible facility-to-facility quantities from identified batches. A run never reserves stock, creates a stock movement, approves a transfer, or dispatches goods. Every proposal requires a separate authorized review and live revalidation before any future transfer workflow can act on it.

The OR-Tools formulation is independent of Django in `engines/optimisation/`. Input collection, hard-rule evaluation, persistence and API authorization live in `apps/optimisation/`. `RouteEstimate` rows must be supplied by a sourced route workflow. This module does not invent road routes, distances, travel times or disruption conditions.

## Supply and demand inputs

- Source available stock is the sum of in-date, storage-compliant batches in the commodity base unit after subtracting batch reservations. Active outbound commitments due during the planning horizon are subtracted. Source safety stock is then reserved using the country/commodity `CountryTransferPolicy` and non-stockout consumption rate.
- Destination need is `max(0, daily non-stockout consumption × target stock days − eligible current stock − active inbound commitments)`. Consumption uses up to 90 days of recorded observations and requires at least seven observed, non-overlapping days. Stockout-overlapping periods are excluded. Missing and observed-zero consumption remain distinct. Missing evidence creates no surplus/need estimate and therefore no proposal.
- Source batches are offered in FEFO order. Quantities use three decimal places and round down to 0.001 units for solver inputs. Reservations, active commitments, unit mismatch, expiry, minimum shelf life and compromised storage are excluded or marked failed.
- Receiving space must be reported within the policy's `receivingCapacityMaxAgeDays` (90 days by default), in the commodity base unit, with known occupied and total quantities. Free capacity is `capacity − occupied`. This deliberately blocks transfers where capacity units or temperature fit cannot be established.
- Effective storage conditions come from a batch-specific storage requirement when active, otherwise the current commodity storage requirement/catalogue. Unclassified free-text conditions are ineligible. Cold or frozen requirements must match destination storage temperature and route capability. Cold-chain route support does not imply frozen transport support.
- A route is usable only when its estimate is active on the run date, names the same commodity, joins facilities in the selected country, has positive capacity in the commodity unit, and includes distance and travel time. Cost is used only when present in the country's currency; unknown or mismatched cost is not treated as zero.

Country/commodity policy is explicit and default-deny. Without an active policy that permits in-country movement, the run cannot produce recommendations. The policy supplies source safety-stock days, destination target-stock days, minimum remaining shelf life, expiry-risk window, cross-area permission and maximum age of receiving-capacity evidence. No Kenya/Nigeria policy values are hardcoded in the engine.

The v1 API accepts one commodity per run. This keeps transport and receiving capacities dimensionally meaningful because those quantities are recorded in the commodity's unit. Mixed-commodity vehicle loads require agreed volume/weight conversion data and route-wide capacity semantics first.

## Optimisation method

Model version: `medcycle-redistribution-0.1.0`.

The engine uses OR-Tools CP-SAT. Its variables are non-negative integer thousandths of commodity units per eligible `(source facility, destination facility, commodity, batch, route)` arc. Constraints cap:

- Every source batch by eligible surplus after reservations and commitments.
- Every destination by evidenced unmet requirement and fresh compatible receiving space.
- Every directed route by the sourced transport capacity.
- Every recommendation to a candidate whose hard checks all passed.

The objective is lexicographic, so distinct units are not combined through arbitrary coefficients:

1. Maximize total shortage coverage.
2. Maximize minimum covered-demand ratio among reachable destination facilities.
3. Maximize quantities recovered from batches inside the policy expiry-risk window.
4. Minimize transport cost when every eligible route has a verified same-currency per-unit cost. If any candidate cost is unknown, skip the entire cost objective and return a warning.
5. Minimize quantity-weighted distance, then quantity-weighted travel time, then the number of used arcs.

The engine reports `OPTIMAL`, `FEASIBLE`, `INFEASIBLE` or `UNKNOWN` distinctly. No arc that fails any required check can be emitted as a recommendation. Candidate rejection reasons remain in `inputSummary.rejectedCandidates`.

The comparison baseline allocates each destination's need from its nearest feasible surplus batch, with FEFO as a tie-break. The comparison reports coverage quantity/ratio, quantity-weighted distance/time, estimated cost when complete, eligible stock and expiry-risk quantity recovered, Jain destination-coverage equity, minimum destination coverage, and route count. The comparison endpoint uses the saved solver metrics and persisted frozen input snapshot; it does not change recommendations or inventory.

## API

JWT and an active country/area role grant are required. Analysts, planners, country administrators and data stewards may submit runs. Optimisation read roles can inspect only recommendations where both source and destination facilities are in their authorized scope. Out-of-scope UUIDs are concealed as 404 responses.

### Submit a run

`POST /api/v1/optimisation/runs/` accepts:

```json
{
  "countryCode": "KE",
  "commodityId": "0b19772b-8fc1-4c8c-a780-57b4a6fa67a3",
  "administrativeAreaId": "04b5f351-c713-4852-a1ef-cf2d51ad203b",
  "asOf": "2026-11-29",
  "planningHorizonDays": 30
}
```

`asOf` must be today's local date: historical balances, commitments and transfer policies do not yet have a complete shared snapshot history. `planningHorizonDays` is 1–365. A successful submission returns HTTP 202 and run state `PENDING`, `RUNNING`, `COMPLETED` or `FAILED`; Celery executes the run. The run persists the data cutoff, all eligible and rejected candidate inputs, effective assumptions/policy, relevant provenance IDs, model version, objective method, solver result and metrics before it can be inspected.

### Read and compare

- `GET /api/v1/optimisation/runs/{id}/` returns status, solver state, assumptions, warnings, metrics and in-scope recommendations.
- `GET /api/v1/optimisation/recommendations/` is paginated; filters are `countryCode`, `commodityId`, `administrativeAreaId`, `asOf` and `runId`.
- `GET /api/v1/optimisation/recommendations/{id}/` returns one advisory recommendation with its exact batch, route, passed/failed checks and evidence.
- `POST /api/v1/optimisation/recommendations/{id}/compare/` stores/returns a run-level baseline comparison. It is a read-style analysis action and does not approve or mutate a recommendation.

Each recommendation includes source/destination IDs and names, commodity and batch, recommended quantity/unit, source surplus, destination need, route distance/time/cost, expiry and storage/cold-chain assessment, all hard checks, shortage coverage explanation, route and model versions, and `approvalRequired: true`/`advisoryOnly: true`.

Run-level `solverStatus: INFEASIBLE` means no eligible movement arc passed all hard constraints. It does not imply a facility has no healthcare need. Unavailable inputs appear as warnings and failed checks, not zero-valued demand/surplus.

## Synthetic data and operational limits

Tests use explicitly SIMULATED provenance. Runs involving simulated provenance carry `SIMULATED_INPUTS_INCLUDED_NOT_OPERATIONAL_RECOMMENDATIONS`; those outputs must not be used to execute transfers. The backend does not seed synthetic records into production.

This version does not implement a transfer approval/dispatch workflow, live route ingestion, multi-stop vehicle routing, mixed-commodity load conversions, a route-disruption feed, route reliability intervals, or historical stock/commitment snapshots. Recommendations are snapshots and can become stale after generation; any eventual approval feature must revalidate stock, commitments, receiving space, route and policy at action time. The current country capacity and transfer thresholds are configurable starting values, not validated operational policy.

## OR-Tools references

CP-SAT requires integer variables/constraints and returns distinct solver statuses; quantity and objective scaling follow that model. Route capacity is modeled as a hard constraint. See Google's [CP-SAT documentation](https://developers.google.com/optimization/cp/cp_solver) and [routing capacity dimensions](https://developers.google.com/optimization/routing/dimensions). The implementation uses CP-SAT for batch-level integer decisions and a fixed-arc allocation; it does not claim to solve the vehicle route sequence.
