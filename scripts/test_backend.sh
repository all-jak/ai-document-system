#!/usr/bin/env bash
# Run the backend checks side by side and report each one.
#   scripts/test_backend.sh              everything that needs no services
#   scripts/test_backend.sh unit ocr     only the named parts
#   scripts/test_backend.sh all          including PostgreSQL and Redis
# With COVERAGE=1, each part leaves what it ran through in backend/.coverage.<part>.
# "coverage combine" and "coverage report" in backend/ then show it for all parts together.
set -u
cd "$(dirname "$0")/../backend" || exit 1
bin=.venv/bin
[ -d "$bin" ] || bin=.venv/Scripts
logs=$(mktemp -d)
quick=(lint types unit ocr-read ocr-turn extract)
services=(accounts storage)
workflow=(process search review)
api=(api-access api-documents api-records)
processing=(tests/workflow/test_{processing,recovery,partial_results}.py)
searching=(tests/workflow/test_{searching,duplicates,comparing}.py)
wanted=()
for name in "${@:-quick}"; do
  case "$name" in
    quick) wanted+=("${quick[@]}") ;;
    all) wanted+=("${quick[@]}" "${services[@]}" "${workflow[@]}" "${api[@]}") ;;
    ocr) wanted+=(ocr-read ocr-turn) ;;
    services) wanted+=("${services[@]}") ;;
    workflow) wanted+=("${workflow[@]}") ;;
    api) wanted+=("${api[@]}") ;;
    *) wanted+=("$name") ;;
  esac
done
run() {
  if [ -n "${COVERAGE:-}" ]; then
    export COVERAGE_FILE=".coverage.$1" PYTEST_ADDOPTS="--cov=docintel --cov-report="
  fi
  case "$1" in
    lint) "$bin/ruff" check --no-cache -q . ../scripts && "$bin/ruff" format --no-cache --check -q . ../scripts && echo "clean" ;;
    types) "$bin/ty" check src --quiet && echo "clean" ;;
    unit) "$bin/python" -m pytest tests/unit -p no:cacheprovider ;;
    ocr-read) "$bin/python" -m pytest tests/ocr -k "not turns" -p no:cacheprovider ;;
    ocr-turn) "$bin/python" -m pytest tests/ocr -k "turns" -p no:cacheprovider ;;
    extract) "$bin/python" -m pytest tests/extraction -p no:cacheprovider ;;
    accounts) "$bin/python" -m pytest tests/services/test_{accounts,cli}.py -p no:cacheprovider ;;
    storage) "$bin/python" -m pytest tests/services --ignore-glob="*test_accounts.py" --ignore-glob="*test_cli.py" -p no:cacheprovider ;;
    process) "$bin/python" -m pytest "${processing[@]}" -p no:cacheprovider ;;
    search) "$bin/python" -m pytest "${searching[@]}" -p no:cacheprovider ;;
    review) "$bin/python" -m pytest tests/workflow "${processing[@]/#/--ignore=}" "${searching[@]/#/--ignore=}" -p no:cacheprovider ;;
    api-access) "$bin/python" -m pytest tests/api --ignore-glob="*test_documents.py" --ignore-glob="*test_records.py" -p no:cacheprovider ;;
    api-documents) "$bin/python" -m pytest tests/api/test_documents.py -p no:cacheprovider ;;
    api-records) "$bin/python" -m pytest tests/api/test_records.py -p no:cacheprovider ;;
    *) echo "unknown part: $1"; return 2 ;;
  esac
}
for name in "${wanted[@]}"; do
  ( run "$name" >"$logs/$name" 2>&1; echo $? >"$logs/$name.exit" ) &
done
wait
failed=0
for name in "${wanted[@]}"; do
  if [ "$(cat "$logs/$name.exit")" = 0 ]; then
    printf '%-14s %s\n' "$name" "$(tail -1 "$logs/$name")"
  else
    failed=1
    printf '%-14s FAILED\n' "$name"
    tail -n "${TAIL:-60}" "$logs/$name"
  fi
done
rm -rf "$logs"
exit $failed
