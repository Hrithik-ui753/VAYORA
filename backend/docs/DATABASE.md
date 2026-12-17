# DynamoDB data model

Clear Air Window uses five DynamoDB tables. Each table has one job. All reads are
`GetItem` or `Query`; the code does **not** use `Scan`.

Table names include the stage name in deployments:

`clear-air-window-{StageName}-<suffix>`

Local defaults (used when `STORAGE_BACKEND=memory` or when no env override is set)
use the same suffixes without the stage name, for example
`clear-air-window-grounds`. The Lambda environment variables in
`infrastructure/template.yaml` pass the deployed table names to the code.

| Table (suffix) | Partition key | Sort key | GSIs | TTL |
| --- | --- | --- | --- | --- |
| `grounds` | `ground_id` (S) | — | `city-index` (PK `city`), `all-grounds-index` (PK `record_type`, SK `ground_id`) | No |
| `forecasts` | `ground_id` (S) | `forecast_at` (S, ISO-8601 UTC) | — | `expires_at` |
| `observations` | `ground_id` (S) | `observed_at` (S, ISO-8601 UTC) | — | No |
| `recommendations` | `recommendation_key` (S) | `computed_at` (S) | — | `expires_at` on cache items; practice-session items have **no** `expires_at` |
| `notification-preferences` | `ground_id` (S) | `subscription_id` (S) | — | No |

All tables use on-demand billing (`PAY_PER_REQUEST`). The SAM template sets
`DeletionPolicy: Retain` so a stack delete does not remove data.

## 1. Grounds (`grounds`)

One item per registered ground. `city` is stored normalized (trimmed, spaces
collapsed, title case) so the `city-index` matches filters.

| Attribute | Type | Notes |
| --- | --- | --- |
| `ground_id` | S | Lowercase letters, digits, `-` or `_`; 2–64 chars |
| `ground_name` | S | 1–120 chars |
| `city` | S | Normalized, e.g. `Bengaluru` |
| `latitude` | N | −90 to 90 |
| `longitude` | N | −180 to 180 |
| `address` | S | 1–300 chars |
| `nearest_monitoring_station_id` | S | Optional. Exact CPCB station name, or omitted |
| `record_type` | S | Always `GROUND` (key for `all-grounds-index`) |
| `created_at`, `updated_at` | S | ISO-8601 UTC |

Access patterns:

- Get one ground: `GetItem` by `ground_id`.
- List by city: `Query` `city-index` for `city = :city`.
- List all grounds: `Query` `all-grounds-index` for `record_type = "GROUND"`.
- Duplicate prevention: `PutItem` with `ConditionExpression: attribute_not_exists(ground_id)`.

## 2. Forecasts (`forecasts`)

One item per ground per forecast hour. Windows that read a ground's forecast use a
single partition `Query` on `ground_id` and sort by `forecast_at`.

| Attribute | Type | Notes |
| --- | --- | --- |
| `ground_id` | S | Partition key |
| `forecast_at` | S | Slot time in UTC, ISO-8601 with `Z` |
| `pm2_5`, `pm10`, `ozone`, `nitrogen_dioxide` | N | Modelled µg/m³. Omitted when the provider returned no value; missing is never stored as zero |
| `validation_status` | S | `valid`, `partially_valid`, `invalid` |
| `warnings` | L | Per-slot warnings |
| `source`, `source_type`, `is_mock` | S / S / BOOL | `open_meteo_air_quality` (`modelled_forecast`) or mock (`synthetic_forecast`) |
| `fetched_at` | S | Fetch time in UTC |
| `timezone`, `latitude`, `longitude` | S / N / N | Location context from the provider |
| `hourly_units`, `model_metadata` | M | Units and any model metadata the provider returns |
| `series_warnings`, `series_validation_status` | L / S | Series-level validation, copied on every slot |
| `expires_at` | N | Epoch seconds. TTL attribute. Default: fetch time + 168 h |

