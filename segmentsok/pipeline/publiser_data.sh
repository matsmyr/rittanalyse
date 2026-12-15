#!/bin/sh
# Legger segmentsok/data ut på grenen segmentsok-data som én enkelt commit (overskriver forrige),
# og starter publiseringen av nettsiden. Kjøres fra roten av repoet etter lag_ruter.py.
#   sh segmentsok/pipeline/publiser_data.sh "Hele Norge, ferske NVDB-data"
set -e
melding="${1:-Nye klatringsdata}"
test -f segmentsok/data/indeks.json || { echo "Fant ikke segmentsok/data/indeks.json"; exit 1; }
tmp=$(mktemp -d)
mkdir -p "$tmp/segmentsok"
cp -r segmentsok/data "$tmp/segmentsok/data"
mkdir -p "$tmp/.github/workflows"
cp segmentsok/pipeline/varsle.yml "$tmp/.github/workflows/varsle.yml"
cd "$tmp"
git init -q -b segmentsok-data
git add -A
antall=$(python3 -c "import json;print(sum(json.load(open('segmentsok/data/indeks.json'))['ruter'].values()))")
git -c user.name="$(git -C "$OLDPWD" config user.name)" -c user.email="$(git -C "$OLDPWD" config user.email)" \
  commit -q -m "$melding ($antall klatringer)"
git push -q -f "$(git -C "$OLDPWD" remote get-url origin)" segmentsok-data
cd "$OLDPWD"
rm -rf "$tmp"
echo "Lagt ut $antall klatringer på grenen segmentsok-data."
