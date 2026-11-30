#!/usr/bin/env bash
# Write tests/integration/integration_config.yml, which ansible-test passes
# to every integration target, from the environment scripts/testenv.sh
# prints (TESTUDO_ENDPOINT, TESTUDO_TOKEN, TESTUDO_INSECURE):
#
#   scripts/testenv.sh up
#   eval "$(scripts/testenv.sh env)" && tests/integration/write-config.sh
#   ansible-test integration --venv
set -euo pipefail

: "${TESTUDO_ENDPOINT:?run: eval \"\$(scripts/testenv.sh env)\"}"
: "${TESTUDO_TOKEN:?run: eval \"\$(scripts/testenv.sh env)\"}"
validate=true
[[ ${TESTUDO_INSECURE:-0} == 1 ]] && validate=false

out=$(cd "$(dirname "$0")" && pwd)/integration_config.yml
umask 077
cat >"$out" <<YAML
---
testudo_endpoint: "${TESTUDO_ENDPOINT}"
testudo_token: "${TESTUDO_TOKEN}"
testudo_validate_certs: ${validate}
YAML
echo "wrote $out" >&2
