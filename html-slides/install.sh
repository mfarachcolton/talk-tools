#!/bin/sh
# Install the html-slides skill on macOS or Linux: this folder to ~/.claude/skills/html-slides, and a `talkedit` command.
# Run it from anywhere:  sh install.sh      Safe to run again.
set -e
here=$(cd "$(dirname "$0")" && pwd)
dest="$HOME/.claude/skills/html-slides"
mkdir -p "$dest"
if [ "$here" != "$dest" ]; then cp "$here/SKILL.md" "$here/deck.py" "$here/editor.js" "$here/install.sh" "$dest/"; fi
if [ -d "$HOME/bin" ] && case ":$PATH:" in *":$HOME/bin:"*) true;; *) false;; esac; then bin="$HOME/bin"; else bin="$HOME/.local/bin"; fi
mkdir -p "$bin"
cat > "$bin/talkedit" <<EOF
#!/bin/sh
# talkedit: edit an HTML talk in the browser; every change is saved into the .html at once. See $dest/SKILL.md
DECK_PROG=talkedit exec python3 "$dest/deck.py" edit "\$@"
EOF
chmod 755 "$bin/talkedit"
echo "Installed: $dest, and the command $bin/talkedit"
case ":$PATH:" in *":$bin:"*) ;; *)                 # put it on the PATH of new terminal windows
  case "$SHELL" in */zsh) rc="$HOME/.zshrc";; *) rc="$HOME/.bashrc";; esac
  grep -qs "$bin" "$rc" || printf '\nexport PATH="%s:$PATH"\n' "$bin" >> "$rc"
  echo "Added $bin to your PATH (in $rc): open a new terminal window to use talkedit.";; esac
command -v python3 >/dev/null || echo "Needs Python 3."
command -v latex >/dev/null && command -v dvisvgm >/dev/null || [ -d "/Applications/Keynote Creator Studio.app" ] \
  || echo "For new equations: install TeX Live (Debian/Ubuntu: apt install texlive-latex-extra dvisvgm; macOS: MacTeX)."
command -v lualatex >/dev/null && command -v pdftocairo >/dev/null \
  || echo "For handwritten math in asides: LuaLaTeX and pdftocairo (Debian/Ubuntu: apt install texlive-luatex texlive-pictures poppler-utils; macOS: MacTeX and brew install poppler)."
