# DormDesk

DormDesk is a backend for managing a university dormitory. Students apply for
housing, get a bed, report repair problems and invite guests. Commandants review
applications and passes, assign beds and handle tickets. Security staff check
who is allowed into the building today.

The project is built with Django and Django REST Framework. It ships a versioned
REST API under `/api/v1/`, JWT authentication, Redis, Celery and translations
into English, Russian and Kazakh.

![ER diagram](docs/er-diagram.png)

## Contents

- [Features](#features)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Data model](#data-model)
- [Getting started](#getting-started)
- [Running Celery](#running-celery)
- [Filling the database](#filling-the-database)
- [API](#api)
- [Authentication](#authentication)
- [Redis usage](#redis-usage)
- [Celery tasks](#celery-tasks)
- [Localization](#localization)
- [Tests and code style](#tests-and-code-style)
- [Team](#team)

## Features

- Custom user model with email login and three roles: student, commandant,
  security.
- JWT access and refresh tokens; logout revokes both tokens in Redis.
- One-time login codes (OTP) sent by email.
- Buildings, floors, rooms and beds with occupancy statistics.
- Housing applications with approval, rejection, bed assignment and a status
  history.
- Repair tickets with comments, priorities, assignment and auto-escalation.
- Guest passes with approval by the commandant and a daily list for security.
- Per-app permission classes, filtering, custom pagination and rate limits.
- Configured Django admin for every model.
- Interface and API messages in English, Russian and Kazakh.

## Tech stack

| Area | Tools |
|---|---|
| Language | Python 3.13 |
| Framework | Django 5.2, Django REST Framework 3.16+ |
| Auth | djangorestframework-simplejwt |
| Filtering | django-filter |
| Database | SQLite (local), PostgreSQL (production) |
| Cache and broker | Redis, django-redis |
| Background jobs | Celery, Celery Beat |
| Code style | ruff (PEP 8, isort, pyupgrade, bugbear) |

## Project structure

```
DormDeskk/
├── apps/
│   ├── abstracts/   # shared base model, permissions, rate limit decorator, Redis keys
│   ├── users/       # User, StudentProfile, JWT, OTP, language middleware
│   ├── housing/     # Building, Floor, Room, Bed
│   ├── residency/   # HousingApplication, Residency, ApplicationStatusLog
│   ├── tickets/     # Ticket, TicketComment
│   └── passes/      # GuestPass
├── settings/
│   ├── base.py      # settings shared by all environments
│   ├── conf.py      # reads values from settings/.env
│   ├── env/
│   │   ├── local.py # development: SQLite, eager Celery
│   │   └── prod.py  # production: PostgreSQL
│   ├── api_urls.py  # /api/v1/ router
│   ├── urls.py
│   ├── celery.py
│   └── beat.py      # collects periodic tasks from every app
├── requirements/    # base.txt, dev.txt, prod.txt
├── locale/          # project-level translations
├── scripts/         # make_messages.py, check_locales.py
├── templates/
├── docs/            # ER diagram
└── manage.py
```

Each app follows the same layout: `models.py`, `admin.py`, `serializers.py`,
`filters.py`, `permissions.py`, `pagination.py`, `api_views.py`, `api_urls.py`,
`tasks.py`, `management/commands/`, `locale/` and tests.

## Data model

The project has 12 models in 5 apps. Every model inherits `TimeStampedModel`
from `apps/abstracts`, which adds `created_at` and `updated_at`.

| App | Models |
|---|---|
| users | `User`, `StudentProfile` |
| housing | `Building`, `Floor`, `Room`, `Bed` |
| residency | `HousingApplication`, `Residency`, `ApplicationStatusLog` |
| tickets | `Ticket`, `TicketComment` |
| passes | `GuestPass` |

The full diagram is in [docs/er-diagram.png](docs/er-diagram.png) and
[docs/er-diagram.svg](docs/er-diagram.svg).

## Getting started

Requirements: Python 3.13 and a running Redis server.

1. Create and activate a virtual environment, then install the dependencies:

   ```bash
   python -m venv .venv
   # Windows
   .venv\Scripts\activate
   # Linux / macOS
   source .venv/bin/activate

   python -m pip install -r requirements/dev.txt
   ```

2. Create the environment file from the example:

   ```bash
   cp settings/.env.example settings/.env
   ```

   | Variable | Purpose |
   |---|---|
   | `SECRET_KEY` | Django secret key; also signs JWT tokens, use 32+ characters |
   | `DEBUG` | `True` for development |
   | `ALLOWED_HOSTS` | comma-separated host names |
   | `REDIS_URL` | cache: rate limits, OTP, languages, revoked tokens |
   | `CELERY_BROKER_URL` | Celery broker |
   | `CELERY_RESULT_BACKEND` | Celery results |
   | `DEFAULT_FROM_EMAIL` | sender address for emails |
   | `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | PostgreSQL, production only |

3. Apply the migrations and create an administrator:

   ```bash
   python manage.py migrate
   python manage.py createsuperuser
   ```

4. Start the development server:

   ```bash
   python manage.py runserver
   ```

   The admin panel is at `http://127.0.0.1:8000/admin/`, the API at
   `http://127.0.0.1:8000/api/v1/`.

`manage.py` uses `settings.env.local` by default. For production set
`DJANGO_SETTINGS_MODULE=settings.env.prod` and install `requirements/prod.txt`.

## Running Celery

In local settings tasks run immediately (`CELERY_TASK_ALWAYS_EAGER=True`), so a
worker is not required for development. To run tasks in the background, set
`CELERY_TASK_ALWAYS_EAGER=False` in `settings/.env` and start a worker and the
scheduler in separate terminals:

```bash
celery -A settings worker -l info --pool=solo   # --pool=solo is needed on Windows
celery -A settings beat -l info
```

## Filling the database

Every app has its own management command. Run them in this order, because later
apps need users, buildings and residencies:

```bash
python manage.py seed_users
python manage.py seed_housing
python manage.py seed_residency
python manage.py seed_tickets
python manage.py seed_passes
```

`seed_users` accepts `--commandants`, `--security`, `--students` and `--password`.

## API

All endpoints live under `/api/v1/`. List endpoints are paginated and accept
filter parameters; `users` also accepts `page_size`.

| Prefix | Main endpoints |
|---|---|
| `users/` | `register/`, `login/`, `token/refresh/`, `logout/`, `otp/request/`, `otp/verify/`, `password/change/`, `me/`, `me/language/`, `me/profile/`, `profiles/`, `<id>/`, `<id>/deactivate/` |
| `housing/` | `buildings/`, `buildings/<id>/occupancy/`, `floors/`, `rooms/`, `beds/`, `beds/available/`, `beds/<id>/take-out-of-service/`, `beds/<id>/restore/` |
| `residency/` | `applications/` with `approve/`, `reject/`, `cancel/`, `assign-bed/`; `residencies/`, `residencies/my-room/`, `residencies/<id>/move-out/`; `status-logs/` |
| `tickets/` | `/`, `<id>/`, `<id>/comments/`, `<id>/change-status/`, `<id>/assign/` |
| `passes/` | `/`, `today/`, `<id>/`, `<id>/approve/`, `<id>/reject/`, `<id>/cancel/` |

Access is controlled by permission classes in each app's `permissions.py`. For
example, a student sees only their own applications, tickets and passes, and a
commandant sees only the buildings they manage.

## Authentication

1. `POST /api/v1/users/login/` with `email` and `password` returns an `access`
   and a `refresh` token.
2. Send the access token in every request:
   `Authorization: Bearer <access>`.
3. `POST /api/v1/users/token/refresh/` with `refresh` returns a new access token.
4. `POST /api/v1/users/logout/` revokes both tokens. Their `jti` is stored in
   Redis until the token would have expired, so a revoked token is rejected
   even though its signature is still valid.

Access tokens live 30 minutes, refresh tokens 7 days. Login is also possible with
a one-time code: `otp/request/` sends the code by email, `otp/verify/` returns
the tokens.

## Redis usage

| Key | Purpose |
|---|---|
| `ratelimit:{scope}:{id}` | `rate_limit` decorator: requests per user or IP |
| `otp:{user_id}` | one-time login codes with a short lifetime |
| `lang:{user_id}` | cached preferred language of a user |
| `token:{jti}` | revoked JWT tokens |
| `housing:building:{id}:free_beds` | cached occupancy of a building |
| `passes:building:{id}:today` | cached list of today's guest passes |

If Redis is unavailable, protected endpoints answer `503` with a clear message
instead of failing with a server error.

## Celery tasks

| App | Delayed tasks | Periodic tasks (Celery Beat) |
|---|---|---|
| users | OTP email, password changed email | remind students without a profile |
| housing | rebuild building occupancy, notify commandant about a broken bed | daily alert about occupied beds that are out of service |
| residency | notify about an application decision and a move-out | daily check for overdue residencies |
| tickets | notify commandant about a new ticket, notify student about a status change | escalate stale tickets |
| passes | notify student about a decision, notify security about an approved pass | expire overdue passes |

The periodic tasks are registered in `CELERY_BEAT_SCHEDULE`: `settings/beat.py`
collects them from the apps' `schedule.py` modules, and some apps add their
entries when they start (`apps.py`).

## Localization

The supported languages are English (`en`), Russian (`ru`) and Kazakh (`kk`).
Each app keeps its catalogs in `apps/<app>/locale/<lang>/LC_MESSAGES/`.

The language of a response is the `preferred_language` of the authenticated
user. `PreferredLanguageMiddleware` and the JWT authentication class activate it
for every request and cache it in Redis. Anonymous requests are answered in
English.

A user can change the language with `POST /api/v1/users/me/language/`.

To update and compile the catalogs (requires GNU gettext):

```bash
python scripts/make_messages.py
python scripts/check_locales.py
```

## Tests and code style

```bash
python manage.py test apps
python -m ruff check .
python -m ruff format --check .
```

The test suite covers authentication, permissions, filters, pagination,
business rules, Celery tasks, caching and management commands.

## Team

| Member | Area |
|---|---|
| Tolendy Aidos | `users`: custom user, JWT, OTP, Redis, rate limit, language middleware |
| Timur | `housing`: buildings, floors, rooms, beds; DRF setup, API router, pagination |
| Bekarys Sayin | `residency`: housing applications, residencies, status history |
| Adil Tusipov | `tickets`: repair tickets and comments; base permission classes |
| Maksat | `passes`: guest passes; Celery, Beat, translation catalogs |
