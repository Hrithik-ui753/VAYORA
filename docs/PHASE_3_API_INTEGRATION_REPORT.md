# Phase 3 — Frontend–Backend API Integration Report

## Summary

The React frontend now uses a central typed API client and is connected to the existing FastAPI backend for grounds, dashboard composition, air quality, practice windows, compare, recommendations, notifications, and sign-in configuration. Backend source files, AWS infrastructure, and API contracts were not modified.

## API endpoint integration matrix

| Frontend page | Backend endpoint | Method | Auth | Response fields used | Status |
| --- | --- | --- | --- | --- | --- |
| Dashboard | `/grounds` | GET | Public | `grounds`, `count` | Connected |
| Dashboard | `/recommendations?city=...` | GET | Public | `grounds`, `city`, `count`, `notes` | Connected |
| Dashboard | `/grounds/compare?ground_ids=...` | GET | Public | `grounds`, `ranking`, `notes` | Connected |
| Dashboard | `/practice-windows/{ground_id}` | GET | Public | `hourly_ranking`, `best_windows`, `confidence` | Connected |
| Grounds | `/grounds` | GET | Public | `grounds`, `count`, `city` | Connected |
| Ground detail | `/grounds/{ground_id}` | GET | Public | `ground_id`, `ground_name`, `city`, `address`, `latitude`, `longitude`, `nearest_monitoring_station_id` | Connected |
| Ground detail | `/air-quality/{ground_id}` | GET | Public | `observed`, `forecast`, `notes` | Connected |
| Ground detail | `/practice-windows/{ground_id}` | GET | Public | `available`, `best_windows`, `confidence`, `limitations` | Connected |
| Compare | `/grounds` | GET | Public | `grounds` | Connected |
| Compare | `/grounds/compare?ground_ids=...` | GET | Public | `grounds`, `ranking`, `notes` | Connected |
| Air quality | `/grounds` | GET | Public | `grounds` | Connected |
| Air quality | `/air-quality/{ground_id}` | GET | Public | `observed.record`, `observed.effective_status`, `forecast.slots`, `forecast.warnings`, `notes` | Connected |
| Practice windows | `/grounds` | GET | Public | `grounds` | Connected |
| Practice windows | `/practice-windows/{ground_id}` | GET | Public | `hourly_ranking`, `best_windows`, `confidence`, `limitations`, `available` | Connected |
| Recommendations | `/recommendations?city=...` | GET | Public | `grounds`, `city`, `count`, `notes` | Connected |
| Notifications | `/notifications/subscribe` | POST | Authenticated (or disabled locally) | `subscription_id`, `ground_id`, `email`, `score_change_threshold`, `active` | Connected |
| Sign in | Cognito `InitiateAuth` (`USER_PASSWORD_AUTH`) | POST | Public Cognito endpoint | Access token, ID token, refresh token | Configured, not AWS-tested |
| System | `/health` | GET | Public | `data_mode`, `status` | Available (not yet displayed on a page) |

## Frontend files modified

- `frontend/src/api/client.ts` (new): central API client, base URL from `VITE_API_BASE_URL`, typed errors, timeout, headers, network failure handling.
- `frontend/src/api/index.ts`: typed endpoint helpers.
- `frontend/src/auth/config.ts` (new): Cognito public configuration from environment variables.
- `frontend/src/auth/cognito.ts` (new): Cognito sign-in and refresh using `USER_PASSWORD_AUTH`; tokens kept in memory only.
- `frontend/src/auth/AuthContext.tsx` (new): auth state and provider.
- `frontend/src/auth/index.ts`: auth exports.
- `frontend/src/hooks/useAsync.ts` (new): loading, error, retry hook.
- `frontend/src/types/index.ts`: expanded backend response types.
- `frontend/src/main.tsx`: wrapped app with `AuthProvider`.
- `frontend/src/pages/DashboardPage.tsx`: real data composition and states.
- `frontend/src/pages/GroundsPage.tsx`: real grounds listing and states.
- `frontend/src/pages/GroundDetailPage.tsx`: real ground, air quality, and practice window data.
- `frontend/src/pages/ComparePage.tsx`: real comparison data.
- `frontend/src/pages/AirQualityPage.tsx`: ground selection and real air quality data.
- `frontend/src/pages/PracticeWindowsPage.tsx`: ground selection, controls, and real practice window data.
- `frontend/src/pages/RecommendationsPage.tsx`: city input and real recommendations.
- `frontend/src/pages/NotificationsPage.tsx`: real subscription submission and auth/error handling.
- `frontend/src/pages/LoginPage.tsx`: Cognito sign-in wiring.

## Pages successfully connected

- Dashboard (composed from grounds, recommendations, compare, practice windows)
- Grounds
- Ground detail
- Compare
- Air quality
- Practice windows
- Recommendations
- Notifications
- Sign in (configuration and flow; not verified against AWS)

## Pages still using demo data

- None. The demo data file remains in `frontend/src/data/demo.ts` but no page imports it.

## Authentication status

- Cognito configuration is read from `VITE_COGNITO_REGION`, `VITE_COGNITO_USER_POOL_ID`, `VITE_COGNITO_APP_CLIENT_ID`, and `VITE_COGNITO_DOMAIN`.
- When configuration is absent, authentication is disabled and public endpoints remain usable.
- Sign-in uses Cognito `USER_PASSWORD_AUTH` and stores access tokens in memory only.
- Access tokens are sent as `Authorization: Bearer` for protected endpoints.
- HTTP 401 and 403 responses are surfaced as authentication-required and permission-denied states.
- Authentication was not verified against a configured AWS Cognito environment in this run.

## Tests performed and results

- `npm run build`: passed (TypeScript and Vite).
- `npm run lint`: passed (0 warnings, 0 errors).
- Backend started locally in mock mode at `http://127.0.0.1:8000`.
- Manual API checks: `/health`, `/grounds`, `/air-quality/{id}`, `/practice-windows/{id}`, `/grounds/compare`, `/recommendations`, `/notifications/subscribe` returned valid envelopes.
- Frontend dev server started successfully at `http://localhost:5173/`.
- Mobile/tablet responsive layouts were not re-tested in this phase.

## Missing backend endpoints or contract mismatches

- There is no dedicated dashboard summary endpoint; the frontend composes data from existing endpoints.
- There is no endpoint to list saved notification preferences; the notifications page can save but cannot load an existing list.
- There is no ground creation UI, although `POST /grounds` exists and requires an admin token.
- Cognito configuration uses `ALLOW_USER_PASSWORD_AUTH`; no hosted UI domain is required by the backend client. If a hosted UI is preferred later, the backend client configuration would need changes (not done).

## Local configuration instructions

1. Start the backend in mock mode:
   - `cd backend`
   - `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`
2. Set `frontend/.env` (or use `.env.example`):
   - `VITE_API_BASE_URL=http://127.0.0.1:8000`
   - Leave Cognito values empty for local auth-disabled mode.
3. Start the frontend:
   - `cd frontend`
   - `npm install`
   - `npm run dev`
4. To test authentication, provide a configured Cognito User Pool and App Client values in `frontend/.env`.

## Remaining issues

- Authentication could not be verified against AWS Cognito in this environment.
- The notifications page cannot list existing preferences because no backend endpoint exists.
- Loading, empty, and error states are implemented for data fetches, but they were not visually verified in a browser at multiple viewport sizes.
- The OpenStreetMap iframe depends on network access.