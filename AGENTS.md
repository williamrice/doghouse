# AGENTS.md

## Project Mission

Doghouse is a self-hosted IoT application for collecting, storing, visualizing, and analyzing environmental conditions in a dog house.

The application must be reliable, secure, maintainable, performant, and efficient on modest hardware. Favor production-quality engineering practices without unnecessary enterprise complexity.

### Project Priorities

In order of importance:

1. Correctness, security, and data integrity.
2. Reliable sensor collection, persistence, and failure recovery.
3. Useful, responsive reporting and visualization.
4. Maintainability and reproducible deployments.
5. Measured performance improvements.
6. Future heater integration, predictive analytics, and AI-assisted recommendations.

Deliver working vertical slices. Do not implement future features prematurely.

## Engineering Principles

- Follow SOLID, DRY, KISS, and YAGNI principles pragmatically.
- Prefer composition over inheritance.
- Prefer explicit behavior over implicit framework magic.
- Favor readable, idiomatic code over clever implementations.
- Maintain clear separation of concerns.
- Keep modules cohesive and dependencies loosely coupled.
- Design for testability.
- Avoid speculative abstractions and premature optimization.
- Use established, well-maintained libraries instead of reinventing existing functionality.
- Evaluate architectural decisions against actual project requirements.
- Never sacrifice correctness or security for development convenience.
- Leave code in a better state without introducing unrelated refactoring.

## Technology Stack

### Firmware

- C++
- PlatformIO
- Arduino ESP8266 framework
- LoLin NodeMCU V3 ESP8266
- Adafruit DHT sensor library
- DHT11 initially, with future DHT22 support
- LittleFS for persistent offline buffering when implemented

### Backend

- Python 3.14
- uv for Python environment and dependency management
- FastAPI
- Uvicorn
- Pydantic
- Pydantic Settings
- Psycopg 3
- PostgreSQL connection pooling
- Alembic database migrations
- Procrastinate for PostgreSQL-backed durable background jobs
- HTTPX for external HTTP integrations
- Structured logging using Structlog or standard-library logging

Prefer direct, parameterized SQL using Psycopg. Do not introduce an ORM unless there is a demonstrated benefit and the owner approves the decision.

### Frontend

- Jinja2
- HTMX
- Chart.js
- HTML and CSS
- Minimal JavaScript

Prefer server-rendered pages and progressive enhancement. Do not introduce React, Angular, Vue, a separate SPA, or a Node.js build pipeline without a demonstrated requirement.

### Development and Quality

- Arch Linux
- Git
- GitHub
- GitHub CLI
- GitHub Projects
- GitHub Actions
- Ruff
- Pyright
- Pytest
- Testcontainers where appropriate
- Docker and Docker Compose

### Future Integrations

- OpenWeather current weather and forecast APIs
- TinyTuya for compatible PETNF heater integration
- ntfy for notifications
- scikit-learn and SciPy for predictive analytics
- OpenAI Python SDK for configurable OpenAI-compatible LLM endpoints

Verify dependency compatibility, maintenance status, security posture, and documented APIs before adoption.

Commit dependency lockfiles. Prefer supported stable releases. Do not silently replace the agreed technology stack.

## Architecture

Use a modular monolith with independently runnable API and background worker processes.

The API and workers should share domain logic, configuration, database access, and integration implementations.

Avoid microservices unless a concrete operational requirement justifies them.

### Target Repository Structure

Introduce directories incrementally as functionality requires them.

```text
doghouse/
├── AGENTS.md
├── README.md
├── .gitignore
├── .github/
│   └── workflows/
├── firmware/
│   ├── platformio.ini
│   ├── include/
│   ├── src/
│   └── test/
├── backend/
│   ├── .env.example
│   ├── compose.yaml
│   ├── pyproject.toml
│   ├── uv.lock
│   ├── Dockerfile
│   ├── alembic.ini
│   ├── migrations/
│   ├── src/
│   │   └── doghouse/
│   │       ├── main.py
│   │       ├── config.py
│   │       ├── api/
│   │       ├── domain/
│   │       ├── services/
│   │       ├── database/
│   │       ├── integrations/
│   │       ├── jobs/
│   │       ├── templates/
│   │       └── static/
│   └── tests/
│       ├── unit/
│       └── integration/
└── docs/
    ├── architecture.md
    ├── hardware.md
    ├── deployment.md
    └── adr/
```

Preserve the existing working prototype while migrating toward this structure.

Do not create empty architectural layers merely to conform to the proposed layout.

### Application Boundaries

