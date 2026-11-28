# Future API contract

The current frontend reads typed demonstration records from `src/data.ts`. These proposed endpoints describe a backend boundary; none are connected in this demo.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/v1/config/countries` | Country configuration and administrative levels |
| GET | `/api/v1/facilities?country={KE\|NG}&area={id}` | Facility directory and reporting metadata |
| GET | `/api/v1/inventory?country={KE\|NG}&facility={id}&commodity={id}` | Stock position and batch data |
| GET | `/api/v1/signals?country={KE\|NG}&from={date}&to={date}` | Verified surveillance and separately labelled contextual signals |
| GET | `/api/v1/recommendations?country={KE\|NG}` | Explainable, reviewable redistribution opportunities |
| POST | `/api/v1/simulations` | Run a non-binding scenario using supplied assumptions |
| GET | `/api/v1/transfers?country={KE\|NG}&status={status}` | Auditable transfer workflow records |

Responses should include `provenance`, `source`, `observedAt`, `receivedAt`, `freshness`, and `quality` metadata. Coordinates should include a declared CRS, and administrative IDs should be versioned with their source registry. Recommendations should return their compatibility checks, shelf-life constraints, route assumptions, explanation, uncertainty and approval requirements. A recommendation is not an instruction to execute a transfer.

Illustrative TypeScript envelope:

```ts
type Provenance = 'SIMULATED' | 'ESTIMATED' | 'VERIFIED' | 'PUBLIC_SOURCE'

interface ApiRecord<T> {
  data: T
  metadata: {
    provenance: Provenance
    source: string | null
    observedAt: string | null
    receivedAt: string
    freshness: 'current' | 'stale' | 'unknown'
    quality: 'high' | 'medium' | 'low' | 'unknown'
  }
}
```
