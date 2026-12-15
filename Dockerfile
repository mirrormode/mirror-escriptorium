FROM docker.io/library/node:24-alpine AS frontend

WORKDIR /build
COPY ./front /build
RUN npm ci && npm run production

# Pull official base image
FROM registry.gitlab.com/scripta/escriptorium/base:kraken72-dfine044-r2

# try to autodetect number of cpus available
# ENV NGINX_WORKER_PROCESSES auto

ARG VERSION_DATE="passthistobuildcmd"
ENV VERSION_DATE=$VERSION_DATE
ENV FRONTEND_DIR=/usr/src/app/front
ENV LANG=C.UTF-8
ENV LC_ALL=C.UTF-8

# set work directory
WORKDIR /usr/src/app

COPY ./app/entrypoint.sh /usr/src/app/entrypoint.sh
COPY ./app/manage.py /usr/src/app/manage.py
COPY ./app/requirements.txt /usr/src/app/requirements.txt
COPY ./app/uwsgi.ini /usr/src/app/uwsgi.ini

# The base image only changes on base-* tags: bring its Python packages up to
# requirements.txt (as the tests job does), so a dependency bump doesn't need a
# new base image. Only the packages that differ are reinstalled.
RUN pip --no-cache-dir install --root-user-action ignore -q -r requirements.txt

COPY ./app/apps /usr/src/app/apps
COPY ./app/escriptorium /usr/src/app/escriptorium
COPY ./app/locale /usr/src/app/locale
COPY ./app/homepage /usr/src/app/homepage
COPY ./app/contributors /usr/src/app/contributors
COPY --from=frontend /build/dist /usr/src/app/front

RUN apt-get update -q && \
    apt-get install -y --no-install-recommends gettext curl && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*
RUN python manage.py compilemessages

# run entrypoint.sh
ENTRYPOINT ["/usr/src/app/entrypoint.sh"]
