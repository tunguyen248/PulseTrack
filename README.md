# PulseTrack

PulseTrack checks approved websites and reports their observed availability,
average response time, and recent check history. The Flask dashboard uses
Chart.js to display the latest response times for the selected website.

[Live demo](https://pulse-track-13fb5d221d7a.herokuapp.com/)

## Run locally

From the repository root, with your Python virtual environment active:

```powershell
python -m pip install -r requirements.txt
python -m flask --app src.app run --debug
```

Open http://127.0.0.1:5000, choose a website, and click **Run Check**.
Local checks are stored in SQLite. The Heroku deployment uses PostgreSQL
through `DATABASE_URL`.

## Architecture

```mermaid
flowchart TD
    Browser["Dashboard and Chart.js"] -->|"Run Check"| Web["Flask web app"]
    Web -->|"Synchronous HTTP check"| Target["Approved websites"]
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
Approved targets are `https://example.com` and `https://www.google.com`.
The API returns `400` for unsupported targets.

Observed availability is the percentage of saved checks that returned
HTTP 2xx. Average response time uses checks with a recorded response time.
Application metrics reset when the serving worker restarts.

## Tests and deployment

```powershell
python -m pytest -q
```

The suite covers collector and analyzer behavior, database persistence,
and REST endpoints. It uses mocked HTTP responses and temporary SQLite
databases. GitHub Actions runs pytest on pushes and pull requests.

Heroku runs the Flask app with Gunicorn. Application logs include the
request method, route, status code, and duration. The delivery gate is
configured in Heroku's GitHub automatic deploy settings when **Wait for
CI to pass before deploy** is enabled.