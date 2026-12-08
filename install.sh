#!/bin/sh
# Talk Tools: install or update everything with one command (macOS or Linux):
#
#   curl -fsSL https://raw.githubusercontent.com/mfarachcolton/talk-tools/main/install.sh | sh
#
# Options (after "sh -s --" when piped):  --yes        install big extras (TeX, Chrome) without asking
#                                          --no-prompt  never ask; only say what is missing (Claude uses this)
# Safe to run again; running it again is also how you update.
set -e
REPO=mfarachcolton/talk-tools
MODE=ask
for a in "$@"; do case "$a" in --yes|-y) MODE=yes;; --no|-n|--no-prompt) MODE=no;; esac; done

say()  { printf '%s\n' "$*"; }
head1() { printf '\n\033[1m%s\033[0m\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }
# ask QUESTION: yes or no; without a terminal (e.g. run by Claude Code) the answer is no unless --yes
ask() {
  case "$MODE" in yes) return 0;; no) return 1;; esac
  (exec </dev/tty) 2>/dev/null || return 1
  printf '%s [y/N] ' "$1" >/dev/tty; read -r ans </dev/tty || return 1
  case "$ans" in y*|Y*) return 0;; *) return 1;; esac
}
missing=""
note() { missing="$missing\n  - $*"; }

# ---- the files: this checkout, or a fresh download of the repository
here=""
case "$0" in */install.sh|install.sh) here=$(cd "$(dirname "$0")" && pwd);; esac
if [ -n "$here" ] && [ -f "$here/html-slides/install.sh" ]; then src=$here
else
  have curl || { say "Needs curl."; exit 1; }
  tmp=$(mktemp -d "${TMPDIR:-/tmp}/talk-tools.XXXXXX"); trap 'rm -rf "$tmp"' EXIT
  say "Downloading Talk Tools ..."
  curl -fsSL "https://codeload.github.com/$REPO/tar.gz/refs/heads/main" | tar -xz -C "$tmp"
  src=$(ls -d "$tmp"/*/ | head -1); src=${src%/}
fi

os=$(uname -s)
if [ "$os" = Darwin ]; then
  # ---------------------------------------------------------------- macOS
  export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/TeX/texbin:$PATH"
  if ! xcode-select -p >/dev/null 2>&1; then
    say "First, Apple's command line tools are needed. A window will open: click Install, then run this command again."
    xcode-select --install >/dev/null 2>&1 || true
    exit 1
  fi
  KCS="/Applications/Keynote Creator Studio.app"
  keynote=0; [ -d "$KCS" ] && keynote=1

  head1 "Prerequisites"
  if have brew; then
    for p in python3:python node:node pdftocairo:poppler ffmpeg:ffmpeg; do
      c=${p%%:*}; f=${p#*:}
      [ "$f" = node ] && [ $keynote = 0 ] && continue
      if have "$c" && { [ "$c" != python3 ] || python3 -c 'import sys' >/dev/null 2>&1; }; then :; else
        say "Installing $f ..."; brew install -q "$f" >/dev/null 2>&1 || note "brew install $f   (it failed just now)"
      fi
    done
  else
    say "Homebrew is not installed (https://brew.sh). Without it the Keynote converter can't be set up."
    note "Homebrew: /bin/bash -c \"\$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)\"   then run this installer again"
  fi
  if ! have lualatex || ! have dvisvgm; then
    if have brew && ask "Install MacTeX for equations and handwritten math (about 5 GB; asks for your password)?"; then
      brew install --cask mactex-no-gui && export PATH="/Library/TeX/texbin:$PATH" || note "MacTeX: brew install --cask mactex-no-gui"
    else note "MacTeX, for new equations and handwritten math: brew install --cask mactex-no-gui   (or https://tug.org/mactex/)"; fi
  fi
  if [ $keynote = 1 ] && [ ! -d "/Applications/Google Chrome.app" ]; then
    if have brew && ask "Install Google Chrome (key2html uses it to check its work)?"; then
      brew install --cask google-chrome >/dev/null || note "Google Chrome: brew install --cask google-chrome"
    else note "Google Chrome, for key2html: brew install --cask google-chrome"; fi
  fi

  quiet() { grep -v -e 'close this window' -e '^$' || true; }
  if [ $keynote = 1 ] && have brew; then
    head1 "keynote-edit (Claude edits Keynote decks)"; zsh "$src/keynote-edit/Set Up Keynote Editing on This Mac.command" | quiet
  fi
  head1 "lemma-hand (the handwriting font)"; zsh "$src/lemma-hand/Set Up Lemma Hand on This Mac.command" | quiet
  if [ $keynote = 1 ] && have brew; then
    head1 "key2html (Keynote deck to HTML talk, and back)"; zsh "$src/key2html/Set Up key2html on This Mac.command" | quiet
  elif [ $keynote = 0 ]; then
    say ""; say "Keynote Creator Studio is not installed, so key2html (converting Keynote decks) is left out. Everything else works."
  fi
  head1 "html-slides (edit HTML talks)"; SHELL=${SHELL:-/bin/zsh} sh "$src/html-slides/install.sh"
  next="Open a new Terminal window, then quit and reopen Claude Code (and Keynote, so it sees the font)."
  [ $keynote = 1 ] && next="$next
In Keynote, turn on Settings > General > \"Allow external assistants to connect to Keynote\"; once a day Keynote asks
whether \"Claude keynote-edit\" may connect: click Allow."
else
  # ---------------------------------------------------------------- Linux
  have python3 || { say "Needs Python 3 (e.g. sudo apt install python3), then run this again."; exit 1; }
  head1 "html-slides (edit HTML talks)"; sh "$src/html-slides/install.sh"
  mkdir -p "$HOME/.local/share/fonts"; cp "$src"/lemma-hand/assets/*.ttf "$HOME/.local/share/fonts/"
  have fc-cache && fc-cache -f >/dev/null 2>&1 || true
  say "Installed the Lemma Hand font in ~/.local/share/fonts"
  pkgs="texlive-latex-extra texlive-fonts-extra dvisvgm texlive-luatex texlive-pictures poppler-utils"
  if ! have lualatex || ! have dvisvgm || ! have pdftocairo; then
    if have apt-get && ask "Install TeX Live for equations and handwritten math (sudo apt-get, about 1 GB)?"; then
      sudo apt-get install -y $pkgs || note "sudo apt-get install $pkgs"
    else note "For new equations and handwritten math: sudo apt-get install $pkgs"; fi
  fi
  next="Open a new terminal window, then quit and reopen Claude Code."
fi

head1 "Done"
[ -n "$missing" ] && printf 'Still to do (optional unless you need it):%b\n\n' "$missing"
say "$next"
say "Try it:  talkedit \"My Talk.html\"      Guide: https://github.com/$REPO#readme"