Writes replace the whole ground forecast: the repository queries the ground
partition, batch-writes the new slots and deletes old slots that are not in the
new fetch. A failed or missing forecast does **not** delete the previous one.

## 3. Observations (`observations`)

Observed monitoring-station readings on the Indian CPCB AQI scale.

| Attribute | Type | Notes |
| --- | --- | --- |
| `ground_id` | S | Partition key |
| `observed_at` | S | Station reading time in UTC |
| `fetched_at` | S | Fetch time in UTC |
| `station_id`, `station_name`, `city` | S | Station identity from the CPCB/OGD record |
| `latitude`, `longitude` | N | Station coordinates |
| `station_distance_km` | N | Distance from ground to station, omitted if unknown |
| `cpcb_aqi` | N | Max valid pollutant sub-index, 0–500 |
| `pollutant_subindices` | M | Published sub-indices by pollutant |
| `source`, `source_type`, `is_mock` | S / S / BOOL | `cpcb_ogd` (`observed`) or mock (`synthetic_observed`) |
| `validation_status`, `warnings` | S / L | Record validation |

Access patterns:

- Latest observed for a ground: `Query` by `ground_id`, `ScanIndexForward=False`, `Limit=1`.
- Duplicate prevention: `PutItem` with condition
  `attribute_not_exists(ground_id) AND attribute_not_exists(observed_at)`.

## 4. Recommendations and practice sessions (`recommendations`)

This table has two item families that share the same key schema but use disjoint
partition-key prefixes.

### 4a. Recommendation cache items

Cache of computed outputs: ground comparisons, practice-window results and city
recommendations. It is not the source of truth; if a cache write fails, the API
still returns the computed result.

| Attribute | Type | Notes |
| --- | --- | --- |
| `recommendation_key` | S | e.g. `city:bengaluru`, `practice:<ground_id>:24:3:5`, `comparison:<digest>` |
| `computed_at` | S | Computation time in UTC |
| `recommendation_type` | S | `ground_comparison`, `practice_windows`, `city_recommendations` |
| `payload` | S | JSON string of the full result |
| `expires_at` | N | Epoch seconds. TTL attribute. Default: computed time + 24 h |

Access pattern: latest result for a key is a `Query` on `recommendation_key`
with `ScanIndexForward=False` and `Limit=1`.

### 4b. Practice-session items (Phase 6.2, table reuse)

To avoid adding a new DynamoDB table/resource (`infrastructure/template.yaml` is
unchanged), user-owned practice sessions reuse this table with a dedicated partition
prefix that cannot collide with cache keys:

- **Partition key:** `recommendation_key = practice_session#<owner_sub>`
- **Sort key:** `computed_at = <session_id>` (e.g. `ps_<32 hex chars>`)
- **TTL:** practice-session items **do not write `expires_at`**. DynamoDB TTL only
  deletes items carrying the TTL attribute, so session records are durable while
  recommendation cache items still expire normally.
- **Owner isolation:** all reads/writes use the verified owner's partition.
  `owner_sub` is stored inside the item and also encoded in the partition key, but is
  never returned by the API.

| Attribute | Type | Notes |
| --- | --- | --- |
| `recommendation_key` | S | Partition key: `practice_session#<owner_sub>` |
| `computed_at` | S | Sort key: `session_id` (`ps_...`), **not** a timestamp despite the reused attribute name |
| `session_id` | S | Session identifier |
| `owner_sub` | S | Internal verified owner identity; never returned by API |
| `ground_id`, `ground_name` | S | Ground snapshot at creation |
| `planned_start`, `planned_end` | S | Current planned window, ISO-8601 UTC |
| `original_planned_start`, `original_planned_end` | S | Immutable original plan, ISO-8601 UTC |
| `duration_hours` | N | 1–6 |
| `practice_type` | S | `batting`, `bowling`, `fielding`, `general_practice` |
| `status` | S | `planned` or `replanned` |
| `version` | N | Optimistic concurrency counter; starts at 1 |
| `created_at`, `updated_at` | S | ISO-8601 UTC |
| `last_replanned_at` | S | Optional ISO-8601 UTC timestamp |
| `replan_history` | L | Embedded immutable `ReplanRecord` list (decision snapshots, comparison summaries, prior versions). Grows with each confirmed replan; see item-size note below. |

