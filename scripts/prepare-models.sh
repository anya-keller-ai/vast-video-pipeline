#!/usr/bin/env bash
set -euo pipefail

project_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
manifest_path=${MANIFEST_PATH:-"$project_root/config/models.lock.json"}
model_root=${MODEL_ROOT:-/workspace/ComfyUI/models}
staging_root=${STAGING_ROOT:-"$model_root/.staging"}
cache_root=${HF_CACHE_ROOT:-"$model_root/.hf-cache"}
bundle_id=""
if [[ $# -gt 0 ]]; then
	if [[ $# -ne 2 || $1 != "--bundle" || -z "$2" ]]; then
		echo "BUNDLE_ERROR Ожидается необязательный аргумент --bundle <bundle-id>." >&2
		exit 2
	fi
	bundle_id=$2
fi
bundle_staging_root="$staging_root"
if [[ -n "$bundle_id" ]]; then
	bundle_staging_root="$staging_root/$bundle_id"
fi
lock_path="$model_root/.prepare-models.lock"

mkdir -p "$model_root" "$bundle_staging_root" "$cache_root"
if ! mkdir "$lock_path" 2>/dev/null; then
	echo "BUNDLE_ERROR Загрузка моделей уже запущена или осталась блокировка предыдущей загрузки." >&2
	exit 1
fi
cleanup() {
	rmdir "$lock_path" 2>/dev/null || true
}
trap cleanup EXIT

command -v hf >/dev/null 2>&1 || {
	echo "WARN: Hugging Face CLI 'hf' is not installed; only direct-URL models can be fetched." >&2
}
command -v sha256sum >/dev/null 2>&1 || {
	echo "BUNDLE_ERROR Для проверки моделей необходима команда sha256sum." >&2
	exit 1
}

export HF_HUB_DOWNLOAD_TIMEOUT=${HF_HUB_DOWNLOAD_TIMEOUT:-120}
export HF_HUB_DISABLE_XET=${HF_HUB_DISABLE_XET:-0}
export HF_XET_HIGH_PERFORMANCE=${HF_XET_HIGH_PERFORMANCE:-1}
export HF_HUB_DISABLE_PROGRESS_BARS=${HF_HUB_DISABLE_PROGRESS_BARS:-0}
# Hugging Face CLI 1.32 rejects HF_HOME/HF_XET_CACHE together with --local-dir.
unset HF_HOME HF_XET_CACHE

if [[ ! -f "$manifest_path" ]]; then
	echo "BUNDLE_ERROR Не найден манифест моделей." >&2
	exit 1
fi

if ! manifest_entries=$(
	python3 - "$manifest_path" "$bundle_id" <<'PY'
import json
import sys
from pathlib import Path

manifest = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
bundle_id = sys.argv[2]
models = manifest["models"]
if bundle_id:
    bundles = manifest.get("bundles", [])
    bundle = next((item for item in bundles if item.get("id") == bundle_id), None)
    if bundle is None:
        raise SystemExit(f"Unknown model bundle: {bundle_id}")
    asset_ids = set(bundle["assets"])
    models = [model for model in models if model["id"] in asset_ids]
    if {model["id"] for model in models} != asset_ids:
        raise SystemExit(f"Bundle references unknown assets: {bundle_id}")
else:
    models = [model for model in models if model.get("required", True)]

for model in models:
    fields = (
        model["id"],
        model["repository"],
        model.get("revision", ""),
        model["source"],
        model["target"],
        str(model["bytes"]),
        model["sha256"],
        model.get("url", ""),
    )
    print("\t".join(fields))
PY
); then
	echo 'BUNDLE_ERROR Не удалось прочитать список моделей из манифеста.' >&2
	exit 1
fi
entries=()
if [[ -n "$manifest_entries" ]]; then
	while IFS= read -r entry; do
		entries+=("$entry")
	done <<<"$manifest_entries"
fi

if [[ ${#entries[@]} -eq 0 ]]; then
	echo "BUNDLE_ERROR В выбранном комплекте нет файлов." >&2
	exit 1
fi

available_kb=$(df -Pk "$model_root" | awk 'NR == 2 { print $4 }')
missing_bytes=0
for entry in "${entries[@]}"; do
	IFS=$'\t' read -r _ _ _ _ target expected_bytes _ <<<"$entry"
	destination="$model_root/$target"
	if [[ ! -f "$destination" ]] || [[ $(stat -c '%s' "$destination") -ne "$expected_bytes" ]]; then
		missing_bytes=$((missing_bytes + expected_bytes))
	fi
done
minimum_free_bytes=${MIN_FREE_BYTES:-21474836480}
required_kb=$(((missing_bytes + minimum_free_bytes) / 1024))
if [[ "$available_kb" -lt "$required_kb" ]]; then
	echo "BUNDLE_ERROR Недостаточно места на диске: нужно около $((required_kb / 1024 / 1024)) ГиБ с запасом." >&2
	exit 1
fi

report_model_error() {
	printf 'MODEL_ERROR %s: %s\n' "$1" "$2" >&2
}

verify_model() {
	local model_id=$1 path=$2 expected_bytes=$3 expected_sha256=$4
	local actual_bytes checksum actual_sha256
	if ! actual_bytes=$(stat -c '%s' "$path"); then
		report_model_error "$model_id" 'Не удалось прочитать размер файла.'
		return 1
	fi
	if [[ "$actual_bytes" -ne "$expected_bytes" ]]; then
		report_model_error "$model_id" "Размер файла не совпадает: ожидалось $expected_bytes байт, получено $actual_bytes."
		return 1
	fi
	printf 'VERIFY %s\n' "$model_id"
	if ! checksum=$(sha256sum <"$path"); then
		report_model_error "$model_id" 'Не удалось прочитать файл для вычисления SHA-256.'
		return 1
	fi
	actual_sha256=${checksum%% *}
	if ! [[ "$actual_sha256" =~ ^[0-9a-f]{64}$ ]]; then
		report_model_error "$model_id" 'Не удалось получить SHA-256 файла.'
		return 1
	fi
	if [[ "$actual_sha256" != "$expected_sha256" ]]; then
		report_model_error "$model_id" "SHA-256 не совпадает: ожидалось $expected_sha256, получено $actual_sha256."
		return 1
	fi
}

# Downloads and verifies one manifest entry before moving it into place.
process_model() {
	local entry=$1
	local model_id repository revision source target expected_bytes expected_sha256 download_url
	IFS=$'\t' read -r model_id repository revision source target expected_bytes expected_sha256 download_url <<<"$entry"
	local destination="$model_root/$target"
	local staging_path="$bundle_staging_root/$source"
	if ! mkdir -p "$(dirname "$staging_path")" "$(dirname "$destination")"; then
		report_model_error "$model_id" 'Не удалось создать каталог модели.'
		return 1
	fi

	if [[ -L "$destination" || (-e "$destination" && ! -f "$destination") ]]; then
		report_model_error "$model_id" 'Целевой путь модели не является обычным файлом.'
		return 1
	fi
	if [[ -f "$destination" ]]; then
		verify_model "$model_id" "$destination" "$expected_bytes" "$expected_sha256" || return 1
		printf 'OK %s\n' "$model_id"
		return 0
	fi

	if [[ -L "$staging_path" || (-e "$staging_path" && ! -f "$staging_path") ]]; then
		report_model_error "$model_id" 'Временный путь модели не является обычным файлом.'
		return 1
	fi
	if [[ ! -f "$staging_path" ]]; then
		printf 'GET %s\n' "$model_id"
		if [[ -n "$download_url" ]]; then
			local partial_path="$staging_path.partial"
			if [[ -L "$partial_path" || (-e "$partial_path" && ! -f "$partial_path") ]]; then
				report_model_error "$model_id" 'Путь частичной загрузки не является обычным файлом.'
				return 1
			fi
			if ! curl --fail --location --retry 3 --retry-delay 5 --output "$partial_path" "$download_url"; then
				report_model_error "$model_id" 'Скачивание по прямой ссылке завершилось ошибкой.'
				return 1
			fi
			if ! mv "$partial_path" "$staging_path"; then
				report_model_error "$model_id" 'Не удалось сохранить скачанный файл во временной папке.'
				return 1
			fi
		elif ! hf download "$repository" "$source" --revision "$revision" --local-dir "$bundle_staging_root"; then
			report_model_error "$model_id" 'Скачивание с Hugging Face завершилось ошибкой.'
			return 1
		fi
	fi

	if [[ ! -f "$staging_path" || -L "$staging_path" ]]; then
		report_model_error "$model_id" 'После скачивания нет обычного файла во временной папке.'
		return 1
	fi
	verify_model "$model_id" "$staging_path" "$expected_bytes" "$expected_sha256" || return 1
	if [[ -e "$destination" || -L "$destination" ]]; then
		report_model_error "$model_id" 'Целевой файл появился во время загрузки. Временный файл сохранён.'
		return 1
	fi
	if ! mv "$staging_path" "$destination"; then
		report_model_error "$model_id" 'Не удалось перенести проверенный файл в каталог моделей.'
		return 1
	fi
	printf 'DONE %s\n' "$model_id"
}

failure_log="$model_root/.staging/last-failures.txt"
mkdir -p "$(dirname "$failure_log")"
: >"$failure_log"

# Keep the failed model IDs available for diagnostics.
record_failure() {
	local model_id
	model_id=$(cut -f1 <<<"$1")
	echo "FAILED $model_id" >&2
	echo "$model_id" >>"$failure_log"
}

max_jobs=${MODEL_DOWNLOAD_JOBS:-3}
if ! [[ "$max_jobs" =~ ^[1-9][0-9]*$ ]]; then
	echo "BUNDLE_ERROR MODEL_DOWNLOAD_JOBS должен быть положительным целым числом." >&2
	exit 2
fi
if ((max_jobs > 1)); then
	# Interleaved hf progress bars from several files cannot be attributed to a file.
	export HF_HUB_DISABLE_PROGRESS_BARS=1
fi

pids=()
started=0
reaped=0
failed=0
for entry in "${entries[@]}"; do
	if ((started - reaped >= max_jobs)); then
		if ! wait "${pids[reaped]}"; then
			failed=1
			break
		fi
		reaped=$((reaped + 1))
	fi
	(
		if ! process_model "$entry"; then
			record_failure "$entry"
			exit 1
		fi
	) &
	pids[started]=$!
	started=$((started + 1))
done
while ((reaped < started)); do
	if ! wait "${pids[reaped]}"; then
		failed=1
	fi
	reaped=$((reaped + 1))
done

if ((failed)); then
	echo "ERROR: model bundle preparation failed; partial and staged files are preserved." >&2
	echo "Failed models: $(paste -sd, "$failure_log")" >&2
	exit 1
fi
echo "Selected model bundle is ready in $model_root."
