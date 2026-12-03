# Copyright (c) dateo
# SPDX-License-Identifier: MPL-2.0
#
# Runtime image for scripts/testenv.sh: what Testudo's firewall stage needs
# to load nftables, and curl for the control socket. The Testudo binary is
# mounted in at run time, built from the commit in api/SOURCE.
#
# For kinds whose stages drive other daemons (Kea, Unbound, FRR, strongSwan,
# ...), build on Testudo's scripts/netns-image instead:
#   TESTENV_BASE_IMAGE=testudo-netns:12 scripts/testenv.sh up
ARG BASE=debian:12-slim
FROM ${BASE}
RUN apt-get update \
 && apt-get install -y --no-install-recommends nftables iproute2 ca-certificates curl procps \
 && rm -rf /var/lib/apt/lists/*
VOLUME /var/lib/testudo
EXPOSE 8443