- API routes handle request validation, authorization, and response generation.
- Application services orchestrate use cases.
- Domain logic contains business rules and deterministic calculations.
- Database modules manage SQL, transactions, and persistence.
- Integration modules encapsulate third-party services.
- Background jobs orchestrate asynchronous processing.
- Presentation modules handle UI rendering and formatting.

Keep HTTP, database, and third-party integration concerns out of domain calculations.

Do not introduce generic repository abstractions, service locators, unnecessary factories, or complex dependency injection frameworks.

## Python Standards

- Use modern Python syntax and idiomatic language features.
- Provide type annotations for public interfaces and application functions.
- Avoid untyped dictionaries when a defined data model is appropriate.
- Prefer Pydantic models for external input and output contracts.
- Use dataclasses or typed domain models for internal application logic when appropriate.
- Use specific exceptions and meaningful error messages.
- Never silently swallow exceptions.
- Use context managers for resources.
- Use asynchronous I/O where appropriate.
- Never execute blocking operations directly on an asynchronous event loop.
- Keep functions focused and modules reasonably sized.
- Document non-obvious architectural decisions and public contracts.
- Avoid comments that merely restate code.
- Do not use mutable global state for application data.
- Centralize configuration and validate required settings at startup.

## Firmware Standards

The ESP8266 is a telemetry device, not a business logic processor.

Its responsibilities are:

- Sensor initialization and collection.
- Wi-Fi connectivity.
- Telemetry serialization.
- HTTP communication.
- Time synchronization.
- Reliable delivery and bounded retry buffering.
- Basic device health reporting.

Weather integration, reporting, predictions, and thermostat decisions belong on the backend.

### Hardware

- Board: LoLin NodeMCU V3 ESP8266.
- PlatformIO environment: nodemcuv2.
- Sensor: DHT11.
- Sensor data pin: D2 / GPIO4.
- Sensor power: 3.3V.
- Serial monitor: 115200 baud.
- USB serial driver: CH341/CH340 on Linux.

### Firmware Requirements

- Keep sampling intervals configurable.
- Production sampling target: 60 seconds.
- Support DHT11 and DHT22 without changing the API contract.
- Include sensor model in telemetry.
- Reject failed or non-finite sensor measurements.
- Use bounded network connection and request timeouts.
- Avoid indefinite Wi-Fi connection loops in production.
- Prefer wrap-safe millis-based scheduling over long blocking delays.
- Implement Wi-Fi reconnection with appropriate backoff.
- Keep memory usage and allocations predictable.
- Check serialization buffer boundaries.
- Preserve original reading identifiers during retries.
- Synchronize timestamps using NTP.
- Represent uncertain timestamps explicitly.
- Implement bounded offline buffering.
- Use crash-tolerant, wear-conscious persistent storage when implemented.
- Define buffer overflow behavior and report dropped readings.
- Remove buffered readings only after confirmed application acceptance.

Build firmware using placeholder configuration in CI.

Never flash connected hardware without coordinating with the owner.

## API Standards

- Version public API endpoints.
- Use REST conventions and appropriate HTTP status codes.
- Validate all untrusted inputs.
- Maintain typed request and response contracts.
- Keep OpenAPI documentation accurate.
- Bound request sizes and query result sizes.
- Provide predictable error responses.
- Support device-specific authentication.
- Preserve backward compatibility during incremental development.
- Document any breaking contract changes.
- Provide liveness and readiness endpoints.

The existing telemetry endpoint is:

```text
POST /api/v1/telemetry
```

The current prototype is unauthenticated and prints incoming readings. This is development-only behavior.

Production ingestion must acknowledge a reading only after successful durable persistence.

## Database Standards

Use standard PostgreSQL. Do not introduce TimescaleDB or another specialized database unless measured requirements justify it.

### Data Integrity

- Use appropriate primary keys, foreign keys, unique constraints, and check constraints.
- Use database constraints to enforce critical invariants.
- Use parameterized SQL exclusively.
- Use explicit transaction boundaries.
- Use stable device-generated reading identifiers for idempotent ingestion.
- Handle duplicate and concurrent ingestion correctly.
- Store temperatures in Celsius.
- Store humidity as percentages from 0 to 100.
- Support fractional and negative temperature values.
- Store timestamps using TIMESTAMPTZ.
- Store timestamps in UTC.
- Display Fahrenheit and configurable local time, defaulting to America/New_York.
- Distinguish measurement time from receipt time.
- Never fabricate missing timestamps.
- Never substitute zero for missing measurements.
- Preserve sensor model and other relevant provenance.
- Represent stale, missing, and uncertain data explicitly.

### Database Migrations

