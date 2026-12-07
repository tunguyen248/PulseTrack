# PulseTrack

PulseTrack checks public HTTP and HTTPS websites and reports their observed availability,
average response time, and recent check history. The Flask dashboard uses
Chart.js to display the latest response times for the selected website.

[Live demo](https://pulse-track-13fb5d221d7a.herokuapp.com/)

## Run locally

From the repository root, with your Python virtual environment active:

```powershell
python -m pip install -r requirements.txt
python -m flask --app src.app run --debug
```

Open http://127.0.0.1:5000, enter a domain or full URL, and click **Run check**.
For example, `github.com` becomes `https://github.com`. Use **View report**
to open that address's existing history without running another check.
Local checks are stored in SQLite. The Heroku deployment uses PostgreSQL
through `DATABASE_URL`.

## Architecture

```mermaid
flowchart TD
    Browser["Dashboard and Chart.js"] -->|"Run Check"| Web["Flask web app"]
    Web -->|"Synchronous HTTP check"| Target["Public HTTP/HTTPS websites"]
    Web -->|"Save checks and read reports"| DB["SQLite locally or PostgreSQL on Heroku"]
    Web -->|"Publish monitoring.requested"| Queue["AMQP broker"]
    Queue -->|"Deliver event"| Worker["Python worker"]
    Worker -->|"Run HTTP check"| Target
    Worker -->|"Save before acknowledging"| DB
```

The dashboard uses the synchronous REST endpoint. Clients can also submit
a background check through `/api/check-jobs`. The worker saves the result
before acknowledging the message. The event ID prevents duplicate history
rows if the broker redelivers a processed event.

For local background checks, start RabbitMQ on port 5672 and run
`python -m src.worker` in a second terminal. On Heroku, the `Procfile`
defines separate web and worker processes, and CloudAMQP provides the
broker connection through `CLOUDAMQP_URL`.

## API

| Endpoint | Behavior |
| --- | --- |
| `POST /api/checks` | Run and save a check. Returns `201`. |
| `GET /api/checks?url=...` | Return the latest 10 checks for the target. |
| `GET /api/report?url=...` | Return availability, average response time, counts, and recent checks. |
| `POST /api/check-jobs` | Queue a background check. Returns `202` and an event ID. |
| `GET /health` | Return the application's health response. |
| `GET /metrics` | Return request and server-error counts for the serving worker. |

POST requests take a JSON body such as `{"url":"https://example.com"}`.
Domains without a scheme default to HTTPS. URLs are normalized consistently
for the dashboard, API, and background worker; paths and query strings identify
separate monitored endpoints. Root URLs with or without a trailing slash share
the existing history. Fragments are ignored.

Only public destinations are supported. Invalid URLs, credentials in URLs,
localhost, private networks, and reserved IP addresses are rejected. All DNS
answers must be public, and outgoing connections use the validated IP while
preserving the original Host header and TLS certificate verification. Up to
three redirects are followed, with the destination checked on every hop.
Queued checks are validated both before publishing and when the worker runs.
The API returns `400` for invalid or blocked targets. DNS/network failures
during a synchronous check are saved as failed checks.

Observed availability is the percentage of saved checks that returned
HTTP 2xx. Average response time uses checks with a recorded response time.
Application metrics reset when the serving worker restarts.

## Tests and deployment

```powershell
python -m pytest -q
```

The suite covers collector and analyzer behavior, URL validation and public-address
restrictions, database persistence, REST endpoints, and custom-URL messaging.
It uses mocked HTTP responses and DNS answers with temporary SQLite
databases. GitHub Actions runs pytest on pushes and pull requests.

Heroku runs the Flask app with Gunicorn. Application logs include the
request method, route, status code, and duration. The delivery gate is
configured in Heroku's GitHub automatic deploy settings when **Wait for
CI to pass before deploy** is enabled.
