# Releasing dateo.testudo

A release is a tag `v<version>` on `main`. The changelog is released in a PR before the tag,
so that the tag contains it; `.github/workflows/release.yml` then checks that the tag,
`galaxy.yml` and the changelog agree, builds the collection, publishes it to Ansible Galaxy
and makes a GitHub release with the tarball and the release notes.

## Once: what an owner of the dateo organisation sets up

1. **Make the repository public** (Galaxy links to it, and the docs point to it).
   GitHub → `dateo/dateo.testudo` → Settings → General → Danger Zone →
   Change repository visibility → Public.

2. **The Galaxy namespace `dateo`.** Sign in at <https://galaxy.ansible.com> with
   "Log in with GitHub", as an owner of the `dateo` organisation, and allow the Galaxy
   app access to the organisation when GitHub asks. Then look under
   Collections → Namespaces → My namespaces for `dateo`. If it is not there, request it
   as the Galaxy documentation describes for organisation namespaces; the request is
   checked against the GitHub organisation.

3. **The API key.** On galaxy.ansible.com: Collections → API token → Load token.
   Copy it; it is shown once, and loading a new one invalidates the old.

4. **The repository secret `GALAXY_API_KEY`.** Either GitHub → `dateo/dateo.testudo` →
   Settings → Secrets and variables → Actions → New repository secret, name
   `GALAXY_API_KEY`, value the key; or

   ```sh
   gh secret set GALAXY_API_KEY --repo dateo/dateo.testudo   # asks for the value
   ```

## Each release

1. Everything for the release is merged into `main`, and CI is green there.
2. Release the changelog in a branch of its own:

   ```sh
   git switch main && git pull
   scripts/release.sh 0.1.0          # sets galaxy.yml, runs antsibull-changelog release
   git switch -c release/0.1.0 && git add -A && git commit -m "Release 0.1.0"
   git push -u origin release/0.1.0  # and open the PR
   ```

3. After the PR is merged, tag the merge commit and push the tag:

   ```sh
   git switch main && git pull
   git tag -a v0.1.0 -m "dateo.testudo 0.1.0" && git push origin v0.1.0
   ```

4. Watch the Release workflow. It fails without publishing anything when the tag,
   `galaxy.yml` and `changelogs/changelog.yaml` disagree, when fragments are left
   unreleased, or when `GALAXY_API_KEY` is not set.
5. Check the release on a clean machine:

   ```sh
   python3 -m venv /tmp/testudo-check && . /tmp/testudo-check/bin/activate
   pip install ansible-core
   ansible-galaxy collection install dateo.testudo:==0.1.0 -p /tmp/testudo-check/collections
   ANSIBLE_COLLECTIONS_PATH=/tmp/testudo-check/collections ansible-doc dateo.testudo.filter_rule | head
   ANSIBLE_COLLECTIONS_PATH=/tmp/testudo-check/collections ansible-doc -t inventory dateo.testudo.testudo | head
   ```

If publishing fails after the GitHub tag exists (Galaxy down, a wrong key), fix the cause and
re-run the failed workflow; Galaxy refuses the same version twice, so a version that did reach
Galaxy is never published again — release the next patch version instead.
