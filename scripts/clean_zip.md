# Packaging a Clean Source Archive (`clean_zip`)

Exclude build artifacts, dependencies, local caches, secrets, databases, and trained binary models when creating a distribution ZIP.

## Excluded Paths & Patterns
- `.env`, `backend/.env`, `frontend/.env`
- `*.db`
- `.venv/`, `backend/.venv/`
- `node_modules/`, `frontend/node_modules/`
- `dist/`, `frontend/dist/`
- `__pycache__/`, `*.pyc`, `*.pyo`
- `.coverage`, `htmlcov/`, `.pytest_cache/`, `.ruff_cache/`
- `backend/models_store/*.joblib`
- `playwright-report/`, `test-results/`, `blob-report/`

---

## Option A: Using Git (Recommended)
`git archive` respects `.gitignore` and packages only tracked source files:

```bash
git archive --format=zip --output=../finshield-ai-clean.zip HEAD
```

## Option B: PowerShell (Windows)
Stage files into a temporary folder excluding ignored directories/extensions, then compress:

```powershell
$src = "C:\Finsheild Ai"
$stage = Join-Path $env:TEMP "finshield-clean-stage"
$outZip = Join-Path $env:TEMP "finshield-ai-clean.zip"

Remove-Item $stage, $outZip -Recurse -Force -ErrorAction SilentlyContinue
robocopy $src $stage /E `
  /XD .git .venv node_modules dist __pycache__ .pytest_cache .ruff_cache htmlcov playwright-report test-results blob-report `
  /XF .env *.db *.pyc *.pyo .coverage *.tsbuildinfo *.joblib
Compress-Archive -Path "$stage\*" -DestinationPath $outZip -Force
Remove-Item $stage -Recurse -Force
Write-Output "Created clean archive at $outZip"
```

## Option C: macOS / Linux (`zip`)
```bash
zip -r ../finshield-ai-clean.zip . \
  -x "*.git*" "*.env" "backend/.env" "frontend/.env" "*.db" \
     "*/.venv/*" ".venv/*" "*/node_modules/*" "node_modules/*" \
     "*/dist/*" "dist/*" "*/__pycache__/*" "__pycache__/*" \
     "*.pyc" "*.pyo" ".coverage" "*/.coverage" "htmlcov/*" \
     ".pytest_cache/*" "*/.pytest_cache/*" ".ruff_cache/*" "*/.ruff_cache/*" \
     "backend/models_store/*.joblib" "playwright-report/*" "test-results/*"
```
