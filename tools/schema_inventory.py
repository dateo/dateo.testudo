#!/usr/bin/env python
# Copyright (c) dateo
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later

"""List every JSON-schema keyword and x- extension in api/openapi.json.

Dev tool (not shipped). Usage: tools/schema_inventory.py [Schema ...]
Counts keyword occurrences in components.schemas, at the schema level
(the object of a kind) and inside properties, with a few sample values.
"""
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
doc = json.loads((ROOT / "api" / "openapi.json").read_text())
schemas = doc["components"]["schemas"]
names = sys.argv[1:] or sorted(schemas)

where = collections.defaultdict(collections.Counter)
samples = collections.defaultdict(list)


def visit(node, level):
    if isinstance(node, list):
        for x in node:
            visit(x, level)
        return
    if not isinstance(node, dict):
        return
    for k, v in node.items():
        where[k][level] += 1
        if len(samples[k]) < 3 and not isinstance(v, (dict, list)) or k.startswith("x-") and len(samples[k]) < 3:
            s = json.dumps(v)[:90]
            if s not in samples[k]:
                samples[k].append(s)
        if k == "properties":
            for prop in v.values():
                visit(prop, "property")
        elif k in ("items", "additionalProperties", "not"):
            visit(v, "nested")
        elif k in ("oneOf", "anyOf", "allOf"):
            visit(v, "nested")


for n in names:
    visit(schemas[n], "schema")

for k in sorted(where, key=lambda k: (not k.startswith("x-"), k)):
    print("%-22s %-45s %s" % (k, dict(where[k]), " | ".join(samples[k])))
