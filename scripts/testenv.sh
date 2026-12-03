#!/usr/bin/env bash
# Copyright (c) dateo
# SPDX-License-Identifier: MPL-2.0
#
# A Testudo for acceptance tests, in a container with its own network
# namespace: the firewall stage really loads nftables, but only there,
# never into the host's ruleset.
#
#   scripts/testenv.sh up     build Testudo at api/SOURCE, start a fresh
#                             instance, create an API token
#   scripts/testenv.sh env    print the export lines for the tests
#   scripts/testenv.sh logs   print Testudo's log
#   scripts/testenv.sh down   remove the instance
#
#   eval "$(scripts/testenv.sh env)" && make testacc
#
# `up` always starts from an empty model: it removes a running instance
# first. That is the reset between test runs.
#
# Testudo's source (the commit in api/SOURCE) comes from, in this order:
#   TESTUDO_SRC         a local clone that has the commit
#   TESTUDO_REPO_TOKEN  a GitHub token that may read dateo/testudo (CI)
#   TESTUDO_REPO        a git URL (default https://github.com/dateo/testudo;
#                       git@github.com:dateo/testudo.git while it is private)
#
# Other settings:
#   TESTENV_PORT        host port for the API on 127.0.0.1 (default 18443)
#   TESTENV_NAME        container name (default testudo-testenv)
#   TESTENV_BASE_IMAGE  base of the runtime image (default debian:12-slim)
#   TESTENV_DIR         working directory (default .testenv)
#   DOCKER              container CLI (default docker; podman works too)
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
dir=${TESTENV_DIR:-$root/.testenv}
name=${TESTENV_NAME:-testudo-testenv}
port=${TESTENV_PORT:-18443}
base=${TESTENV_BASE_IMAGE:-debian:12-slim}
docker=${DOCKER:-docker}
image="testudo-testenv-runtime:$(echo "$base" | tr -c 'a-zA-Z0-9.\n' '-')"
storage=/var/lib/testudo

log() { echo "testenv: $*" >&2; }
die() { log "$*"; exit 1; }

commit() {
	sed -n 's/^commit: //p' "$root/api/SOURCE"
}

# build_testudo prints the path of a testudo binary built from the commit
# in api/SOURCE, building it once per commit.
build_testudo() {
	local c bin src
	c=$(commit)
	[[ -n "$c" ]] || die "api/SOURCE has no commit; run scripts/sync-schema.sh first"
	bin="$dir/testudo-$c"
	if [[ -x "$bin" ]]; then
		echo "$bin"
		return
	fi
	mkdir -p "$dir"
	src=$(mktemp -d "$dir/src.XXXXXX")
	# shellcheck disable=SC2064
	trap "rm -rf '$src'" RETURN
	if [[ -n "${TESTUDO_SRC:-}" ]]; then
		log "taking testudo $c from $TESTUDO_SRC"
		git -C "$TESTUDO_SRC" archive "$c" | tar -x -C "$src"
	else
		local url=${TESTUDO_REPO:-https://github.com/dateo/testudo}
		if [[ -n "${TESTUDO_REPO_TOKEN:-}" ]]; then
			url="https://x-access-token:${TESTUDO_REPO_TOKEN}@github.com/dateo/testudo"
		fi
		log "fetching testudo $c"
		git -C "$src" init -q
		git -C "$src" fetch -q --depth 1 "$url" "$c"
		git -C "$src" -c advice.detachedHead=false checkout -q FETCH_HEAD
		rm -rf "$src/.git"
	fi
	log "building testudo $c"
	(cd "$src" && CGO_ENABLED=0 GOFLAGS=-buildvcs=false go build -trimpath \
		-ldflags "-s -w" -o "$bin.tmp" ./cmd/testudo)
	mv "$bin.tmp" "$bin"
	echo "$bin"
}

runtime_image() {
	if ! "$docker" image inspect "$image" >/dev/null 2>&1; then
		log "building runtime image $image"
		"$docker" build -q --build-arg "BASE=$base" -t "$image" "$root/scripts/testenv" >/dev/null
	fi
}

down() {
	"$docker" rm -f "$name" >/dev/null 2>&1 || true
	rm -f "$dir/env"
}

# wait_ready waits until the API answers.
wait_ready() {
	local _
	for _ in $(seq 1 120); do
		if curl -fsk -o /dev/null "https://127.0.0.1:$port/readyz"; then
			return
		fi
		if ! "$docker" inspect -f '{{.State.Running}}' "$name" 2>/dev/null | grep -q true; then
			"$docker" logs "$name" >&2 || true
			die "testudo stopped while starting"
		fi
		sleep 1
	done
	"$docker" logs "$name" >&2 || true
	die "testudo did not become ready within 120 s"
}

# create_token makes an API token over the control socket, which acts as
# the host's administrator: no password, no log scraping.
create_token() {
	local out token
	out=$("$docker" exec "$name" curl -fsS --unix-socket "$storage/control.sock" \
		-H 'Content-Type: application/json' \
		-d '{"name":"terraform-acc","permissions":["*:write"]}' \
		http://testudo/api/v1/tokens) || die "creating the API token failed"
	token=$(printf '%s' "$out" | sed -n 's/.*"token":"\([^"]*\)".*/\1/p')
	[[ -n "$token" ]] || die "no token in the answer: $out"
	echo "$token"
}

up() {
	command -v "$docker" >/dev/null || die "$docker not found: the test target runs in a container"
	command -v go >/dev/null || die "go not found: testudo is built from source"
	local bin token
	bin=$(build_testudo)
	runtime_image
	down
	log "starting $name on 127.0.0.1:$port (testudo $(commit | cut -c1-12))"
	# No --network host: the container has its own network namespace, so
	# the nftables Testudo loads stay there.
	"$docker" run -d --name "$name" \
		--cap-add NET_ADMIN --cap-add NET_RAW \
		-p "127.0.0.1:$port:8443" \
		-v "$bin:/usr/local/bin/testudo:ro" \
		"$image" \
		testudo web --listen 0.0.0.0:8443 --tls-auto \
		--storage "$storage" --db "$storage/testudo.db" \
		--allow-netops-write --default-data none >/dev/null
	wait_ready
	token=$(create_token)
	mkdir -p "$dir"
	umask 077
	cat >"$dir/env" <<EOF
export TESTUDO_ENDPOINT=https://127.0.0.1:$port
export TESTUDO_TOKEN=$token
export TESTUDO_INSECURE=1
EOF
	log "ready; run: eval \"\$(scripts/testenv.sh env)\""
}

case "${1:-}" in
up) up ;;
down) down ;;
env)
	[[ -f "$dir/env" ]] || die "not running; run scripts/testenv.sh up"
	cat "$dir/env"
	;;
logs) "$docker" logs "$name" ;;
*) die "usage: scripts/testenv.sh up|down|env|logs" ;;
esac
