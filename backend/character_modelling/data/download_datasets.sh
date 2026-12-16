#!/usr/bin/env bash
set -euo pipefail

data_directory="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
dramacv_revision=36c99b202745b0453e4f2f48d7ba6bcc4e23891b
pdnc_revision=e507a27b89a85c1e9710a897ad0b3f5a9ad73dc4
anita_revision=5ef784ef1505d11604d501711f5df155a5c66164

for required_command in curl tar python3 grep; do
    if ! command -v "$required_command" >/dev/null 2>&1; then
        printf 'Required command not found: %s\n' "$required_command" >&2
        exit 1
    fi
done

download_file() {
    local url="$1"
    local destination="$2"
    mkdir -p "$(dirname -- "$destination")"
    curl --fail --location --retry 3 --output "${destination}.part" "$url"
    mv -- "${destination}.part" "$destination"
}

dataset_is_complete() {
    local dataset_directory="$1"
    local revision="$2"
    shift 2

    [[ -f "$dataset_directory/.download-complete.json" ]] || return 1
    grep -Fq "$revision" "$dataset_directory/.download-complete.json" || return 1

    local relative_path
    for relative_path in "$@"; do
        [[ -e "$dataset_directory/$relative_path" ]] || return 1
    done
}

dramacv_directory="$data_directory/dramacv"
if ! dataset_is_complete "$dramacv_directory" "$dramacv_revision" \
    play/train.json play/validation.json play/test.json \
    scene/train.json scene/validation.json scene/test.json scene/uu.yaml; then
    dramacv_url="https://huggingface.co/datasets/gasmichel/DramaCV/resolve/$dramacv_revision"
    for file in \
        .gitattributes \
        README.md \
        play/train.json \
        play/validation.json \
        play/test.json \
        scene/train.json \
        scene/validation.json \
        scene/test.json \
        scene/uu.yaml; do
        download_file "$dramacv_url/$file?download=true" "$dramacv_directory/$file"
    done
    printf '{\n  "dataset": "dramacv",\n  "revision": "%s"\n}\n' "$dramacv_revision" \
        > "$dramacv_directory/.download-complete.json"
else
    echo 'DramaCV is already downloaded.'
fi

pdnc_directory="$data_directory/pdnc"
if ! dataset_is_complete "$pdnc_directory" "$pdnc_revision" \
    PDNC-Author-Index.csv PDNC-Novel-Index.csv \
    data/AHandfulOfDust/character_info.csv data/AHandfulOfDust/quotation_info.csv; then
    mkdir -p "$pdnc_directory"
    pdnc_archive="$pdnc_directory/.pdnc.tar.gz"
    download_file \
        "https://github.com/Priya22/project-dialogism-novel-corpus/archive/$pdnc_revision.tar.gz" \
        "$pdnc_archive"
    tar -xzf "$pdnc_archive" --strip-components=1 -C "$pdnc_directory"
    rm -- "$pdnc_archive"
    printf '{\n  "dataset": "pdnc",\n  "revision": "%s"\n}\n' "$pdnc_revision" \
        > "$pdnc_directory/.download-complete.json"
else
    echo 'PDNC is already downloaded.'
fi

anita_directory="$data_directory/anita"
if ! dataset_is_complete "$anita_directory" "$anita_revision" \
    ANITA.zip a_christmas_carol/stave_001.csv; then
    anita_url="https://huggingface.co/datasets/nick-mccormick/ANITA/resolve/$anita_revision/ANITA.zip?download=true"
    download_file "$anita_url" "$anita_directory/ANITA.zip"
    python3 -m zipfile -e "$anita_directory/ANITA.zip" "$anita_directory"
    printf '{\n  "dataset": "anita",\n  "revision": "%s"\n}\n' "$anita_revision" \
        > "$anita_directory/.download-complete.json"
else
    echo 'ANITA is already downloaded.'
fi
