# Backend Documentation

## Backend setup
1. Install `uv` (if not installed):
   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```
2. Sync environment and dependencies (inside `backend/`):
   ```bash
   cd backend && uv sync
   ```

## IDE Configuration
- **PyCharm**:
  1. `Settings` -> `Project` -> `Python Interpreter` -> `Add Local Interpreter` -> `Select existing` -> `backend/.venv/bin/python`.
  2. Right-click `backend/` folder -> `Mark Directory as` -> `Sources Root`.
- **VS Code**:
  1. Install the **Python** extension (`ms-python.python`).
  2. `Ctrl+Shift+P` -> `Python: Select Interpreter` -> `./backend/.venv/bin/python` (imports resolve automatically via `[tool.pyright]` in `pyproject.toml`).

## Creating a Backend Module (`apps/<module>`)
Do not run `manage.py startapp` unless the module needs database models and migrations, to avoid generating unused boilerplate (`views.py`, `admin.py`, `models.py`, `migrations/`).
1. Create the module files inside `backend/apps/<module>/`:
   - `apps/<module>/__init__.py` (empty package marker)
   - `apps/<module>/apps.py` (`AppConfig` with `name = "apps.<module>"`)
   - `apps/<module>/api.py` (Django Ninja `Router`)
2. Register `"apps.<module>"` in `INSTALLED_APPS` inside `config/settings.py`.
3. Import the module's `router` and mount it with `api.add_router("<prefix>", <module>_router)` inside `config/urls.py`.


## Running the Server
- **Local** (inside `backend/`):
  ```bash
  uv run python manage.py migrate
  uv run python manage.py runserver
  ```
- **Docker** (from repository root):
  ```bash
  docker compose up --build
  ```
- **Lint & Format** (inside `backend/`):
  ```bash
  uv run ruff check --fix . && uv run ruff format .
  ```
