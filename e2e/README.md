# End-to-end tests

Browser tests of eScriptorium's main user paths, with
[Playwright](https://playwright.dev) (TypeScript). They drive Chromium against
the app running as in production: DEBUG off, real migrations, a real Celery
worker, daphne for HTTP and websockets.

## What runs

- `start-app.sh` migrates the database, seeds it (`manage.py e2e_seed`), then
  starts one Celery worker on every queue and daphne on port 8000, with
  `escriptorium.e2e_settings`. Daphne also serves the static and media files,
  so there is no nginx; mails are written to `app/e2e_mail/`.
- `tests/auth.setup.ts` logs each seeded user in once; the specs reuse that.
- `tests/fixtures.ts` makes every test fail when its page shows a JS error, a
  console error, a server error (5xx) or a missing static file, even if the
  test's own assertions pass. Import `test` and `expect` from there.
- `tests/smoke.spec.ts` opens every main page for the user who may open it.
- One spec per user path, each test on objects of its own:

  | Spec | What it does |
  |---|---|
  | `account` | log in and out, sign up from an invitation, reset a password |
  | `documents` | create, edit and delete projects and documents |
  | `import` | images, PDF, IIIF, ALTO, PAGE and METS imports |
  | `images` | reorder, delete and rotate pages |
  | `segmentation` | the default model on a page (real kraken), the editor |
  | `transcription` | the transcription modal, history, layer comparison, baseline editing, a model upload and OCR |
  | `keyboard` | the virtual keyboard in the transcription modal, with a keyboard set up in the browser |
  | `annotations` | the ontology, image and text annotations |
  | `export` | every export format, the downloads page |
  | `sharing` | documents, projects and teams |
  | `models` | model rights and deletion, a training started then canceled, quotas |
  | `tasks` | task monitoring, canceling, report pages |
  | `staff` | instance status, quotas leaderboard |

`tests/nightly/` holds the tests too slow for every pipeline, which run only
with `E2E_NIGHTLY` set (and then alone):

  | Spec | What it does |
  |---|---|
  | `nightly/training` | a recognition and a segmentation training run to the end, then the new models used |
  | `nightly/search` | a document indexed in Elasticsearch (`manage.py index`), then searched |

They need `KRAKEN_TRAINING_EPOCHS=2` (two epochs a training: kraken's early
stopping would take minutes to hours on a CPU), `DISABLE_ELASTICSEARCH=False`
and `ELASTICSEARCH_URL` pointing at an Elasticsearch 7.17.

`fixtures/` holds the files the tests upload, made by `make_fixtures.py`:
small page images with real text (the segmentation finds their lines),
their ALTO, PAGE, PDF and METS versions, and an untrained recognition
model.

## Seeded data

`manage.py e2e_seed` (only with `escriptorium.e2e_settings`) creates users
with the password `e2e-password`: `e2e-owner` (may train models),
`e2e-collaborator` (the document is shared with them), `e2e-legacy` (legacy
interface, the project is shared with them), `e2e-stranger` and `e2e-staff`;
the project `e2e-project` and a document of two small pages with three lines
each. The ids are written to `.seed.json`, which the specs read.

A spec that changes data creates its own objects, so the specs stay
independent of one another.

## Run them

In CI the `e2e` job runs `e2e/run.sh` on the base image, after the `build`
job, whose `front/dist` it uses. Its report, traces and videos of failed
tests, and the server logs are in the job's artifacts:
`npx playwright show-report e2e/report` after downloading them.

The `e2e-nightly` job runs the nightly tests, with an Elasticsearch service,
in scheduled pipelines (CI/CD > Pipeline schedules) and in a pipeline run
with the variable `NIGHTLY=1`.

Locally, the same script runs in a container of the base image, from the
root of the repository, once the front is built (`npm run production` in
`front/`), on an empty database:

```sh
docker network create e2e
docker run -d --name e2e-db --network e2e -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=e2e postgres:15
docker run -d --name e2e-redis --network e2e redis:alpine
docker run --rm --network e2e -v "$PWD":/src -w /src \
  -e SQL_HOST=e2e-db -e REDIS_HOST=e2e-redis -e POSTGRES_DB=e2e -e POSTGRES_PASSWORD=postgres \
  registry.gitlab.com/scripta/escriptorium/base:kraken72-dfine044-r2 \
  sh -c "pip install -r app/requirements.txt && e2e/run.sh"
```

For the nightly tests, add an Elasticsearch on the same network and the
variables above:

```sh
docker run -d --name e2e-es --network e2e -e discovery.type=single-node \
  -e xpack.security.enabled=false -e ES_JAVA_OPTS="-Xms512m -Xmx512m" elasticsearch:7.17.28
# then, in the docker run above:
#   -e E2E_NIGHTLY=1 -e KRAKEN_TRAINING_EPOCHS=2 -e DISABLE_ELASTICSEARCH=False \
#   -e ELASTICSEARCH_URL=http://e2e-es:9200
```

Arguments of `e2e/run.sh` go to `playwright test`, e.g.
`e2e/run.sh tests/smoke.spec.ts -g editor`. The container runs as root: files
it writes in the checkout (`.cache/`, `e2e/results/`, `app/e2e_media/`) belong
to root afterwards.