- Use Alembic for versioned schema migrations.
- Commit all migrations.
- Test migrations against disposable PostgreSQL instances.
- Never modify an already-applied migration without an approved recovery plan.
- Avoid destructive migrations without explicit authorization and recovery procedures.
- Document significant schema changes.

### Query Performance

- Use connection pooling.
- Create indexes based on actual query patterns.
- Avoid N+1 queries.
- Avoid unbounded historical queries.
- Perform aggregation and downsampling in PostgreSQL.
- Use pagination where appropriate.
- Inspect query plans for expensive queries.
- Avoid retrieving entire tables into application memory.
- Preserve meaningful minimum and maximum values during chart downsampling.

At approximately 525,600 sensor readings per year, standard PostgreSQL should be more than sufficient.

## Background Processing and Reliability

Prefer Procrastinate with PostgreSQL-backed durable jobs.

Verify Python and PostgreSQL compatibility, transaction integration, scheduling behavior, retry behavior, and abandoned-job recovery before adopting the dependency.

Do not introduce Redis, RabbitMQ, Celery, or additional queue infrastructure without a demonstrated requirement.

### Job Requirements

- Jobs must survive process and container restarts.
- Design for at-least-once execution.
- Job handlers must be idempotent.
- Use bounded retries with exponential backoff and jitter.
- Respect external service rate limits and Retry-After headers.
- Distinguish temporary and permanent failures.
- Provide visibility into failed and exhausted jobs.
- Provide controlled replay mechanisms.
- Recover jobs abandoned by crashed workers.
- Bound concurrency and external request timeouts.
- Prevent duplicate scheduled jobs where necessary.

When ingestion requires a downstream job, use a shared database transaction or transactional outbox pattern so data and required work are persisted atomically.

External service outages must never prevent successful sensor ingestion.

## Weather Integration

Use OpenWeather as the initial weather provider.

Collect current weather independently of sensor ingestion. This allows outdoor observations to continue during ESP outages and prevents unnecessary API calls.

Initial configuration:

- Sensor collection: 60 seconds.
- Current weather collection: 300 seconds.
- Forecast collection: 3600 seconds.

All intervals must be configurable.

### Weather Observations

Retain available fields including:

- Outdoor temperature.
- Feels-like temperature.
- Relative humidity.
- Atmospheric pressure.
- Wind speed.
- Wind gusts.
- Wind direction.
- Cloud coverage.
- Precipitation.
- Weather conditions.
- Observation timestamp.
- Retrieval timestamp.

Retain raw provider responses where useful for troubleshooting and future analytics, subject to applicable provider terms.

### Weather Forecasts

Preserve historical forecast snapshots rather than overwriting them.

Distinguish:

- When the forecast was retrieved.
- When the predicted conditions are expected to occur.
- Which provider generated the forecast.

Forecast history will support future predictive analytics and forecast accuracy evaluation.

Correlate sensor and weather observations using timestamps and explicit acceptable time tolerances.

Never associate current weather with historical sensor readings simply because the readings were uploaded late.

Respect API quotas and subscription limitations.

## Reporting and User Experience

The dashboard is the primary product.

Prioritize a clean, responsive, accessible, mobile-friendly experience.

Initial reporting requirements:

- Current dog house temperature.
- Current outdoor temperature.
- Current indoor humidity.
- Indoor versus outdoor temperature difference.
- Historical temperature charts.
- Historical humidity charts.
- Configurable date ranges.
- Minimum, maximum, and average temperatures.
- Weather conditions.
- Device health and last-seen timestamps.
- Data freshness indicators.
- CSV export.

Use clear units and labels.

Show gaps in data instead of inventing or interpolating observations without disclosure.

Use synthetic data only in clearly labeled demonstrations and tests.

Do not build complex frontend infrastructure for functionality that can be delivered with server-rendered pages.

## Security and Privacy

This is a public GitHub repository.

Treat all commits, issues, pull requests, workflow logs, screenshots, and build artifacts as potentially public.

### Secrets

Never commit or expose:

- Wi-Fi credentials.
- Database passwords.
- Device authentication tokens.
- OpenWeather API keys.
- Tuya credentials or local encryption keys.
- AI API keys.
- Private deployment configuration.
- Identifiable household telemetry.
- Exact physical location.

Use ignored local configuration files, environment variables, runtime secret injection, and sanitized example configuration.

Do not embed secrets in Docker image layers, build arguments, URLs, logs, or exception messages.

Treat accidental credential exposure as a credential rotation incident.

### Application Security

