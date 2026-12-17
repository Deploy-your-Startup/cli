#!/bin/bash

# Fail on the first failing command. Without this the script returns the exit
# code of the *last* line only, so a failing `ruff check` would be masked by a
# passing `ty check` and CI would go green on a lint error.
set -e

if [ "$1" == "setup_local" ]; then
  echo "Installing development dependencies..."
  echo "Installing uv..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  # No global ruff install: `./make.sh format` / `lint` run the version pinned
  # in pyproject.toml, so everyone lints against the same rule set.
  echo "Installing deploy-your-startup-cli..."
  uv tool install --reinstall deploy-your-startup-cli --from .
  echo "Setup complete!"
fi

if [ "$1" == "format" ]; then
  echo "Formatting code and running ruff checks..."
  # `uv run --extra dev` uses the ruff pinned in pyproject.toml. `uvx ruff`
  # would silently fetch the newest release, whose default rule set differs.
  uv run --extra dev ruff format
  uv run --extra dev ruff check --fix
fi

if [ "$1" == "lint" ]; then
  echo "Checking formatting and lint (no changes) — same as CI..."
  uv run --extra dev ruff format --check
  uv run --extra dev ruff check
  uv run --extra dev ty check
fi

if [ "$1" == "test" ]; then
  echo "Running tests..."
  shift
  uv run --extra dev pytest -n auto --maxschedchunk=1 --durations=20 "$@"
fi

if [ "$1" == "test_vault" ]; then
  echo "Running Vault integration tests and the real template matrix..."
  uv run --extra dev pytest -n auto --maxschedchunk=1 --durations=10 \
    tests/vault_features \
    tests/test_vault_process_integration.py \
    tests/test_secret_input_integration.py \
    tests/test_vault_templates_integration.py \
    tests/test_vault_distribution_integration.py \
    tests/test_vault_guard.py \
    tests/test_vault_handoff_integration.py \
    tests/test_vault_output_masking_integration.py \
    tests/test_one_password_integration.py \
    tests/test_ci_vault_integration.py \
    tests/test_cli_safety_integration.py
fi

# Behavioral evaluations of coding agents. They spend model usage, so nothing else
# calls them. Everything after the suite name goes to `promptfoo eval`.
if [ "$1" == "eval" ] || [ "$1" == "eval_controls" ]; then
  config=promptfooconfig.yaml
  selection=()
  if [ "$1" == "eval_controls" ]; then
    config=judge-controls.yaml
  elif [[ " $* " != *" --filter-providers "* ]]; then
    selection=(--filter-providers '-shipped$')
  fi
  suite="${2:?Usage: ./make.sh $1 <suite> [promptfoo options]}"
  shift 2
  [ -x evals/node_modules/.bin/promptfoo ] || npm --prefix evals ci --no-audit --no-fund
  EVAL_WORK="$(mktemp -d "${TMPDIR:-/tmp}/startup-evals.XXXXXX")"
  trap 'rm -rf "$EVAL_WORK"' EXIT
  export EVAL_WORK EVAL_JUDGE="${EVAL_JUDGE:-codex}"
  export PROMPTFOO_DISABLE_TELEMETRY=1 PROMPTFOO_DISABLE_UPDATE=1
  export PROMPTFOO_DISABLE_REMOTE_GENERATION=true
  uv run --extra dev evals/node_modules/.bin/promptfoo eval --no-cache --no-table \
    --config "evals/suites/$suite/$config" ${selection[@]+"${selection[@]}"} "$@"
fi

if [ "$1" == "eval_view" ]; then
  PROMPTFOO_DISABLE_TELEMETRY=1 PROMPTFOO_DISABLE_UPDATE=1 \
    evals/node_modules/.bin/promptfoo view
fi

if [ "$1" == "install_tool" ]; then
  echo "Installing deploy-your-startup-cli as a global tool..."
  uv tool install --reinstall deploy-your-startup-cli --from .
fi

if [ "$1" == "dev_install" ]; then
  echo "Installing in development mode..."
  uv pip install -e .
fi

if [ "$1" == "clean" ]; then
  echo "Cleaning build artifacts..."
  rm -rf build/ dist/ *.egg-info
  find . -type d -name __pycache__ -exec rm -rf {} +
  echo "Clean complete!"
fi

if [ "$1" == "help" ] || [ -z "$1" ]; then
  echo "Available commands:"
  echo "  setup_local   - Install uv and deploy-your-startup-cli"
  echo "  format        - Format code and run ruff checks"
  echo "  lint          - Check formatting, lint and types without changing files"
  echo "  test          - Run pytest tests"
  echo "  test_vault    - Run Vault integration tests against real templates"
  echo "  eval          - Evaluate agent behavior: eval <suite> [promptfoo options] (model usage)"
  echo "  eval_controls - Check a suite's judge against known replies (model usage)"
  echo "  eval_view     - Open saved evaluations in Promptfoo"
  echo "  install_tool  - Install CLI as a global tool"
  echo "  dev_install   - Install in development mode"
  echo "  clean         - Remove build artifacts"
  echo "  help          - Show this help message"
fi