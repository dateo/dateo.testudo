#!/usr/bin/env bash
# Copyright (c) dateo
# SPDX-License-Identifier: MPL-2.0
#
# Copy Testudo's OpenAPI document at a git ref into api/openapi.json and
# record the ref in api/SOURCE.
#
# Copied from dateo/terraform-provider-testudo scripts/sync-schema.sh
# (branch feat/generator, 75acec8); keep both in step.
#
#   scripts/sync-schema.sh <ref>
#
# The ref is a tag, branch or commit of dateo/testudo. The script reads it
# from the clone in $TESTUDO_SRC when that is set, and otherwise from a
# temporary clone of $TESTUDO_REPO (default https://github.com/dateo/testudo;
# use TESTUDO_REPO=git@github.com:dateo/testudo.git while that repo is private).
set -euo pipefail

ref=${1:?usage: scripts/sync-schema.sh <ref>}
repo_url=${TESTUDO_REPO:-https://github.com/dateo/testudo}
schema_path=internal/model/schema/openapi.json
root=$(cd "$(dirname "$0")/.." && pwd)

if [[ -n "${TESTUDO_SRC:-}" ]]; then
	src=$TESTUDO_SRC
else
	src=$(mktemp -d)
	trap 'rm -rf "$src"' EXIT
	git clone --quiet --filter=blob:none --no-checkout "$repo_url" "$src"
fi

commit=$(git -C "$src" rev-parse --verify --quiet "${ref}^{commit}") ||
	{ echo "sync-schema: unknown ref '$ref' in $src" >&2; exit 1; }

git -C "$src" show "${commit}:${schema_path}" >"$root/api/openapi.json.tmp"
# Fail on anything that is not JSON rather than vendoring it.
python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$root/api/openapi.json.tmp"
mv "$root/api/openapi.json.tmp" "$root/api/openapi.json"

cat >"$root/api/SOURCE" <<SRC
repository: dateo/testudo
ref: ${ref}
commit: ${commit}
path: ${schema_path}
SRC

echo "api/openapi.json <- dateo/testudo ${ref} (${commit})"