- Authenticate production telemetry using unique, revocable device credentials.
- Verify device identity against authenticated credentials.
- Separate device permissions from dashboard and administrator permissions.
- Use HTTPS with certificate validation.
- Never disable certificate verification to resolve connectivity issues.
- Validate all external inputs.
- Use parameterized SQL.
- Escape untrusted template content.
- Protect authenticated browser state-changing requests against CSRF.
- Apply appropriate rate limits.
- Restrict CORS configuration.
- Use secure cookie settings where applicable.
- Apply least-privilege authorization.
- Return sanitized production error responses.

### Infrastructure Security

- Do not expose PostgreSQL or IoT devices directly to the public Internet.
- Prefer trusted LAN or VPN access.
- Use a TLS reverse proxy where appropriate.
- Run containers as non-root users where practical.
- Use restricted database accounts.
- Separate migration privileges where appropriate.
- Minimize container dependencies.
- Use narrowly scoped GitHub Actions permissions.
- Use verified release version tags for third-party CI actions and Docker images. Avoid commit SHAs and image digests.
- Never expose production secrets to untrusted pull request workflows.
- Audit dependencies and container images for vulnerabilities.
- Document and remediate applicable security findings.

Never disable a security control merely to make a build or test pass.

## Performance

Optimize for predictable resource usage, responsiveness, and operational efficiency.

- Use connection pooling.
- Use appropriate asynchronous I/O.
- Bound background concurrency.
- Reuse HTTP clients.
- Configure explicit request timeouts.
- Avoid unnecessary allocations.
- Avoid repeatedly loading large datasets.
- Aggregate time-series data at the database layer.
- Use bounded chart datasets.
- Avoid unnecessary external API calls.
- Cache only where justified.
- Measure meaningful performance changes before and after implementation.

Do not introduce distributed caches, specialized databases, or additional infrastructure without evidence of a bottleneck.

## Observability

Use structured logging and actionable error messages.

Provide visibility into:

- API request failures.
- Sensor last-seen timestamps.
- Sensor measurement failures.
- Duplicate readings.
- Device connectivity.
- Weather integration freshness.
- Background queue depth.
- Age of pending jobs.
- Failed background jobs.
- Database readiness.
- Application uptime.

Use UTC timestamps internally.

Do not log authentication tokens, credentials, or sensitive request data.

Monitoring must distinguish an unavailable system from an actual environmental reading.

## Testing

Tests are part of implementation, not an optional follow-up activity.

### Unit Tests

Cover:

- Validation.
- Temperature conversions.
- Domain calculations.
- Timestamp correlation.
- Retry behavior.
- Data freshness.
- Error handling.
- Future prediction and thermostat rules.

### Integration Tests

Cover:

- Telemetry ingestion.
- Authentication and authorization.
- PostgreSQL persistence.
- Duplicate and concurrent submissions.
- Transaction rollback.
- Database migrations.
- Durable job processing.
- Worker crash recovery.
- External integration failures.
- Reporting queries.

Use real PostgreSQL for PostgreSQL-specific integration tests.

Do not substitute SQLite for PostgreSQL behavior.

Mock external APIs and devices. CI must not depend on live home infrastructure or personal credentials.

### Quality Gates

Run applicable checks before completing work:

```bash
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest
```

Firmware:

```bash
pio run -e nodemcuv2
```

Validate Docker Compose configuration and database migrations when modified.

These commands become mandatory once the corresponding tooling is configured.

Report any failed or unexecuted checks honestly.

## Deployment

Development:

- Native Python execution using uv.
- Local PostgreSQL through Docker Compose.
- Firmware development through PlatformIO.

Production:

- Docker Compose.
- Separate API and worker processes.
- Prefer a shared application container image.
- Existing external PostgreSQL server.
- Runtime configuration through environment variables or secret injection.

Provide:

- Reproducible builds.
- Health checks.
- Graceful shutdown.
- Appropriate restart policies.
- Database backup and restore documentation.
- Migration procedures.
- Deployment and rollback documentation.

Never deploy to the owner's home server without authorization.

## Future Heater Integration

Heater integration is not an MVP requirement and must not block monitoring or reporting.

The heater is a PETNF 500W Wi-Fi dog house heater registered with Smart Life. The exact model and supported local Tuya protocol require verification.

Prefer TinyTuya local network integration if supported.

Begin with read-only monitoring.

Do not assume that heater enabled status means the heating element is actively operating.

Before implementing live control:

- Confirm device protocol and data points.
- Confirm temperature units and scaling.
- Confirm native thermostat behavior.
- Validate commands under supervision.
- Evaluate power and network failure behavior.
- Obtain explicit owner approval.

Never bypass the heater's native thermostat or thermal safety mechanisms.

