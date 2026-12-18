#!/bin/sh -e
# Scan the published Docker images of the latest release for known vulnerabilities.
# Requires CI_PROJECT_URL and CI_REGISTRY_IMAGE to be set.
# TRIVY_TAG scans another tag than the latest release.
# Finding vulnerabilities is not an error; failing to scan is.
# The details go to trivy-report/ and only the totals to the job log, which is public.
TAG=$TRIVY_TAG
if [ -z "$TAG" ]; then
  # Only final releases (v26.10, not v26.10b3). The "latest" tag of the registry is not updated.
  TAG=$(git ls-remote --tags --refs --sort=-version:refname "$CI_PROJECT_URL.git" 'v*' \
    | sed 's|.*refs/tags/||' | grep -E '^v[0-9]+(\.[0-9]+)+$' | head -n 1)
fi

if [ -z "$TAG" ]; then
  echo "No release tag found"
  exit 1
fi

mkdir -p trivy-report

for NAME in app nginx mail; do
  IMAGE="$CI_REGISTRY_IMAGE/$NAME:$TAG"
  # App image uses the root level of the container
  if [ "$NAME" = "app" ]; then IMAGE="$CI_REGISTRY_IMAGE:$TAG"; fi

  echo "Scanning $IMAGE"
  trivy image --image-src remote --scanners vuln --severity HIGH,CRITICAL --ignore-unfixed \
    --ignore-policy ci/trivy-ignore.rego --timeout 30m --no-progress --quiet \
    --format json --output "trivy-report/$NAME.json" "$IMAGE"
  trivy convert --quiet --format table --output "trivy-report/$NAME.txt" "trivy-report/$NAME.json"
  grep '^Total:' "trivy-report/$NAME.txt" || echo "Nothing found"
done
