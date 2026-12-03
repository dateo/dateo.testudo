#!/usr/bin/env bash
# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Prepare a release in a branch of its own: set the version in galaxy.yml and release the
# changelog (changelogs/changelog.yaml and CHANGELOG.rst, the fragments are removed).
# Open the result as a PR; after it is merged, tag the merge commit v<version> and push the
# tag. .github/workflows/release.yml then builds, publishes and makes the GitHub release.
#
#   scripts/release.sh 0.1.0
#
# Needs antsibull-changelog (pip install antsibull-changelog).
set -euo pipefail

version=${1:?usage: scripts/release.sh <version>}
[[ $version =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "release: $version is not x.y.z" >&2; exit 1; }
cd "$(dirname "$0")/.."

if git rev-parse -q --verify "refs/tags/v$version" >/dev/null; then
	echo "release: tag v$version exists already" >&2
	exit 1
fi
if ! ls changelogs/fragments/*.yml >/dev/null 2>&1; then
	echo "release: no changelog fragments to release" >&2
	exit 1
fi

sed -i.bak -E "s/^version: .*/version: $version/" galaxy.yml && rm -f galaxy.yml.bak
antsibull-changelog lint
antsibull-changelog release --version "$version"

echo
echo "Released $version in the changelog. Next:"
echo "  git switch -c release/$version && git add -A && git commit -m 'Release $version'"
echo "  open the PR; after it is merged: git tag -a v$version -m 'dateo.testudo $version' <merge commit> && git push origin v$version"
