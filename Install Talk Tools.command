#!/bin/zsh
# Installs (or updates) the talk tools on this Mac: html-slides (talkedit), the Lemma Hand font and skill, and, where
# Keynote Creator Studio is installed, key2html/html2key and the keynote-edit skill. Safe to run again.
#   Double-click it, or run:  zsh "Install Talk Tools.command"
#   --no-prompt   never stop to ask (Claude uses this); big extras such as MacTeX are only listed as still to do
exec sh "${0:A:h}/install.sh" "$@"
