# Contributing to dateo.testudo

Thank you for helping. Bug reports, fixes, modules for new kinds and
documentation are all welcome.

## Reporting a bug

Open an issue with the **Bug report** template
(<https://github.com/dateo/dateo.testudo/issues/new?template=bug_report.yml>).
It asks for what makes a report useful:

- the collection version (`ansible-galaxy collection list dateo.testudo`),
  `ansible --version` and the Testudo version;
- the module or the inventory plugin, and the task or inventory file
  (without the token);
- what happened and what you expected; the output with `-vvv`.

Security problems are not reported in issues: see
[SECURITY.md](SECURITY.md). They go to a private GitHub security advisory.

## Proposing a change

1. For anything larger than a fix, open an issue first and describe the
   problem and the approach; that saves work on both sides.
2. Work on a branch. `main` only changes through pull requests.
3. Build and test as described in the README,
   [Development](README.md#development): `ansible-test sanity`,
   `ansible-test units` and `ansible-lint` must pass, or
   `scripts/ci-local.sh` without Docker. New behaviour comes with unit
   tests, and with an integration target when it talks to Testudo.
4. Modules generated from Testudo's OpenAPI document are never edited by
   hand: change `tools/generate.py` or `tools/kinds.yaml`, run
   `tools/generate.py` and `pytest tools/tests`. CI fails when
   `tools/generate.py --check` finds a difference.
5. Add a changelog fragment in `changelogs/fragments/` when the change
   touches code (see the README); changes to docs or CI only need none.
   Update the documentation the change affects (`README.md`, `docs/`).
6. Open a pull request against `main`. CI must pass; the maintainer
   reviews every pull request before it is merged.

## Rules for changes

- **Commit messages**: a short subject in the conventional form
  (`feat:`, `fix:`, `docs:`, `ci:`, `chore:` …), then why and how in plain
  sentences.
- **Secrets**: never in the repository, in examples or in test output.
  Options that carry secrets are `no_log`.
- **Copied files**: `api/openapi.json`, `scripts/testenv.sh`,
  `scripts/testenv/Dockerfile` and `scripts/sync-schema.sh` come from
  other dateo projects under MPL-2.0 ([NOTICE](NOTICE)). Change them at
  their origin and copy them again; record the commit in the `SOURCE` file
  next to them.
- **License**: dateo.testudo is licensed under the GNU General Public
  License v3.0 or later ([COPYING](COPYING)). By contributing you agree
  that your contribution is licensed under it. New source files start
  with the header the other files carry:

  ```text
  # Copyright (c) dateo
  # GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
  # SPDX-License-Identifier: GPL-3.0-or-later
  ```
