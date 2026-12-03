# Security policy

## Reporting a vulnerability

Please report security problems **privately** through GitHub's security
advisories, not in an issue, pull request or discussion:

**<https://github.com/dateo/dateo.testudo/security/advisories/new>**
(the repository's *Security* tab → *Report a vulnerability*)

If you cannot use GitHub, e-mail **<info+security@dateo.io>** instead.

Only the maintainers see the report. While the repository is private, the
form may not be available yet; then ask the maintainer
([noahzmr](https://github.com/noahzmr)) for a private channel first and send
no details in public.

Please include:

- the collection version (`ansible-galaxy collection list dateo.testudo`),
  the ansible-core version (`ansible --version`) and the Testudo version;
- the module or the inventory plugin, and the task or inventory file;
- what an attacker can do, and what they need for it (access to the
  playbook, the inventory, the controller, the network to Testudo);
- the steps or a proof of concept, and anything you know about a fix.

## Security contacts

| Who | Role | Contact |
|---|---|---|
| dateo security | security contact | <info+security@dateo.io>, or a GitHub security advisory (above) |

## What happens next

The maintainer aims to acknowledge a report within 7 days, agrees on a
disclosure date with you, fixes the problem in a patch release and
publishes the advisory with it (GitHub can assign a CVE). You are credited
in the advisory unless you prefer not to be.

## Supported versions

| Version | Security fixes |
|---|---|
| the latest 0.x release | yes |
| older releases | no, update to the latest release |

## Scope

The collection holds a Testudo API token and changes a firewall's
configuration, so these matter most:

- the API token and other secrets (`token`, passwords and keys in module
  options): they must never reach task output, `--diff`, logs, facts or
  inventory variables;
- TLS to the Testudo API: certificates are checked unless
  `validate_certs: false` is set;
- anything that makes a module change more, or something else, than the
  task asks for, including in check mode;
- the inventory plugin: data from Testudo must not run code or templates
  on the controller;
- the release tarball and its `SHA256SUMS`.

Problems in Testudo itself belong to
[dateo/testudo](https://github.com/dateo/testudo); problems in Ansible to
the Ansible project. Tell us too if the collection uses them unsafely.
