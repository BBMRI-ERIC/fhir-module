#!/usr/bin/env bash
#
# End-to-end parity harness: migrate one or more synthetic ASF sites, run both
# converters over each site's checked-in dataset and compare the resulting FHIR.
# Everything runs in Docker, so Docker is the only prerequisite.
#
# Two images are used, because a-small-fire pins fhirclient==4.1.0 while
# miabis-on-fhir (the module) needs fhirclient>=4.2.1:
#   * fhir-module-asf-parity  (Dockerfile.asf)    -- a-small-fire
#   - fhir-module-parity      (Dockerfile.module) -- migration + module + diff
#
# Usage:
#   bash run_parity.sh                 # every site under test/asf_parity_sites/
#   bash run_parity.sh synthetic_site  # one or more named sites
#   bash run_parity.sh --no-asf        # skip a-small-fire (module legs only)
#   bash run_parity.sh --list          # list the available sites
#
# Environment:
#   MODULE_IMAGE   module image tag (default fhir-module-parity)
#   MODULE_REBUILD set to 1 to force a rebuild of the module image
#   ASF_IMAGE      a-small-fire image tag (default fhir-module-asf-parity)
#   ASF_REPO       a-small-fire git URL (default bbdataeng/a-small-fire)
#   ASF_REF        ref built into the image (default: repo's default branch)
#   ASF_DIR        local a-small-fire checkout to use instead of the baked one
#   ASF_REBUILD    set to 1 to force an a-small-fire image rebuild
#   SITES_DIR      directory holding the site folders (default test/asf_parity_sites);
#                  point it elsewhere to run on data that is not committed here
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$HERE/../../.." && pwd)"
SITES_DIR="${SITES_DIR:-$REPO_ROOT/test/asf_parity_sites}"
BUILD_ROOT="$HERE/build"
MODULE_IMAGE="${MODULE_IMAGE:-fhir-module-parity}"

if [ ! -d "$SITES_DIR" ]; then
    echo "ERROR: SITES_DIR '$SITES_DIR' is not a directory." >&2
    exit 1
fi

RUN_ASF=1
LIST=0
SITES=()
for arg in "$@"; do
    case "$arg" in
        --no-asf) RUN_ASF=0 ;;
        --list) LIST=1 ;;
        -*) echo "ERROR: unknown option '$arg'" >&2; exit 2 ;;
        *) SITES+=("$arg") ;;
    esac
done

if [ "$LIST" -eq 1 ]; then
    for dir in "$SITES_DIR"/*/; do
        [ -d "$dir" ] || continue
        basename "$dir"
    done
    exit 0
fi

if [ "${#SITES[@]}" -eq 0 ]; then
    for dir in "$SITES_DIR"/*/; do
        [ -d "$dir" ] || continue
        SITES+=("$(basename "$dir")")
    done
fi

if [ "${#SITES[@]}" -eq 0 ]; then
    echo "ERROR: no sites found under $SITES_DIR" >&2
    exit 1
fi

command -v docker >/dev/null 2>&1 || {
    echo "ERROR: docker is required (everything runs in containers)." >&2
    exit 1
}

# Build the module image from the repository root (requirements.txt lives there).
if [ "${MODULE_REBUILD:-0}" = "1" ] || ! docker image inspect "$MODULE_IMAGE" >/dev/null 2>&1; then
    echo "Building $MODULE_IMAGE ..."
    docker build -f "$HERE/Dockerfile.module" -t "$MODULE_IMAGE" "$REPO_ROOT"
fi

# Path of the parity harness inside the module image (the repo is mounted at /module).
CP=/module/scripts/asf_migration/parity

# Run a command inside the module image with the working tree mounted, writing
# outputs as the calling user so they are not root-owned on the host.
run_in_module() {
    docker run --rm \
        -v "$REPO_ROOT":/module \
        -v "$SITES_DIR":/sites:ro \
        -w /module \
        --user "$(id -u):$(id -g)" \
        -e HOME=/tmp \
        "$MODULE_IMAGE" "$@"
}

mkdir -p "$BUILD_ROOT"
SUMMARY="$BUILD_ROOT/summary.txt"
: > "$SUMMARY"
FAILED_SITES=0

