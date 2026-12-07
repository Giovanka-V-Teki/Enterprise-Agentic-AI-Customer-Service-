# Deploy online EAICS (Vercel + Render)

Vercel serves the React frontend. Render hosts the FastAPI backend, PostgreSQL, Redis-compatible Key Value, and persistent upload storage. The backend no longer depends on a process running on a developer's computer.

## Always-on Render Blueprint

The root `render.yaml` uses paid Render plans for the web service, PostgreSQL, and Key Value. Free web services can sleep after 15 minutes idle, and free Postgres expires after 30 days, so the free plans do not meet the always-on requirement. Review the recurring charges shown in Render before creating the Blueprint. [Render free-tier limits](https://render.com/docs/free) · [Render compute plan IDs](https://render.com/docs/compute-plans)

1. Push this repository and the updated `render.yaml` to the Git branch you want to deploy.
2. In Render, choose **New → Blueprint** and connect that repository.
3. Review the paid resources in the Blueprint before confirming deployment:
   - `eaics-backend-api`: Docker web service with a persistent disk at `/srv/data`.
   - `eaics-db`: paid PostgreSQL database.
   - `eaics-redis`: private, paid Redis-compatible Key Value service.
4. Provide the prompted secret values in Render's dashboard. Set unique passwords of at least 20 characters for the demo customer and every staff account. Set `LLM_API_KEY` if using Gemini; otherwise set `LLM_PROVIDER=stub` and `LLM_MODEL=stub-1.0` in the service environment.
5. Render runs `alembic upgrade head` before starting Uvicorn. The health check uses `/readyz`, which checks database readiness.

The Blueprint enables demo login (`ENVIRONMENT=demo` and `DEMO_ALLOW_PUBLIC_LOGIN=true`). It is for synthetic demo data only, not production customer information or banking integrations.

## Move existing data

The new Render database starts empty. Before switching the Vercel frontend, export the local PostgreSQL database and restore it into `eaics-db`. Copy any knowledge or evidence files from the local upload directories to the Render persistent disk paths `/srv/data/uploads` and `/srv/data/evidence`. Verify customer history and knowledge search against the hosted database before changing the frontend.

## Connect Vercel

In the `web-workspace` Vercel project's Production environment, set:

- `API_ORIGIN` to the Render service's HTTPS origin, such as `https://eaics-backend-api.onrender.com` (no path or trailing slash).
- `VITE_ENABLE_DEV_CUSTOMER_AUTH=true` and `VITE_ENABLE_DEV_STAFF_AUTH=true` if the demo login form is needed.

`API_BASIC_AUTH` is not needed for a direct Render-to-FastAPI connection. The application login issues Bearer JWTs; `API_BASIC_AUTH` is only used when a separate Caddy Basic Auth gate is configured. Redeploy the frontend after updating Production variables, then verify `/healthz`, `/readyz`, login, customer conversation persistence, and a knowledge search.

## Security and recovery

- Keep `DEV_CUSTOMER_PASSWORD`, `DEV_STAFF_ACCOUNTS`, and `LLM_API_KEY` in Render's secret environment variables. Never commit them to the repository.
- Keep Redis private to the Render service and retain the PostgreSQL and upload-storage backup procedures before relying on the hosted data.
- Configure Vercel Deployment Protection before sharing the demo publicly.
- The Vercel frontend and hosted backend remain available when the developer's computer is off; local development can continue independently.
