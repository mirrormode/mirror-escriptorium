# AGENTS.md

Guidance for coding agents (and humans) contributing to eScriptorium.
Read it before changing code. It complements the
[contributing guide](https://gitlab.com/scripta/escriptorium/-/wikis/contributing)
and `e2e/README.md`; when they disagree, the code and CI config win.

## What this repository is

A web app to transcribe, annotate and publish historical documents, built on
[kraken](https://kraken.re) for segmentation and text recognition.

| Path | What it holds |
|---|---|
| `app/` | Django project (`manage.py`, settings in `app/escriptorium/`) |
| `app/apps/core/` | Main domain: projects, documents, parts, lines, transcriptions, models, Celery tasks (`tasks.py`) |
| `app/apps/api/` | REST API (Django REST framework, schema with drf-spectacular) |
| `app/apps/imports/` | Imports and exports (images, PDF, IIIF, ALTO, PAGE, METS, ...) |
| `app/apps/users/`, `reporting/`, `versioning/` | Accounts and groups, task reports, transcription history |
| `app/escriptorium/templates/` | Django templates |
| `app/locale/` | Translations (`de`, `fr`, `en` template) |
| `front/vue/` | New Vue 2 UI: `components/`, `pages/`, Vuex `store/` |
| `front/src/` | Legacy front (jQuery, the segmentation editor, ...), still in use |
| `front/tests/unit/` | Jest tests (`*.spec.js`) |
| `e2e/` | Playwright end-to-end tests, see `e2e/README.md` |
| `docker-compose.yml` | Local stack: web, channelserver (daphne), Celery workers per queue (`celery-jvm`, for text alignment, only in the override example), Postgres, Redis, nginx |

Stack: Python 3.12, Django 5.2 LTS, DRF, Channels, Celery, Postgres 15,
Redis, optional Elasticsearch 7.17. Front built with webpack, on the Node
version of the `Dockerfile`: don't use syntax or packages that need a newer one.

## Commands

Local stack:

```sh
cp variables.env_example variables.env
cp docker-compose.override.yml_example docker-compose.override.yml
docker compose up -d --build  # run it again after changing app/: the code is baked into the image
scripts/refresh-frontend.sh   # after changing front/; then hard-refresh the browser
```

Checks to run before pushing. CI runs the first four; the last two aren't
in CI yet, so run them yourself:

```sh
pre-commit run -a                         # flake8, isort, codespell, file hygiene
(cd app && python manage.py test --parallel auto users api versioning imports core escriptorium reporting)
(cd front && npm ci && npm test)          # Jest
(cd front && npm run production)          # the bundle must build
(cd app && python manage.py makemigrations --check --dry-run)   # no missing migration
(cd front && npx eslint <changed files>)  # ESLint, config in front/.eslintrc.js
```

The Django tests need Postgres and Redis, by default on `localhost` (set
`SQL_HOST` and `REDIS_HOST` for other hosts). To use those of the local stack,
uncomment the `ports` of `db` and `redis` in `docker-compose.override.yml`.

Run a single Django test (in `app/`): `python manage.py test core.tests.test_models.DocumentPartTestCase`.
`manage.py test` loads `escriptorium/test_settings.py` by itself (Celery tasks
run eagerly). End-to-end tests: `e2e/run.sh`, see `e2e/README.md`.

## General guidelines

- **Clear commit messages.** The summary line says what changed in plain
  words; the body says why. No vague messages (`fix`, `update`, `wip`).
- **Limit database changes.** Don't add or alter models, fields or
  migrations unless the feature or fix really needs it, and explain why in
  the MR. Prefer solving the problem with the existing schema.
- **Don't be verbose.** Write the least code that does the job clearly: no
  speculative abstractions, no unused options, no comments restating the
  code. Keep docstrings, MR descriptions and commit messages short.
- **No new external library or component unless needed.** Use the standard
  library, Django/DRF, and the packages and Vue components already in the
  project first. A new dependency must be justified in the MR.
- **Ask when the specification is unclear or doesn't fit the code.** If the
  request is ambiguous, or diverges from the actual architecture (models,
  permissions, task queues, API), stop and ask the user to confirm before
  writing code. Don't guess, and don't bend the architecture to fit the spec.
- **Small, focused changes.** One merge request, one concern. Don't reformat,
  rename or "clean up" code you aren't otherwise changing: it hides the real
  diff and causes conflicts.
- **Read before writing.** Find how the codebase already solves the same
  problem (a manager method, a serializer, a component, a test helper) and
  reuse it rather than adding a parallel way.
- **Every behaviour change comes with a test** that fails without it. A bug
  fix gets a regression test.
- **Don't weaken checks to get green**: no new `# noqa`, skipped tests,
  loosened assertions or lint excludes without a written reason.
- **Leave the tree clean**: no debug prints, `breakpoint()`, commented-out
  code, stray files, or TODOs without an issue.

## Python / Django

- Style is enforced by `pre-commit`: flake8 (max line 120, see `.flake8`) and
  isort (`profile=black`, first-party apps listed in `.isort.cfg`). The code is
  **not** black-formatted: don't run black on existing files.
- **Permissions**: every queryset that returns user data goes through the
  access helpers, e.g. `Project.objects.for_user_read(user)` /
  `for_user_write(user)`, `Document.objects.for_user(user)`. Never fetch by
  primary key alone in a view or API endpoint; use
  `get_object_or_404(<scoped queryset>, pk=pk)`. Add a test that another user
  gets 403/404.
- **Migrations**: only when a schema change is justified (see above); one
  migration per model change, generated with
  `makemigrations` and committed with it. Never edit or delete a migration
  that is already on `develop`; add a new one. Data migrations must work on
  large databases (batch, avoid loading whole tables into memory) and define
  a reverse when possible.
- **Queries**: watch for N+1 queries in list views and serializers
  (`select_related` / `prefetch_related`); documents can have thousands of
  parts and lines.
- **Celery tasks** (`core/tasks.py`): pass ids, not model instances; make
  tasks safe to retry; route new tasks to the right queue in
  `CELERY_TASK_ROUTES` (`settings.py`). Long or GPU work never runs in a
  request.
- **i18n**: wrap user-facing strings in `gettext` (`_`), and use
  `gettext_lazy` for strings evaluated at import time (model fields, form
  labels, class attributes). Don't hand-edit `.po` files for unrelated
  strings.
- **Security**: user content in templates is escaped; sanitize HTML with the
  existing bleach helpers rather than `|safe`. Keep CSRF protection on. No
  secrets, tokens or real user data in code, tests or fixtures.
- **Settings**: new settings read from the environment with a safe default,
  and are added to `variables.env_example` when users may need to change them.

## Front (`front/`)

- New UI work goes in `front/vue/` (Vue 2, Vuex). Touch `front/src/` only to
  fix or maintain the legacy screens that still use it.
- Follow `front/.eslintrc.js` (4-space indent, `vue/recommended`). New
  components get their own folder under `vue/components/<Name>/`.
- API calls go through the existing modules in `front/src/api/` and the
  store, not ad-hoc `fetch`/axios calls in components.
- Accessibility: icon-only buttons need an accessible name (`aria-label` or
  `title`); form fields need labels. The e2e suite relies on them.
- Add or update a Jest test in `front/tests/unit/` for component logic.
- Don't commit `front/dist/` or bump `package-lock.json` unless the change is
  about dependencies.

## Tests

- Django tests live in `app/apps/<app>/tests/test_*.py` (or `tests.py`); the
  `name-tests-test` hook only checks for `test*.py`. Build fixtures with
  `core/tests/factory.py` (`CoreFactoryTestCase`,
  `CoreFactoryTransactionTestCase`) instead of new ad-hoc setup.
- Tests run in parallel, one database per worker: don't rely on test order,
  fixed primary keys, or shared files outside `MEDIA_ROOT`.
- End-to-end specs import `test` and `expect` from `e2e/tests/fixtures.ts`
  and create the objects they change. Slow tests (real trainings, search) go
  in `e2e/tests/nightly/`.

## Dependencies

- Add a dependency only when the standard library or an existing one can't
  do the job, and say why in the MR.
- Pin Python packages with `~=` in `app/requirements.txt` (kept sorted by the
  pre-commit hook). When a version is held back, write the reason in a
  comment next to it.
- Dev-only tools go in `app/requirements-dev.txt`.

## Commits and merge requests

- Branch from `develop`; MRs target `develop`.
- Commit messages: a short summary line (imperative, under ~72 characters,
  optionally prefixed with the area, e.g. `fix(api): ...` or `Editor: ...`),
  then a body explaining **why** when it isn't obvious. One logical change per
  commit.
- The MR description says what changed, why, how it was tested, and links
  the issue (`Closes #123`).
- **Always flag what impacts a production instance** in a dedicated section
  of the MR description (e.g. `## Upgrade notes`): database migrations
  (and how long they may take on a large database), new or changed
  environment variables (`variables.env`), new services, queues or
  dependencies, data to reindex or regenerate, and any manual step for the
  instance admin. Write "None" when there is nothing.
- Don't commit local files: `variables.env`, `docker-compose.override.yml`,
  `local_settings.py`, media, logs, caches.
- CI (`.gitlab-ci.yml`) must pass: lint, Django tests, Jest, front build and
  e2e.