Never implement improvised mains-power switching.

Future automation must reject stale commands and require fresh, validated observations.

DHT11 is a prototype sensor. Upgrade to suitable hardware before relying on freezing-temperature monitoring or automation.

## Future Predictive Analytics and AI

AI functionality is a future milestone.

The goal is to predict overnight dog house conditions using:

- Historical indoor temperatures.
- Historical outdoor weather.
- Current sensor readings.
- Recent temperature trends.
- Forecasted weather.
- Wind conditions.
- Historical heater activity when available.
- Learned thermal characteristics.

Start with deterministic calculations, statistical models, and interpretable regression before considering complex machine learning.

Keep numerical prediction separate from LLM-generated interpretation.

Use historical forecast snapshots to avoid future-data leakage during evaluation.

Evaluate predictions using previously unseen time periods and record uncertainty.

### OpenAI-Compatible Integration

Support configurable:

- Base URL.
- API key.
- Model name.
- Request timeout.
- Enablement flag.

The application must support compatible local and hosted inference providers without requiring architectural changes.

Prefer direct OpenAI SDK integration over unnecessary agent frameworks, vector databases, or orchestration libraries.

Validate structured model output.

AI functionality must be disabled by default until configured.

Record prediction inputs, model versions, generated recommendations, and subsequent accuracy measurements when implemented.

### AI Safety

AI recommendations are advisory only.

- Never give an LLM direct heater actuator access.
- Never allow AI to override independent safety controls.
- Never fabricate predictions when historical data is insufficient.
- Explicitly identify stale data and uncertainty.
- Never present an AI prediction as a guarantee of animal safety.
- Monitoring, reporting, and deterministic alerts must work without AI.

## GitHub Project Management

Repository:

https://github.com/williamrice/doghouse

Use GitHub Issues, Milestones, and GitHub Projects as the authoritative source of project work and status.

Use GitHub CLI for project management.

### Issues

Every meaningful implementation task should have an associated issue.

Issues should include:

- Objective.
- Scope.
- Relevant technical requirements.
- Dependencies.
- Acceptance criteria.
- Validation steps.

Avoid creating duplicate issues.

Keep deferred features in the backlog.

### Milestones

Organize milestones around independently usable project outcomes.

Do not invent delivery deadlines without owner approval.

### Development Workflow

1. Inspect current repository status.
2. Review the relevant issue and acceptance criteria.
3. Identify applicable instructions in AGENTS.md.
4. During rapid prototyping, work on `main` when authorized. After the first release, create or use an appropriate feature branch.
5. Implement the smallest coherent solution.
6. Add or update tests.
7. Run applicable quality checks.
8. Review the diff for correctness and security.
9. Update relevant documentation.
10. Commit with a descriptive message.
11. For feature branches, create a pull request linked to the issue.
12. Update issue and GitHub Project status.

After the first release, prefer reviewed pull requests over direct pushes to `main`.

Do not merge pull requests, force-push, rewrite history, modify branch protection, or change repository visibility without authorization.

Do not close issues before their acceptance criteria and required validation are complete.

Use clear, focused commits. Avoid combining unrelated changes.

## Agent Collaboration

- Inspect the actual repository before making assumptions.
- Preserve working functionality and existing user changes.
- Do not silently expand task scope.
- Do not introduce unrelated refactoring.
- Document meaningful architectural decisions in short ADRs.
- Keep README and operational documentation synchronized with implementation.
- Escalate consequential architecture, security, cost, or deployment decisions.
- Never claim that unexecuted tests passed.
- Clearly distinguish verified behavior from assumptions.

For interactive hardware setup and manual troubleshooting, provide one small actionable goal at a time. Wait for the owner's results before proceeding.

For autonomous implementation, work within the agreed issue scope and provide concise progress updates.

## Definition of Done

Work is complete when:

- Acceptance criteria are satisfied.
- Relevant tests and quality checks pass.
- Security and failure scenarios have been considered.
- Documentation and configuration examples are updated.
- No credentials or sensitive information are committed.
- Changes are appropriately scoped.
- GitHub issue and project status reflect actual progress.
- Remaining limitations and unverified behavior are explicitly documented.

## Current Scope

The immediate priority is:

1. Reliable sensor ingestion.
2. PostgreSQL persistence.
3. Outdoor weather collection.
4. Durable background processing.
5. Historical forecast retention.
6. Dashboard and reporting.
7. Monitoring and alerting.
8. Production deployment.

Heater integration, predictive analytics, AI recommendations, and supervisory thermostat functionality are future milestones.

Do not allow future features to delay a useful, reliable monitoring application.
