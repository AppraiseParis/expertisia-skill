#!/usr/bin/env bash
# Produit dist/expertisia.zip, à importer dans Claude ou ChatGPT. Les fichiers propres au cabinet
# (mon-bareme, mon-modele, ma-marque) sont inclus s'ils existent : c'est votre copie.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p dist
rm -f dist/expertisia.zip
zip -rq dist/expertisia.zip expertisia -x '*/__pycache__/*' '*.pyc' 'expertisia/sortie/*'
echo "dist/expertisia.zip"
