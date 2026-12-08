#!/bin/zsh
# Double-click to install (or update) the Claude "keynote-edit" skill on this Mac. Safe to run again.
# Also installs km, the client for Keynote Creator Studio's own MCP server (mcp/), the Keynote bridge (bridge/), the file-editing helper (cupertino/) with the pinned cupertino-files library it uses
# (needs Node; installed with Homebrew if missing), the movie-frame tool (tools/) and the window-Space helper (winspace/).
src=${0:A:h}
dest=~/.claude/skills/keynote-edit
brctl download "$src" >/dev/null 2>&1          # if the folder is in iCloud, make sure the files are downloaded
for i in {1..60}; do [[ -s "$src/SKILL.md" && -s "$src/cupertino/package-lock.json" ]] && break; sleep 1; done
[[ -s "$src/SKILL.md" && -s "$src/cupertino/package-lock.json" ]] || { print "keynote-edit hasn't downloaded yet. Wait a minute and try again."; exit 1; }
mkdir -p $dest/cupertino $dest/bridge $dest/tools $dest/winspace $dest/mcp
cp "$src/SKILL.md" $dest/SKILL.md
newlock=1; cmp -s "$src/cupertino/package-lock.json" $dest/cupertino/package-lock.json && [[ -d $dest/cupertino/node_modules/cupertino-files ]] && newlock=0
cp "$src"/cupertino/{package.json,package-lock.json,kn-apply.mjs,kn-inspect.mjs,kn-roundtrip.sh,play-order.mjs,magic-move.mjs,equations.mjs,equations-edit.mjs,kn-equations.mjs,kn-equations.sh} $dest/cupertino/
newbridge=0; cmp -s "$src/bridge/kn-bridge.js" $dest/bridge/kn-bridge.js || newbridge=1
cp "$src"/bridge/{kn,kn-bridge.js} $dest/bridge/
cp "$src"/mcp/{km,prelude.js} $dest/mcp/
cp "$src"/tools/{frames.swift,tex2pdf.sh} $dest/tools/
# winspace: reports which Space a Keynote window is on, so a round trip can say where the deck reopened.
# Optional; it needs Swift (Xcode or its command line tools). Without it, round trips still work.
if ! cmp -s "$src/winspace/winspace.swift" $dest/winspace/winspace.swift || [[ ! -x $dest/winspace/winspace ]]; then
  cp "$src/winspace/winspace.swift" $dest/winspace/
  command -v swiftc >/dev/null && swiftc -O -o $dest/winspace/winspace $dest/winspace/winspace.swift 2>/dev/null
fi
chmod 755 $dest/cupertino/kn-roundtrip.sh $dest/cupertino/kn-equations.sh $dest/tools/tex2pdf.sh $dest/bridge/kn $dest/mcp/km
if (( newbridge )); then                       # a running bridge would keep the old version; there is one per Keynote
  [[ -f ~/.claude/keynote-edit/bridge/pid ]] && { kill "$(<~/.claude/keynote-edit/bridge/pid)" 2>/dev/null; rm -f ~/.claude/keynote-edit/bridge/pid; }   # the bridge of older versions of this skill
  for id in com.apple.Keynote com.apple.iWork.Keynote; do
    [[ -f ~/.claude/keynote-edit/bridge-$id/pid ]] && KEYNOTE_ID=$id $dest/bridge/kn restart >/dev/null 2>&1
  done
fi
xattr -cr $dest 2>/dev/null
print "Installed: ~/.claude/skills/keynote-edit"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
command -v node >/dev/null || brew install node >/dev/null 2>&1 || print "Couldn't install Node. Run: brew install node   (needed only for Keynote builds, play order, Magic Move options, shadows, backgrounds and crops)"
if (( newlock )) && command -v npm >/dev/null; then
  ( cd $dest/cupertino && npm ci --omit=dev --no-audit --no-fund >/dev/null 2>&1 ) && print "Installed the Keynote helper library (cupertino-files)." \
    || print "Couldn't install the Keynote helper library. Run:  cd ~/.claude/skills/keynote-edit/cupertino && npm ci"
fi
[[ -x /Library/TeX/texbin/pdflatex ]] || command -v pdflatex >/dev/null || print "Optional: install MacTeX (https://tug.org/mactex/) so Claude can render math as images for table cells"
command -v pdftoppm >/dev/null || brew install poppler >/dev/null 2>&1 || print "Optional: brew install poppler (lets Claude check builds stage by stage)"
print "\nThe first time Claude edits a deck, macOS asks whether Claude may control Keynote"
print "(or PowerPoint). Click OK. Then quit and reopen Claude Code so it loads the skill."
print "\nKeynote Creator Studio (Keynote 16) also asks, about once a day, whether \"Claude keynote-edit\" may connect:"
print "click Allow (Touch ID or password). That needs Keynote > Settings > General >"
print "\"Allow external assistants to connect to Keynote\" to be on."
print "\nYou can close this window."
