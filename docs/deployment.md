# Server releases and Warhome deployment handoff

## GitHub Actions

| Workflow | Runs when |
| --- | --- |
| Server checks | Backend, frontend, or server workflow files change in a push or pull request to `main`. |
| Firmware build | Firmware or its workflow file changes in a push or pull request to `main`. |
| Server release | A version tag such as `v0.3.0` is pushed. |

If branch protection is introduced, use an always-reported check for the merge
requirement. GitHub can leave a path-filtered required workflow pending when it
has no matching changes.

## Release the image

From the repository root, build a local image with:

```bash
docker build --platform linux/amd64 -f backend/Dockerfile -t doghouse:local .
```

Push an annotated `vMAJOR.MINOR.PATCH` Git tag on the reviewed release commit.
The release workflow runs the standard server checks on the tagged commit,
then builds a Linux AMD64 server image. It publishes
`ghcr.io/williamrice/doghouse:<tag>` with the Git tag as its image tag. Publish a
new version tag for each new release.

Manage GHCR visibility in GitHub's Package settings. Doghouse requires a private
package. Check the visibility there before deploying an image to Warhome. GitHub
requires replacing a public package to restore private access. Give the identity
behind Warhome's existing GHCR credentials package `Read` access. Warhome pulls
with its protected Docker configuration at `/srv/warhome/secrets/ghcr` and
pull-only `read:packages` credentials. Tagging and publishing do not deploy
anything.

## Handoff for the Warhome infra agent

Add a versioned Doghouse deployment in `warhome-infra`, following its existing
per-app Compose, networking, operator jobs, and secret-file conventions. Deploy
a specific published version only after owner approval. The Doghouse image
runs as UID/GID `10001:10001`, starts in `/app/backend`, and includes the frontend,
Alembic configuration, and both migration branches. Do not add a PostgreSQL
container to the Doghouse production stack.

Use the same image for these commands:

| Service or job | Container command | Access |
| --- | --- | --- |
| Dashboard | `uvicorn doghouse.dashboard_server:app --host 0.0.0.0 --port 8080` | Caddy reaches port 8080 over `doghouse_proxy`. Publish no dashboard host port. |
| ESP ingestion | `uvicorn doghouse.main:app --host 0.0.0.0 --port 8080` | Publish only to Warhome's explicit LAN IPv4 address on a dedicated host port. Keep off the Caddy proxy network. |
| Weather worker | `python -m doghouse.weather` | Internal database access and outbound HTTPS to OpenWeather. Publish no port. |
| Migration job | `alembic upgrade heads` | Run explicitly with migration credentials before starting the new image. |
| Account and device administration | `python -m doghouse.accounts seed-admin <username>`, `python -m doghouse.accounts create-user <username>`, `python -m doghouse.devices register <device-id>` | Run as local operator commands. Account provisioning requires a terminal with hidden password input. |

### Network boundaries

- Create an external `doghouse_proxy` bridge for Caddy and the dashboard, and an
  external internal `doghouse_data` bridge for the app services and the existing
  PostgreSQL service. Give PostgreSQL the `postgres` alias on that network.
  Follow Warhome's bootstrap conventions. Keep Caddy off the data network.
- Allow Caddy's public HTTPS site to proxy only `GET` and `HEAD` for `/`,
  `/dashboard/conditions`, `/static/*`, and `/login`, and only `POST` for
  `/login` and `/logout`. Return 404 for everything else. The dashboard-only
  server has no telemetry or OpenAPI route. Configure Uvicorn to trust forwarded
  client addresses only from the actual Caddy proxy so the login throttle sees
  distinct clients. Keep dashboard session cookies secure.
- Bind the ESP port to the LAN address and verify the actual Docker forwarding
  rules allow only the intended LAN or IoT subnet. Do not forward that port
  from the Internet. If publishing fails on an internal-only bridge, attach a
  separate ingress bridge to the ingestion service. Give only the worker a
  separate outbound network when needed for weather calls.
- Point the ESP at the LAN endpoint ending in `/api/v1/telemetry`. Keep its
  existing device-token workflow. The current firmware sends the bearer token
  over plain HTTP, so keep ESP traffic on a trusted LAN or isolated IoT network.
  A LAN client should reach that endpoint, and
  an off-LAN client should be unable to reach ingestion at either the LAN port
  or the public dashboard hostname.

### Runtime configuration and database

Create a dedicated `doghouse` database in the existing PostgreSQL 18 cluster.
Use a separate migration/admin role and least-privilege runtime roles. The dashboard
needs to read reporting data, `devices.device_id`, and account hashes.
Its device lookup needs no access to `devices.token_digest`. Grant session
select, insert and delete, plus login throttle select, insert, update and delete. Ingestion needs device credential lookup and row locking,
plus insert/select on sensor readings. The worker needs weather tables and
Procrastinate's queue tables and functions. Keep database ownership with the
migration role. Plan grants with the existing Warhome PostgreSQL process.

Use `DOGHOUSE_DATABASE_DSN` for nonsecret connection settings, including
`host=postgres`, the app database and role, `sslmode=verify-full`, and
`sslrootcert` pointing to Warhome's mounted PostgreSQL public CA. The image
automatically reads these mounted files in `/run/secrets`:

| Secret filename | Mount into |
| --- | --- |
| `DOGHOUSE_DATABASE_PASSWORD` | Each DB client, using that service's role password |
| `DOGHOUSE_SESSION_SECRET` | Dashboard only, generated privately with high entropy |
| `DOGHOUSE_OPENWEATHER_API_KEY` | Worker only |

Set `DOGHOUSE_WEATHER_LATITUDE` and `DOGHOUSE_WEATHER_LONGITUDE` as private
runtime configuration for the worker. Leave the default secure cookie setting
and production password minimum in place. Verify UID 10001 can read its
mounted files under Warhome's existing restrictive permissions. Keep runtime
secrets out of image builds, container arguments, and Git.

Before publishing the Caddy route, verify the admin and second account can
sign in and sign out over HTTPS. Confirm anonymous dashboard requests require
sign-in and that only trusted LAN clients can submit telemetry. Check both
services on their internal `/health/ready` endpoints and confirm the worker
stores weather. Follow Warhome's backup and restore procedures for schema
changes. For image-only rollback, select the prior compatible version tag
in the infra Compose file. Review migration compatibility before rolling
back an image against a changed database.

## Optional physical display

When enabling a display, mount `DOGHOUSE_DISPLAY_READ_TOKEN` only on the
dashboard service. Set `DOGHOUSE_DISPLAY_DEVICE_ID` if it differs from
`doghouse-01`. Add only `GET /api/v1/display/<configured-device-id>` to the
Caddy allowlist and forward its Authorization header. The route uses its own
read-only bearer token. See [display configuration](../display/README.md).