for SITE in "${SITES[@]}"; do
    SITE_DIR="$SITES_DIR/$SITE"
    if [ ! -d "$SITE_DIR" ]; then
        echo "ERROR: site '$SITE' not found ($SITE_DIR)." >&2
        exit 1
    fi

    # Per-site settings; every key is optional.
    CSV_SEPARATOR=";"
    RECORDS_FILE_TYPE="csv"
    CONVERT_ARGS=""
    if [ -f "$SITE_DIR/site.env" ]; then
        # shellcheck disable=SC1090
        source "$SITE_DIR/site.env"
    fi

    # a-small-fire uses the collection's short id as the Specimen custodian.
    COLLECTION_ID="$(sed -n 's/^COLLECTION_ID:[[:space:]]*//p' "$SITE_DIR/biobank_config.yaml" | head -n1)"

    SITE_BUILD="$BUILD_ROOT/$SITE"
    rm -rf "$SITE_BUILD"
    mkdir -p "$SITE_BUILD"

    echo
    echo "######################################################################"
    echo "# Site: $SITE"
    echo "#   separator=$CSV_SEPARATOR  file-type=${RECORDS_FILE_TYPE:-csv}"
    [ -n "${CONVERT_ARGS:-}" ] && echo "#   convert args: $CONVERT_ARGS"
    echo "########################################################################"

    CONVERT_CMD=(python -m scripts.asf_migration.convert
        --mapping-config "/sites/$SITE/mapping_config.yml"
        --biobank-config "/sites/$SITE/biobank_config.yaml"
        --output-dir "$CP/build/$SITE/module_config"
        --config-root "$CP/build/$SITE/module_config"
        --csv-separator "$CSV_SEPARATOR")
    [ -n "${RECORDS_FILE_TYPE:-}" ] && CONVERT_CMD+=(--records-file-type "$RECORDS_FILE_TYPE")
    # shellcheck disable=SC2206
    [ -n "${CONVERT_ARGS:-}" ] && CONVERT_CMD+=($CONVERT_ARGS)

    echo "[$SITE 1/4] Converting the ASF config into FHIR module config"
    run_in_module "${CONVERT_CMD[@]}"

    if [ "$RUN_ASF" -eq 1 ]; then
        echo "[$SITE 2/4] Running a-small-fire"
        SITE="$SITE" CSV_SEPARATOR="$CSV_SEPARATOR" BUILD="$BUILD_ROOT/$SITE" \
            SITES_DIR="$SITES_DIR" bash "$HERE/run_asf.sh"
    else
        echo "[$SITE 2/4] Skipping a-small-fire (--no-asf)"
    fi

    echo "[$SITE 3/4] Running the FHIR module conversion in-process"
    MODULE_CMD=(python "$CP/run_module.py"
        --module-config "$CP/build/$SITE/module_config/shared_config.json"
        --data-dir "/sites/$SITE"
        --custodian-id "$COLLECTION_ID"
        --output "$CP/build/$SITE/module_fhir/resources.json")
    run_in_module "${MODULE_CMD[@]}"

    echo "[$SITE 4/4] Comparing generated FHIR"
    if [ "$RUN_ASF" -eq 1 ]; then
        if run_in_module python "$CP/compare.py" \
            --asf-dir "$CP/build/$SITE/asf_fhir" \
            --module-file "$CP/build/$SITE/module_fhir/resources.json"; then
            echo "PASS: $SITE" | tee -a "$SUMMARY"
        else
            echo "DIFF: $SITE" | tee -a "$SUMMARY"
            FAILED_SITES=$((FAILED_SITES + 1))
        fi
    else
        echo "module-only: $SITE (a-small-fire skipped)" | tee -a "$SUMMARY"
    fi
done

echo
echo "Artifacts (per site under $BUILD_ROOT/<site>/):"
echo "  a-small-fire FHIR : <site>/asf_fhir"
echo "  module FHIR       : <site>/module_fhir/resources.json"
echo "  module config     : <site>/module_config"
echo "  summary           : $SUMMARY"

if [ "$RUN_ASF" -eq 1 ] && [ "$FAILED_SITES" -gt 0 ]; then
    echo
    echo "FAIL: $FAILED_SITES site(s) differ (see $SUMMARY)" >&2
    exit 1
fi
