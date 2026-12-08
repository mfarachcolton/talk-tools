#!/bin/zsh
# Double-click to install (or update) the Claude "lemma-hand" skill and the Lemma Hand font on this Mac. Safe to run again.
src=${0:A:h}
brctl download "$src" >/dev/null 2>&1          # if the folder is in iCloud, make sure the files are downloaded
for f in SKILL.md lemma_math.py assets/LemmaHand-Bold.ttf assets/LemmaHand-SemiBold.ttf assets/OFL.txt; do
  for i in {1..60}; do [[ -s "$src/$f" ]] && break; sleep 1; done
  [[ -s "$src/$f" ]] || { print "$f hasn't downloaded yet. Wait a minute and try again."; exit 1; }
done
mkdir -p ~/.claude/skills/lemma-hand
cp -R "$src"/{SKILL.md,lemma_math.py,assets} ~/.claude/skills/lemma-hand/
xattr -cr ~/.claude/skills/lemma-hand 2>/dev/null
print "Installed: ~/.claude/skills/lemma-hand"
# The font itself, for Keynote.
mkdir -p ~/Library/Fonts; newfont=0
for f in LemmaHand-Bold.ttf LemmaHand-SemiBold.ttf; do
  cmp -s "$src/assets/$f" ~/Library/Fonts/$f || { cp "$src/assets/$f" ~/Library/Fonts/$f && newfont=1; }
done
(( newfont )) && print "Installed the Lemma Hand font. If Keynote is open, quit and reopen it so it sees the font."
print "\nQuit and reopen Claude Code so it loads the skill."
print "\nYou can close this window."
