#!/usr/bin/env bash
#
# Run "a small fire" over the synthetic dataset and write its FHIR to
# build/asf_fhir/. a-small-fire is built into a local image (see Dockerfile)
# with a pinned checkout and its dependencies, so no clone or local Python 3.11
# is required -- only Docker.
#
# Usage:
#   ./run_asf.sh
#
# Environment:
#   SITE         name of the directory under test/asf_parity_sites/ to use (default synthetic_site)
#   CSV_SEPARATOR field separator of that site's records.csv (default ;)
#   ASF_IMAGE    image tag to build/run (default fhir-module-asf-parity)
#   ASF_REPO     a-small-fire git URL (default the bbdataeng repository)
#   ASF_REF      branch/tag/commit to check out at build time
#                (default: the repository's default branch)
#   ASF_REBUILD  set to 1 to force a rebuild of the image
#   ASF_DIR      path to a local a-small-fire checkout; when set it is mounted
#                over /asf and its requirements are (re)installed in the run
#   BUILD        artifact directory (default <this-dir>/build/<SITE>)
#   SITES_DIR    directory holding the site folders (default test/asf_parity_sites);
#                point it elsewhere to run on data that is not committed here
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SITE="${SITE:-synthetic_site}"
CSV_SEPARATOR="${CSV_SEPARATOR:-;}"
SITES_DIR="${SITES_DIR:-$(cd "$HERE/../../../test/asf_parity_sites" && pwd)}"
SITE_DIR="$SITES_DIR/$SITE"
BUILD="${BUILD:-$HERE/build/$SITE}"
OUT_DIR="$BUILD/asf_fhir"
ASF_IMAGE="${ASF_IMAGE:-fhir-module-asf-parity}"
ASF_REPO="${ASF_REPO:-https://github.com/bbdataeng/a-small-fire.git}"
ASF_REF="${ASF_REF:-}"   # empty -> the repository's default branch
ASF_DIR="${ASF_DIR:-}"

command -v docker >/dev/null 2>&1 || {
    echo "ERROR: docker is required (a-small-fire needs Python 3.10/3.11)." >&2
    exit 1
}

if [ ! -d "$SITE_DIR" ]; then
    echo "ERROR: site '$SITE' not found ($SITE_DIR)." >&2
    exit 1
fi

mkdir -p "$OUT_DIR"

if [ "${ASF_REBUILD:-0}" = "1" ] || ! docker image inspect "$ASF_IMAGE" >/dev/null 2>&1; then
    echo "Building $ASF_IMAGE ($ASF_REPO @ ${ASF_REF:-default branch}) ..."
    docker build \
        -f "$HERE/Dockerfile.asf" \
        --build-arg "ASF_REPO=$ASF_REPO" \
        --build-arg "ASF_REF=$ASF_REF" \
        -t "$ASF_IMAGE" "$HERE"
fi

MOUNTS=(-v "$HERE":/parity -v "$OUT_DIR":/out -v "$SITES_DIR":/sites:ro)
DEPS=""
if [ -n "$ASF_DIR" ]; then
    if [ ! -d "$ASF_DIR/fhir_converter" ]; then
        echo "ERROR: ASF_DIR='$ASF_DIR' does not look like an a-small-fire checkout." >&2
        exit 1
    fi
    echo "Using local a-small-fire checkout: $ASF_DIR"
    MOUNTS+=(-v "$ASF_DIR":/asf:ro)
    DEPS="pip install --quiet --disable-pip-version-check -r /asf/requirements.txt && "
fi

echo "Running a-small-fire on site '$SITE' in $ASF_IMAGE ..."
docker run --rm \
    "${MOUNTS[@]}" \
    -w "/sites/$SITE" \
    "$ASF_IMAGE" \
    bash -lc "${DEPS}python /parity/build_xlsx.py --csv /sites/$SITE/records.csv \
        --xlsx /out/medical_data.xlsx --separator '$CSV_SEPARATOR' \
        && python /asf/fhir_converter/convert.py --filename /out/medical_data.xlsx --outdir /out \
        && chmod -R a+rwX /out"

echo "a-small-fire output written to $OUT_DIR"
