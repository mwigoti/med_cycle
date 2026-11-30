# MedCycle security and permissions

**Status:** backend role-grant and scope baseline is implemented; production authorization, privacy and legal requirements still require owner review. No authentication or authorization exists in the current frontend.

## 1. Security principles

1. Apply least privilege at both action and country/geographic scope.
2. Treat a country selector, URL UUID, map filter and Celery job ID as untrusted input. The authenticated grant, not client input, determines the caller's scope.
3. Keep operational health-supply data separate from patient-level data. The initial product scope does not require patient identifiers; reject them from initial imports and APIs.
4. Keep `SIMULATED`, `ESTIMATED`, `VERIFIED` and `PUBLIC_SOURCE` provenance distinct. Provenance is not authorization, accuracy, or a blanket sensitivity classification.
5. Enforce approvals and traceability server-side. Analysis may recommend; it cannot perform stock movement.
6. Audit privileged reads and all sensitive writes with actor, scope, request ID and reason where appropriate.

DRF authentication identifies a caller; permission checks authorize the action. The recommended implementation uses explicit permission classes and scoped querysets, following the [DRF permissions model](https://www.django-rest-framework.org/api-guide/permissions/).

## 2. Identity and JWT handling

- Use a custom Django user model before the initial migration. Users join one or more organizations through memberships.
- Issue short-lived access JWTs and rotating refresh tokens. Keep signing keys in a secret manager; support key rotation and token revocation/blacklisting.
- For browser clients, prefer refresh cookies marked `Secure`, `HttpOnly`, and appropriately `SameSite`; apply CSRF protection to cookie-authenticated refresh/logout/write flows. Keep access tokens in memory. Do not store refresh tokens in localStorage or place tokens in URLs/logs.
- Restrict CORS to known frontend origins; set HTTPS/HSTS and secure cookie settings in production. Use CSRF protection wherever cookies authenticate state-changing requests.
- Rate-limit login, refresh, password reset, expensive analytical job submission, exports and search. Use generic login failure responses and monitoring for credential stuffing.
- Require MFA for platform/country administrators and transfer approvers before production; confirm the identity provider and recovery process.
- Support immediate user deactivation and revoke active refresh tokens when membership/role is removed.

The current frontend has a fake “Sign in” navigation target, hardcoded “Alex Morgan” profile and no route guards or auth store. Do not treat this as an authentication implementation; wire the API auth lifecycle before exposing protected data.

## 3. Scope model

`RoleGrant` is assigned through an active organization membership and contains a role, country scope (except platform-wide role), optional administrative-area root, grantor, effective dates and reason. Descendant area access is computed from the current authorized hierarchy, with effective-date behavior specified for historical records. A country parameter may narrow access, never broaden it.

The identity module now provides `Organization`, `Membership` and `RoleGrant`. Inventory endpoints enforce active membership, organization and grant dates, allowed inventory roles, and country/area scoping before collection filtering and aggregation. Movement writes are limited to platform/country administrators, data stewards and logistics operators. Grantor, reason and governed assignment workflow remain for a later identity/audit slice.

Surveillance and healthcare capacity are sensitive, country/area-scoped data. Surveillance reads require an active grant for platform administrators, country administrators, data stewards, analysts, or auditors. Capacity reads additionally allow planners, logistics operators, and transfer approvers. Expired or inactive memberships/grants do not authorize access. Scope is applied before filters and aggregations; query parameters cannot widen it. Out-of-scope facilities are concealed as 404s in facility readiness. This phase exposes no general-purpose write API for these records. Synthetic demonstration fixtures are opt-in, DEBUG-only, and carry SIMULATED provenance.

Forecast creation is limited to platform/country administrators, data stewards, analysts, and planners with an active matching country/area grant. Run polling and forecast-value reads are scope filtered. Expiry-risk rows inherit inventory read scope. A `POTENTIAL_REVIEW` expiry flag is not authorization to move stock; transfer approval and movement rules still apply. Forecast input summaries expose only aggregate context metadata and do not expose disease case details.

Optimisation run creation is limited to platform/country administrators, data stewards, analysts and planners. Recommendation reads additionally allow scoped viewers, logistics operators and transfer approvers, but each recommendation is returned only when both its source and destination are in the reader's scope. Comparison requires an analysis-run role. Recommendations remain advisory; the separate logistics transfer module requires an authorized review before stock reservation or movement.

Route assessment submission is limited to platform/country administrators, planners and logistics operators; both origin and destination must be in the requester's authorized facility scope. Route and disruption reads are country/area scoped. Disruption reports are always created as `REPORTED`; platform/country administrators and data stewards can confirm or reject a report once with an audit reason. Flood exposure is contextual and confirmation never implies a road closure.

Transfer creation is limited to platform/country administrators, planners and logistics operators, requires an in-scope persisted recommendation, and creates only a `DRAFT`. A scoped creator submits it for review. Only a separate `transfer_approver` can approve/reject and the creator cannot decide their own order; approval revalidates current policy, stock, consumption need, shelf life, receiving space, storage and route evidence under row locks and reserves the source batch in the same database transaction. Only scoped logistics operators can prepare, dispatch or confirm receipt; receipt requires destination scope. Transitions are state-checked, transactions are atomic, inventory movements have deterministic idempotency keys, and immutable transfer events/approval records preserve the audit. No task approves, dispatches or moves stock automatically. Approximate straight-line routes cannot be used as dispatch route evidence.

Every collection queryset must be filtered to effective country and area scope before filtering, aggregation, pagination, serialization, export or job submission. Object-level checks run after the scoped queryset to reduce IDOR risks. Celery tasks store the requester/grant snapshot and re-check that authorization is still valid before returning sensitive results or performing a state transition.

Do not rely only on DRF object permissions: collection endpoints and aggregate/dashboard queries need explicit scope filtering. Consider PostgreSQL row-level security as a second boundary only after connection-pool/session-context behavior is proven.

## 4. Role definitions and permission matrix

Permissions are additive only where the security owner approves. A role grant is always scoped, except `platform_admin` which is exceptional and audited.

| Role | Read data | Manage country configuration/sources | Import/quality review | Run analysis | Create proposal | Approve | Dispatch/receive | Manage users/grants |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `platform_admin` | All countries, break-glass audited | Global | Global | Yes | Only with explicit operational grant | No implicit approval | No implicit operation | Platform grants |
| `country_admin` | Assigned country/areas | Assigned country | Assign/review in scope | Yes | Yes if separately granted | No implicit approval | No implicit operation | Manage scoped users, never broader |
| `data_steward` | Assigned scope | No policy edits | Import, validate, resolve data quality | Yes | No | No | No | No |
| `analyst` | Assigned scope, permitted aggregates | No | No | Yes | No | No | No | No |
| `planner` | Assigned scope | No | No | Yes | Propose transfer plans | No | No | No |
| `transfer_approver` | Assigned transfer scope | No | No | Read relevant evidence | No or separate grant | Approve/reject eligible proposals | No by default | No |
| `logistics_operator` | Assigned transfer/route scope | No | Update authorized route/dispatch evidence | No or limited scenario | No | No | Record dispatch/receipt events | No |
| `viewer` | Read-only assigned scope | No | No | No or read existing runs | No | No | No | No |
| `auditor` | Read-only audit and approved data scope | No | No | Read-only | No | No | No | No |

Final role names and combinations are an assumption; the implementation roadmap must reconcile them with partner organizations and their operating procedures. Do not grant user management simply because a user is a country analyst.

### Transfer maker-checker rules

- The proposer cannot approve their own transfer. The approver must have active transfer-approval scope for the same country/area and commodity class.
- Approval is limited to the exact batches, quantities, destination, route assumptions and expiry window reviewed. Any material change invalidates approval and creates a new review requirement.
- Dispatch and receipt are separate roles/events; receiving confirmation should include quantities and evidence as configured.
- Every transition records actor, timestamp, reason, prior/new state, request ID and idempotency key. Invalid transitions return `409 state_conflict`.
- No direct inventory quantity mutation occurs from recommendation generation or approval. Inventory changes only through auditable transfer/movement events or trusted import processes.

## 5. Data classification and handling

| Data | Suggested class | Control |
| --- | --- | --- |
| Public country configuration/boundaries | Public or internal pending licence | Record license and source version; do not imply official endorsement |
| Facility registry identity/location | Restricted operational by default | Scope by country/organization; consider sensitivity of exact coordinates and security setting |
| Inventory, batch and stock status | Confidential operational | Country/area scope; tightly controlled export and audit access |
| Disease signals | Confidential aggregate health data | Verify publishability by geography/time; suppress low counts where required; never mix contextual hazard with confirmed disease reports |
| User/session/role data | Restricted personal data | Minimize, encrypt in transit/at rest, audit role changes |
| Imported source files | Restricted according to source | Encrypted object storage, malware/content validation, checksum, retention and least-privilege access |
| Forecast/optimisation/scenario outputs | Confidential derived operational data | Preserve input lineage, assumptions and scope; check data-source rights before onward use |
| Synthetic demo data | Clearly marked synthetic | Keep isolated from production and never label as `VERIFIED` |

Do not include patient records or identifiable case-level data in the first backend phase. If later required, pause this specification and complete a separate legal, privacy, clinical-governance and security assessment.

## 6. API authorization requirements

- Require authenticated access for workspace APIs; allow public access only to explicitly approved non-sensitive country metadata or static public endpoints.
- Verify country scope for every path/query/body country code, resource UUID, export and aggregate. Reject cross-country relationships server-side.
- Filter dashboard counts and map GeoJSON in the database under caller scope before aggregation or serialization; avoid totals that leak restricted areas.
- Validate that `facilityId`, `adminAreaId`, `commodityId`, recommendation and transfer IDs all belong to one authorized country context.
- Authorization failures should not disclose whether a hidden UUID exists. Consistently return a concealed `404` for object lookups if that is the chosen policy; document where explicit `403` is safe for a country-level action.
- OpenAPI docs, admin, metrics and health endpoints are separately protected. Health checks disclose readiness only, not configuration values.
- Export URLs are short-lived, single-purpose and scope checked when issued; log creation/download events and avoid public bucket URLs.

## 7. Audit, monitoring and incident response

Record at least: login/refresh failures and success, role/scope changes, source configuration changes, imports/reviews, export creation/download, high-risk reads if required, job submit/cancel/result access, recommendation review, transfer state transitions, and configuration/threshold changes.

Audit rows should be append-only to application roles, time-stamped in UTC and linked to request/job IDs. Store an allowlist of changed field names and safe values; exclude tokens, passwords, secrets, raw surveillance payloads and file content. Protect audit logs from routine operators and define retention before production.

Alert on repeated authorization failures, cross-scope attempts, anomalous exports, unusual transfer approvals, privilege changes, job queue abuse, failed imports and delayed data refreshes. Define incident ownership, escalation and breach-notification requirements with local counsel and partner institutions before operational launch.

## 8. Security validation before launch

- Test permission matrix for each endpoint and all country/area scope combinations.
- Test IDOR and cross-country IDs on collection, detail, aggregate, map, export and job-result endpoints.
- Test JWT expiry, rotation, reuse detection, logout/revocation, signing-key rollover, cookie and CSRF behavior.
- Test concurrent transfer transitions, duplicate idempotency keys and maker-checker separation.
- Test import file limits, parser failures, injection handling, geometry validation/limits and zip-bomb defenses.
- Run dependency and container scans, SAST, secrets scanning, database least-privilege checks and a pre-launch penetration test.
- Validate backups, restoration, audit retention and incident-response procedure.

## 9. Assumptions and legal questions

This design assumes no patient-level information, the use of organization memberships, scoped country/area roles, and separate transfer approval. It does not claim compliance with Kenyan or Nigerian law or any health-data standard. Confirm the data controller/processor roles, residency, lawful basis, cross-border transfer rules, retention, access logging, incident deadlines, public-health disclosure thresholds, facility-coordinate sensitivity, and procurement/medicine regulations with qualified local owners before accepting live data.
