# dateo.testudo

Ansible collection that manages the Testudo configuration model through its API.

> Status: pre-release (0.x). Modules land with the sub-issues of
> [#1](https://github.com/dateo/dateo.testudo/issues/1).

## Requirements

- ansible-core 2.16 or newer
- Python 3.9 or newer on the host that runs the modules (usually `localhost`)

## Install

dateo.testudo is not on Ansible Galaxy; each release is a GitHub release with the
collection tarball. Install a release:

```sh
ansible-galaxy collection install \
  https://github.com/dateo/dateo.testudo/releases/download/v0.1.0/dateo-testudo-0.1.0.tar.gz
```

Every release after v0.1.0 also has a `SHA256SUMS` file. To check the tarball before
you install it, download both and compare:

```sh
v=X.Y.Z                          # the release to install
curl -fsSLO https://github.com/dateo/dateo.testudo/releases/download/v$v/dateo-testudo-$v.tar.gz
curl -fsSLO https://github.com/dateo/dateo.testudo/releases/download/v$v/SHA256SUMS
sha256sum -c SHA256SUMS          # dateo-testudo-X.Y.Z.tar.gz: OK
ansible-galaxy collection install dateo-testudo-$v.tar.gz
```

While the repository is private, download both files with
`gh release download v$v --repo dateo/dateo.testudo` instead.

You can also install a tag straight from Git (this works while the repository is
private too, with your Git credentials):

```sh
ansible-galaxy collection install git+https://github.com/dateo/dateo.testudo.git,v0.1.0
```

In `requirements.yml`:

```yaml
collections:
  - name: https://github.com/dateo/dateo.testudo.git
    type: git
    version: v0.1.0
```

From a checkout:

```sh
ansible-galaxy collection build
ansible-galaxy collection install dateo-testudo-*.tar.gz
```

## Quick start

Every module talks to the API directly, so run it against `localhost`:

```yaml
- name: Configure Testudo
  hosts: localhost
  gather_facts: false
  module_defaults:
    group/dateo.testudo.testudo:
      endpoint: https://testudo.example.net:8443
      token: "{{ lookup('env', 'TESTUDO_TOKEN') }}"
  tasks:
    - name: Ensure a zone exists
      dateo.testudo.zone:
        name: dmz
        state: present
```

Writes are applied and confirmed one by one by default. To apply several
changes as one transaction, open a change set with `dateo.testudo.changeset`,
pass `changeset: "{{ cs.id }}"` to each module, and finish with
`dateo.testudo.apply`. Every module supports check mode and `--diff`.

The modules shown above arrive in later releases; see the
[changelog](CHANGELOG.rst) for what each version contains.

## Inventory

`dateo.testudo.testudo` is also an inventory plugin. It reads Testudo's hosts
and the devices it discovered, and groups them by site, zone, host group,
label and tag. Put this in a file whose name ends in `testudo.yml`:

```yaml
plugin: dateo.testudo.testudo
endpoint: https://testudo.example.net:8443
keyed_groups:
  - key: testudo_labels.env | default('none')
    prefix: env
```

and give the token through `TESTUDO_TOKEN`:

```sh
TESTUDO_TOKEN=... ansible-inventory -i inventory.testudo.yml --graph
```

## Documentation

- [Documentation index](docs/index.md): what is documented and where.
- [How do I release dateo.testudo?](docs/releasing.md): releases, the changelog and `SHA256SUMS`.
- Module and plugin documentation: `ansible-doc dateo.testudo.<module>` after installing.
- [CHANGELOG.rst](CHANGELOG.rst): what each version contains.

## Codebases

dateo.testudo builds on these codebases:

- [dateo/testudo](https://github.com/dateo/testudo): Testudo, whose API the collection
  manages. `api/openapi.json` is a copy of its OpenAPI document at the commit in
  `api/SOURCE`; the generated modules come from it.
- [dateo/terraform-provider-testudo](https://github.com/dateo/terraform-provider-testudo):
  the Terraform provider for Testudo. `scripts/testenv.sh`, `scripts/testenv/Dockerfile`
  and `scripts/sync-schema.sh` are copied from it (`scripts/testenv/SOURCE`).

The copied files stay under MPL-2.0; [NOTICE](NOTICE) lists them. None of them is part of
the built collection.

## Development

```sh
# collection must live at ansible_collections/dateo/testudo for ansible-test
ansible-test sanity --docker
ansible-test units --docker
ansible-lint
```

`scripts/ci-local.sh` runs the CI jobs locally without Docker (matrix read from
`.github/workflows/ci.yml`; needs `uv` or `python3 -m venv`; state in `.ci/`):

```sh
scripts/ci-local.sh                       # all jobs
VERSIONS="2.16 2.22" scripts/ci-local.sh sanity units
```

The integration tests need a real Testudo and run on the lab machine, not in GitHub
Actions. `scripts/testenv.sh` builds Testudo from a checkout (`TESTUDO_SRC`) and runs it
in a container:

```sh
TESTUDO_SRC=~/src/github.com/dateo/testudo scripts/testenv.sh up
eval "$(scripts/testenv.sh env)" && tests/integration/write-config.sh
scripts/ci-local.sh integration
scripts/testenv.sh down && rm -f tests/integration/integration_config.yml
```

Most modules are generated from Testudo's OpenAPI document. Never edit them by hand:

```sh
scripts/sync-schema.sh <ref>   # vendor api/openapi.json from dateo/testudo at <ref>
tools/generate.py              # rewrite the modules of the kinds in tools/kinds.yaml
pytest tools/tests             # golden-file tests of the generator
```

CI fails when `tools/generate.py --check` finds a difference.

Every pull request that changes code needs a fragment in
`changelogs/fragments/` (see
[antsibull-changelog](https://github.com/ansible-community/antsibull-changelog/blob/main/docs/changelogs.rst)).
Changes that only touch docs or CI don't need one.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md) to report a bug or propose a change. Report security
problems privately, as described in [SECURITY.md](SECURITY.md).

## License

GPL-3.0-or-later, see [COPYING](COPYING).
