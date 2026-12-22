#!/usr/bin/env bash
# Upload installer(s) to the GitHub Release for the current tag, creating the release if needed.
# Each platform job calls this independently. Usage: publish_release.sh <file>...
set -euo pipefail
TAG="${GITHUB_REF_NAME:?not a tag build}"
REPO="${GITHUB_REPOSITORY:?}"
if ! gh release view "$TAG" --repo "$REPO" >/dev/null 2>&1; then
  # Two jobs may race to create it; if creation fails because it now exists, carry on.
  gh release create "$TAG" --repo "$REPO" --title "JobHunt Agent $TAG" --notes-file "${RELEASE_NOTES:-docs/RELEASE_NOTES.md}" --latest \
    || gh release view "$TAG" --repo "$REPO" >/dev/null
fi
gh release upload "$TAG" "$@" --clobber --repo "$REPO"
echo "Published: $*"
