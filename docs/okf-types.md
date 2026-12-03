---
type: Reference
title: "Concept types"
description: "The OKF type values this bundle uses and what each is for."
tags: [docs, okf, conventions]
status: stable
timestamp: "2026-12-03T00:00:00Z"
generated: {by: docs-agent/1, at: "2026-12-03T00:00:00Z"}
---

# Concept types

Every page of this bundle (one Markdown file with YAML frontmatter;
[Open Knowledge Format v0.2](https://github.com/GoogleCloudPlatform/knowledge-catalog/blob/main/okf/SPEC.md))
has a `type` from this table. The names follow the type list of
[Testudo's documentation](https://github.com/dateo/testudo/blob/main/docs/okf-types.md).

| `type` | Purpose |
| --- | --- |
| `How-to` | The steps of one task |
| `Reference` | Material the other pages rely on, such as this list |

## Which frontmatter does a page need?

Every page has `type`, `title`, a one-sentence `description`, `tags`, `status`,
`timestamp` and `generated` (`by`, `at`). Pages derived from code also list `sources` and
end with a `# Citations` section. `index.md` lists the pages; only the root `index.md` has
frontmatter. `log.md` records changes under `## YYYY-MM-DD` headings, newest first.

`generated.by` names who wrote the page: `docs-agent/<n>` for an agent, `human:<id>` for a
person. Module documentation is not part of this bundle: it lives in each module's
`DOCUMENTATION` block and is read with `ansible-doc`.