Access patterns (all use `GetItem`/`Query`, no `Scan`):

- Get one owned session: `GetItem` with
  `{recommendation_key: "practice_session#<owner_sub>", computed_at: "<session_id>"}`
  using `ConsistentRead=True`.
- List owned sessions: `Query` on `recommendation_key` for the owner partition with
  `ConsistentRead=True`, sorted by `created_at` descending (tie-break `session_id`)
  in application code; no pagination.
- Create: `PutItem` with `ConditionExpression: attribute_not_exists(computed_at)`.
- Confirm/replan update: conditional `PutItem` with
  `ConditionExpression: attribute_exists(computed_at) AND #version = :expected_version`;
  `version` is incremented and conditional failure maps to
  `409 SESSION_VERSION_CONFLICT`. The service also re-evaluates fresh forecast data
  before writing and preserves `original_planned_*` while appending the decision to
  `replan_history`.

Operational note: the embedded `replan_history` and unpaginated session list are
known Phase 6.2 scale limitations (L-5). A future migration should move history to
separate items/partition or store summarized history and add pagination/limits before
histories approach the DynamoDB 400 KB item limit. No such schema redesign was done
in Phase 6.2.

## 5. Notification preferences (`notification-preferences`)

One item per ground and email subscription. `subscription_id` is the first 16
hex characters of the SHA-256 of the lowercase email.

| Attribute | Type | Notes |
| --- | --- | --- |
| `ground_id` | S | Partition key |
| `subscription_id` | S | Sort key, derived from email |
| `email` | S | Lowercase email |
| `score_change_threshold` | N | Points; default `NOTIFICATION_SCORE_CHANGE_THRESHOLD` (10) |
| `active` | BOOL | Inactive subscriptions are skipped |
| `created_at`, `updated_at` | S | ISO-8601 UTC |
| `last_notified_at` | S | Time of the last sent alert, omitted before the first alert |
| `last_notified_score` | N | Last evaluated Ground Intelligence Score (baseline or alert) |
| `last_planning_status` | S | `observed_and_forecast`, `forecast_only`, or `unavailable` |
| `last_alert_signature` | S | `status|rounded_score|best_window_start`; blocks duplicate alerts |
| `version` | N | Optimistic-lock counter. Conditional writes match this value and increment it |
| `sns_subscription_arn` | S | SNS subscription ARN for per-ground email delivery (live mode only) |

Access pattern: active subscriptions for a ground are a partition `Query` on
`ground_id` with `FilterExpression: active = true`.

Conditional writes: `create_subscription` uses `attribute_not_exists(subscription_id)`;
`update_subscription` uses `attribute_exists(subscription_id) AND (attribute_not_exists(version) OR version = :expected)`
and increments `version`. This prevents duplicate creates, lost updates and
concurrent alert claims.

## Index and access-pattern summary

| Use case | Operation | Table / index |
| --- | --- | --- |
| Ground by id | GetItem | grounds |
| Grounds in a city | Query | grounds / city-index |
| All grounds (ingestion, admin) | Query | grounds / all-grounds-index |
| Forecast series for a ground | Query | forecasts |
| Latest observed AQI for a ground | Query (desc, limit 1) | observations |
| Latest cached recommendation | Query (desc, limit 1) | recommendations |
| Get one owned practice session | GetItem (`practice_session#<owner_sub>`, `session_id`) | recommendations |
| List owned practice sessions | Query (`practice_session#<owner_sub>`) | recommendations |
| Subscriptions for a ground | Query | notification-preferences |
