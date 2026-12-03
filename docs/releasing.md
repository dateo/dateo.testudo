---
type: How-to
title: "How do I release dateo.testudo?"
description: "Release the changelog in a pull request, tag the merge commit, and check the GitHub release with its SHA256SUMS."
tags: [howto, release, changelog, checksums]
status: stable
timestamp: "2026-12-03T00:00:00Z"
generated: {by: docs-agent/1, at: "2026-12-03T00:00:00Z"}
sources:
  - .github/workflows/release.yml
  - scripts/release.sh
  - galaxy.yml
  - changelogs/config.yaml
---

# How do I release dateo.testudo?

A release is a tag `v<version>` on `main`. The changelog is released in a PR before the tag,
so that the tag contains it; `.github/workflows/release.yml` then checks that the tag,
`galaxy.yml` and the changelog agree, builds the collection and makes a GitHub release with
the tarball, its `SHA256SUMS` and the release notes. The collection is not published to Ansible Galaxy; it is
installed from the GitHub release or from Git (README.md, Install).

## What are the steps of a release?

1. Everything for the release is merged into `main`, and CI is green there.
2. Release the changelog in a branch of its own:

   ```sh
   git switch main && git pull
   scripts/release.sh 0.1.0          # sets galaxy.yml, runs antsibull-changelog release
   git switch -c release/0.1.0 && git add -A && git commit -m "Release 0.1.0"
   git push -u origin release/0.1.0  # and open the PR
   ```

3. After the PR is merged, tag the merge commit of the release PR, the one whose
   `changelogs/changelog.yaml` has the release, and push the tag:

   ```sh
   git switch main && git pull
   git log -1 --oneline                                # "Merge pull request #… release/0.1.0"
   git show HEAD:changelogs/changelog.yaml | grep -q "0.1.0:" && echo "changelog released"
   git tag -a v0.1.0 -m "dateo.testudo 0.1.0" HEAD && git push origin v0.1.0
   ```

   A tag on an earlier commit is refused by the workflow (no release in its changelog).
   Move it with `git push origin :refs/tags/v0.1.0 && git tag -d v0.1.0`, then tag again.

4. Watch the Release workflow. It fails without making a release when the tag, `galaxy.yml`
   and `changelogs/changelog.yaml` disagree, or when fragments are left unreleased.
5. Check the release on a clean machine: the checksum first, then the installed collection.

   ```sh
   mkdir /tmp/testudo-check && cd /tmp/testudo-check
   gh release download v0.1.0 --repo dateo/dateo.testudo
   sha256sum -c SHA256SUMS                             # dateo-testudo-0.1.0.tar.gz: OK
   python3 -m venv /tmp/testudo-check/venv && . /tmp/testudo-check/venv/bin/activate
   pip install ansible-core
   ansible-galaxy collection install -p /tmp/testudo-check/collections dateo-testudo-0.1.0.tar.gz
   ANSIBLE_COLLECTIONS_PATH=/tmp/testudo-check/collections ansible-doc dateo.testudo.filter_rule | head
   ANSIBLE_COLLECTIONS_PATH=/tmp/testudo-check/collections ansible-doc -t inventory dateo.testudo.testudo | head
   ```

   `gh release download` works while the repository is private. Once it is public, the
   release URLs work without a login too (README.md, Install).

If the workflow fails after the tag exists, fix the cause and re-run it; `gh release create`
refuses a release that exists already, so delete a half-made one first.

# Citations

1. `.github/workflows/release.yml`: the check that the tag, `galaxy.yml` and the changelog agree; the build, `SHA256SUMS`, the release notes and `gh release create`.
2. `scripts/release.sh`: sets the version in `galaxy.yml` and runs `antsibull-changelog release`.
3. `galaxy.yml`: the version and `build_ignore`.
4. `changelogs/config.yaml`: the changelog sections and the fragment directory.
