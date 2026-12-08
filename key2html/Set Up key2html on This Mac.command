#!/bin/zsh
# Double-click to install (or update) key2html on this Mac: the command that turns a Keynote deck into one
# self-contained HTML talk, without Claude, and reports how close the result is.   key2html "My Talk.key"
# html2key "My Talk.html" carries the changes made in the talk back into the deck.
# Installs the program in ~/.claude/key2html (with its own Python environment) and the command in ~/bin. Safe to run again.
# Needs the keynote-edit skill (ClaudeTools/keynote-edit), Keynote Creator Studio, Google Chrome, Node, poppler, ffmpeg, MacTeX.
src=${0:A:h}
dest=~/.claude/key2html
brctl download "$src" >/dev/null 2>&1          # if the folder is in iCloud, make sure the files are downloaded
for i in {1..60}; do [[ -s "$src/key2html.py" && -s "$src/lib/convert.py" && -s "$src/player/engine.js" ]] && break; sleep 1; done
[[ -s "$src/key2html.py" && -s "$src/lib/convert.py" && -s "$src/player/engine.js" ]] || { print "key2html hasn't downloaded yet. Wait a minute and try again."; exit 1; }
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
mkdir -p $dest/lib $dest/player $dest/tools $dest/bin
cp "$src"/{key2html.py,html2key.py,README.md,requirements.txt} $dest/
[[ -e $dest/embed-fonts.txt ]] || cp "$src/embed-fonts.txt" $dest/          # yours to edit on each Mac: never overwritten
cp "$src"/lib/{dump.js,kx.mjs,model.py,convert.py,assets.py,fonts.py,eqk.py,compare.py,theme.tmpl.css,extract.js,talkread.py,apply.js,filestage.mjs} $dest/lib/
cp "$src"/player/{engine.js,engine.css,preamble.tex,README.md} $dest/player/
cp "$src"/../html-slides/{deck.py,editor.js} $dest/player/          # the talk's own tools: their master copy is the html-slides skill
cp "$src"/tools/eqk.m $dest/tools/
# Keynote's own equation engine, run without Keynote: draws equations added to a talk exactly as Keynote would
KN="/Applications/Keynote Creator Studio.app"
if [[ -d $KN ]]; then
  clang -fobjc-arc -O2 -framework Foundation -framework CoreGraphics -Wl,-rpath,"$KN/Contents/Frameworks" $dest/tools/eqk.m -o $dest/bin/eqk 2>/dev/null \
    || print "Couldn't build the equation tool (needs the Xcode command line tools: xcode-select --install). New equations will be set by LaTeX instead."
fi
xattr -cr $dest 2>/dev/null
print "Installed: ~/.claude/key2html"

# its own Python environment (rebuilt only when the list of packages changes)
if [[ ! -x $dest/venv/bin/python ]] || ! cmp -s "$src/requirements.txt" $dest/venv/requirements.installed; then
  command -v python3 >/dev/null || { print "key2html needs Python 3. Run:  brew install python   then run this again."; exit 1; }
  print "Setting up its Python environment (a minute or two) ..."
  python3 -m venv $dest/venv >/dev/null 2>&1 && $dest/venv/bin/pip install -q --disable-pip-version-check -r "$src/requirements.txt" >/dev/null 2>&1 \
    && cp "$src/requirements.txt" $dest/venv/requirements.installed \
    || { print "Couldn't set up the Python environment. Run:  $dest/venv/bin/pip install -r \"$src/requirements.txt\""; exit 1; }
fi

# the command itself
bin=~/bin; [[ ":$PATH:" == *":$HOME/bin:"* || -d ~/bin ]] || bin=~/.local/bin
mkdir -p $bin
print -r -- '#!/bin/sh
# key2html: Keynote deck -> one self-contained HTML talk. See ~/.claude/key2html/README.md
exec "$HOME/.claude/key2html/venv/bin/python" "$HOME/.claude/key2html/key2html.py" "$@"' > $bin/key2html
print -r -- '#!/bin/sh
# html2key: carry the changes made to an HTML talk back into its Keynote deck. See ~/.claude/key2html/README.md
exec "$HOME/.claude/key2html/venv/bin/python" "$HOME/.claude/key2html/html2key.py" "$@"' > $bin/html2key
chmod 755 $bin/key2html $bin/html2key            # (talkedit comes with the html-slides skill: ClaudeTools/html-slides/install.sh)
if [[ ":$PATH:" != *":${bin}:"* ]]; then              # put it on the PATH of new terminal windows
  grep -qs "$bin" ~/.zshrc || print -r -- $'\nexport PATH="'$bin':$PATH"' >> ~/.zshrc
  print "Added ${bin/#$HOME/~} to your PATH (in ~/.zshrc): open a new terminal window to use key2html."
fi

# what it needs
[[ -x ~/.claude/skills/keynote-edit/mcp/km && -d ~/.claude/skills/keynote-edit/cupertino/node_modules/cupertino-files ]] \
  || print "Needs the keynote-edit skill: double-click ClaudeTools > keynote-edit > \"Set Up Keynote Editing on This Mac.command\""
[[ -d "/Applications/Google Chrome.app" ]] || print "Needs Google Chrome (it renders the talk to check it against Keynote)."
[[ -d "/Applications/Keynote Creator Studio.app" ]] || print "Needs Keynote Creator Studio, with Settings > General > \"Allow external assistants to connect to Keynote\" on."
command -v node >/dev/null || brew install node >/dev/null 2>&1 || print "Needs Node. Run:  brew install node"
command -v pdftocairo >/dev/null || brew install poppler >/dev/null 2>&1 || print "Needs poppler. Run:  brew install poppler"
command -v ffmpeg >/dev/null || brew install ffmpeg >/dev/null 2>&1 || print "Needs ffmpeg. Run:  brew install ffmpeg"
[[ -x /Library/TeX/texbin/kpsewhich ]] || command -v kpsewhich >/dev/null || print "Needs MacTeX (https://tug.org/mactex/): for the stand-in font and for equations Keynote has no drawing of."
print "\nTo convert a deck:   key2html \"My Talk.key\"      (see ~/.claude/key2html/README.md)"
print "To edit the talk yourself in the browser:   talkedit \"My Talk.html\"   (the html-slides skill)"
print "To carry changes made in the talk back into the deck:   html2key \"My Talk.html\""
print "You can close this window."
