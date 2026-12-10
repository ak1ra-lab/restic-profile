# Show available recipes
default:
    @just --list --unsorted

# Run all available recipes
all: lint typecheck test ansible-lint docs-build

# Python source paths ruff and ty operate on (project-specific).
lint_paths := "src/ tests/ plugins/"
typecheck_paths := "src/ plugins/"

# Sync development dependencies (may update uv.lock if pyproject.toml changed)
sync *ARGS:
    uv sync {{ARGS}} --group dev

# Format and auto-fix Python source, tests, and collection plugins
fmt:
    uv run ruff check --fix {{lint_paths}}
    uv run ruff format {{lint_paths}}

# Lint and check formatting of Python source, tests, and collection plugins
lint:
    uv run ruff check {{lint_paths}}
    uv run ruff format --check {{lint_paths}}

# Run static type checks with Astral ty
typecheck:
    uv run ty check {{typecheck_paths}}

# Run tests
test *ARGS:
    uv run pytest -v {{ARGS}} tests/

# Run tests with coverage report
coverage:
    uv run pytest --cov=restic_profile --cov-report=term-missing tests/

# Build the Python distribution into dist/python
build-python:
    uv build --out-dir dist/python

# Build the Galaxy artifact into dist/collection
build-collection:
    uv run --group dev ansible-galaxy collection build --force --output-path dist/collection .

# Build both release artifacts
build: build-python build-collection

# Run galaxy-importer on the newest collection artifact
galaxy-import: build-collection
    uv run --group dev python -m galaxy_importer.main "$(ls -t dist/collection/*.tar.gz | head -n 1)" --print-result

# Serve documentation locally
docs-serve:
    uv run mkdocs serve

# Build documentation
docs-build:
    NO_MKDOCS_2_WARNING=1 uv run mkdocs build --strict

# Install the released collection and its Galaxy dependencies (consumer check)
collections-install:
    mkdir -p .ansible/collections
    uv run ansible-galaxy collection install --force --collections-path .ansible/collections \
        ak1ra_lab.restic_profile

# Install the working tree, test collections, and sibling general checkout
collections-install-local:
    mkdir -p .ansible/collections
    uv run ansible-galaxy collection install --force --collections-path .ansible/collections .
    uv run ansible-galaxy collection install -r tests/requirements.yml --collections-path .ansible/collections
    GENERAL="${GENERAL_COLLECTION:-../ansible-collection-general}"; \
        if [ -d "$GENERAL" ]; then \
            uv run ansible-galaxy collection install --force --collections-path .ansible/collections "$GENERAL"; \
        else \
            echo "local general checkout not found at $GENERAL; using the Galaxy release" >&2; \
        fi

# Lint Ansible content with ansible-lint (ansible-compat installs deps)
ansible-lint: collections-install-local
    ANSIBLE_HOME="$PWD/.ansible" uv run ansible-lint

# Run every Molecule scenario. Scenarios are flat and each one owns its
# containers; controller-only setup is handled by the dependency action.
molecule-test: collections-install-local
    ANSIBLE_HOME="$PWD/.ansible" uv run molecule test --all

# Run one Molecule scenario by name, e.g. `just molecule-test-one restic_profile_basic`
molecule-test-one scenario: collections-install-local
    ANSIBLE_HOME="$PWD/.ansible" uv run molecule test -s {{scenario}}

# Syntax-check every scenario's converge playbook
molecule-syntax: collections-install-local
    ANSIBLE_HOME="$PWD/.ansible" uv run molecule syntax --all

# List the Molecule scenarios
molecule-list:
    ANSIBLE_HOME="$PWD/.ansible" uv run molecule list

# Scan master and dev git history for leaked secrets with trufflehog
# (skips private inventory branches such as host_vars/*)
secret-scan *ARGS:
    @command -v trufflehog >/dev/null 2>&1 || { echo "trufflehog not found in PATH" >&2; exit 1; }
    status=0; scanned=0; \
    for branch in master dev; do \
        if git show-ref --verify --quiet "refs/heads/$branch"; then \
            scanned=$((scanned + 1)); \
            echo "==> Scanning branch: $branch"; \
            trufflehog git --no-update --no-verification --fail --branch="$branch" {{ARGS}} file://. || status=$?; \
        fi; \
    done; \
    if [ "$scanned" -eq 0 ]; then echo "Neither master nor dev branch exists" >&2; exit 1; fi; \
    exit "$status"

# Remove build artifacts
clean:
    rm -rf .ansible/ .molecule/ .tox/ .cache/ .pytest_cache/ .ruff_cache/ dist/ site/ .coverage htmlcov/
    find . -type f -name "*.pyc" -not -path "./.venv/*" -delete
    find . -type d -name "__pycache__" -not -path "./.venv/*" -delete
