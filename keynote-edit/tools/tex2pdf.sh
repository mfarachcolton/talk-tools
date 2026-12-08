#!/bin/bash
# Usage: tex2pdf.sh '<latex math>' <out.pdf> [size pt, default 40] [r,g,b in 0..1, default 0,0,0]
# Renders one piece of math to a tightly cropped vector PDF at the given point size and
# colour, in STIX Two (close to Keynote's own equation font). For the places a Keynote
# equation can't go: table cells. Placed in Keynote at its natural size it matches text of
# that point size.
set -eu
TEX="$1"; OUT="$2"; SIZE="${3:-40}"; RGB="${4:-0,0,0}"
TMP="$(mktemp -d -t tex2pdf)"
FONT=""; kpsewhich stix2.sty >/dev/null 2>&1 && FONT='\usepackage{stix2}'
cat >"$TMP/eq.tex" <<EOF
\\documentclass[border=1pt]{standalone}
\\usepackage{amsmath,amssymb,xcolor}
$FONT
\\begin{document}
\\fontsize{${SIZE}pt}{${SIZE}pt}\\selectfont\\color[rgb]{$RGB}\$\\displaystyle $TEX\$
\\end{document}
EOF
if ! (cd "$TMP" && pdflatex -interaction=batchmode eq.tex >/dev/null 2>&1) || [ ! -f "$TMP/eq.pdf" ]; then
  echo "pdflatex failed:" >&2; grep -A3 '^!' "$TMP/eq.log" >&2 || true; exit 1
fi
mkdir -p "$(dirname "$OUT")"
cp "$TMP/eq.pdf" "$OUT"
[ -n "$TMP" ] && [ -d "$TMP" ] && rm -r "$TMP"
echo "$OUT"
