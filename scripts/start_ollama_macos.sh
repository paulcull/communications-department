#!/bin/sh
# OPTIONAL: the default knowledge library does not use Ollama.
set -eu
if [ "$(uname -s)" != "Darwin" ]; then
  echo "This launcher is for native macOS Ollama." >&2
  exit 1
fi
command -v ollama >/dev/null 2>&1 || { echo "Install Ollama from its official macOS distribution first." >&2; exit 1; }
export OLLAMA_HOST=127.0.0.1:11434
export OLLAMA_NO_CLOUD=1
export OLLAMA_NUM_PARALLEL=1
export OLLAMA_MAX_LOADED_MODELS=2
exec ollama serve
