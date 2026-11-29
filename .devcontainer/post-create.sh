#!/usr/bin/env bash
set -euo pipefail

# --- order-agent-adk (TypeScript) ---
# node_modules is a named volume (see docker-compose.yml), created root-owned.
sudo chown "$(id -u):$(id -g)" order-agent-adk/node_modules

# The npm cache lives in .devcache (see docker-compose.yml), so this is fast after the first create.
(cd order-agent-adk && npm ci)

# --- order-agent-langchain (Python) ---
(cd order-agent-langchain && uv sync)
