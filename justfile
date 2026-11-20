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

# Lint and format Python source, tests, and collection plugins
lint:
    uv run ruff check --fix {{lint_paths}}
    uv run ruff format {{lint_paths}}

# Run static type checks with Astral ty
typecheck:
    uv run ty check {{typecheck_paths}}

# Run tests
test *ARGS:
    uv run pytest -v {{ARGS}} tests/

# Run tests with coverage report
coverage:
    uv run pytest --cov=restic_profile --cov-report=term-missing tests/

# Alias for the sibling collection recipe naming
unit-test: test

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

# Install the collection and the shared test-only collections for lint/Molecule
ansible-collection-install:
    mkdir -p .ansible/collections
    uv run ansible-galaxy collection install --force --collections-path .ansible/collections .
    uv run ansible-galaxy collection install -r tests/requirements.yml --collections-path .ansible/collections

# Install the runtime collections required by the playbooks
ansible-requirements-install:
    mkdir -p .ansible/collections
    uv run ansible-galaxy collection install -r requirements.yaml -p .ansible/collections

# Overlay a local sibling general checkout after the released dependencies
collections-install-local: ansible-collection-install
    uv run ansible-galaxy collection install --force --collections-path .ansible/collections \
        "${GENERAL_COLLECTION:-../ansible-collection-general}"

# Lint all Ansible content with ansible-lint (production profile)
ansible-lint: ansible-collection-install
    ANSIBLE_HOME="$PWD/.ansible" uv run ansible-lint

# Run every Molecule scenario (nested scenarios need the recursive glob)
molecule-test: ansible-collection-install
    ANSIBLE_HOME="$PWD/.ansible" MOLECULE_GLOB='extensions/molecule/**/molecule.yml' uv run molecule test --all

# Run one Molecule scenario, e.g. `just molecule-test-one restic_profile/basic`
molecule-test-one scenario: ansible-collection-install
    ANSIBLE_HOME="$PWD/.ansible" MOLECULE_GLOB='extensions/molecule/**/molecule.yml' uv run molecule test -s {{scenario}}

# Syntax-check every scenario's converge playbook
molecule-syntax: ansible-collection-install
    ANSIBLE_HOME="$PWD/.ansible" MOLECULE_GLOB='extensions/molecule/**/molecule.yml' uv run molecule syntax --all

# List the Molecule scenarios
molecule-list:
    MOLECULE_GLOB='extensions/molecule/**/molecule.yml' uv run molecule list

# Backwards-compatible alias for the old collection build recipe
ansible-collection-build: build-collection

# Remove build artifacts
clean:
    rm -rf .ansible/ .molecule/ .tox/ .cache/ .pytest_cache/ .ruff_cache/ dist/ site/ .coverage htmlcov/
    find . -type f -name "*.pyc" -not -path "./.venv/*" -delete
    find . -type d -name "__pycache__" -not -path "./.venv/*" -delete
