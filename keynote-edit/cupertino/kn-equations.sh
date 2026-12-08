#!/bin/bash
# Usage: kn-equations.sh [-n|--dry-run] [-s|--slides 3,7-9] [document name]
#
# Turns every $...$ in the text of an open Keynote deck (front document, or the
# named one) into a real Keynote LaTeX equation, sized and coloured like the text
# around it. Works in the background: no GUI, no clipboard.
#
#   1. write the math as $...$ in slide text (AppleScript / kn), e.g.
#        set paragraph 3 of object text of body to "Search takes $O(\\log_B n)$ IOs"
#   2. run this script. It saves the deck, then makes one cupertino round trip
#      (close, back up, edit the file, reopen), then has Keynote store its own
#      rendering of each new equation, and saves again.
#
# --dry-run saves the deck and lists the equations it has and the $...$ spans
# that would be converted, without changing anything else.
# --render (with --slides) only does the last step: use it after a round trip of
# your own that changed equations (h.setEquation), so Keynote stores the new rendering.
set -u
HERE="${KN_HERE_EQ:-$(cd "$(dirname "$0")" && pwd)}"
# Which Keynote: Keynote Creator Studio (16) unless KEYNOTE_ID names another, e.g. com.apple.iWork.Keynote (14.5).
KID="${KEYNOTE_ID:-com.apple.Keynote}"
if [ "$KID" != "com.apple.Keynote" ] && [ -z "${KN_RETARGETED_EQ:-}" ]; then
  T="$(mktemp -t kn-retarget)"; sed "s/com\\.apple\\.Keynote/$KID/g" "$0" >"$T"
  KN_RETARGETED_EQ=1 KN_HERE_EQ="$HERE" exec bash "$T" "$@"
fi
DRY=0; RENDER=0; SLIDES=""; DOCNAME=""
while [ $# -gt 0 ]; do
  case "$1" in
    -n|--dry-run) DRY=1;;
    -r|--render) RENDER=1;;
    -s|--slides) SLIDES="${2:-}"; shift;;
    -h|--help) sed -n '2,18p' "$0"; exit 0;;
    *) DOCNAME="$1";;
  esac
  shift
done

# Resolve the deck; save it so the file matches what is on screen.
INFO=$(osascript - "$DOCNAME" <<'EOF'
on run argv
  set wanted to item 1 of argv
  tell application id "com.apple.Keynote"
    if not running then return "ERR Keynote is not running"
    if (count of documents) = 0 then return "ERR no open deck"
    if wanted is "" then
      set d to front document
    else
      try
        set d to document wanted
      on error
        return "ERR no open deck named " & wanted
      end try
    end if
    set f to file of d
    if f is missing value then return "ERR deck has never been saved; save it first"
    if modified of d then save d
    return "OK" & linefeed & (POSIX path of (f as alias)) & linefeed & (name of d)
  end tell
end run
EOF
)
case "$INFO" in OK*) ;; *) echo "$INFO" >&2; exit 1;; esac
DECK=$(sed -n 2p <<<"$INFO"); NAME=$(sed -n 3p <<<"$INFO")

if [ $DRY -eq 1 ]; then
  exec node "$HERE/kn-equations.mjs" "$DECK" "$SLIDES"
fi

# Keynote renders each equation from its LaTeX when the deck opens, but the file still holds
# a stand-in picture. Changing the size of the equation's own character and putting it back
# makes Keynote store its rendering. Only that one character is touched.
render() {
osascript - "$NAME" "$@" <<'EOF'
on nudge(txts, kind, s)
  -- txts: the text of every item of that kind on slide s, fetched in one call; only equations cost further calls
  set anchor to character id 65532
  set n to 0
  using terms from application id "com.apple.Keynote"
    repeat with k from 1 to count of txts
      set tx to item k of txts
      if tx is not missing value and tx contains anchor then
        set cs to characters of tx
        repeat with i from 1 to count of cs
          if (item i of cs) is anchor then
            try
              if kind is "text item" then
                set z to size of character i of object text of text item k of s
                set size of character i of object text of text item k of s to (z + 2)
                set size of character i of object text of text item k of s to z
              else
                set z to size of character i of object text of shape k of s
                set size of character i of object text of shape k of s to (z + 2)
                set size of character i of object text of shape k of s to z
              end if
              set n to n + 1
            end try
          end if
        end repeat
      end if
    end repeat
  end using terms from
  return n
end nudge

on run argv
  set nm to item 1 of argv
  set total to 0
  tell application id "com.apple.Keynote"
    set d to document nm
    repeat with a from 2 to count of argv
      set s to slide ((item a of argv) as integer) of d
      try
        set total to total + (my nudge(object text of every text item of s, "text item", s))
      end try
      try
        set total to total + (my nudge(object text of every shape of s, "shape", s))
      end try
    end repeat
    save d
  end tell
  set AppleScript's text item delimiters to " "
  return "rendered and saved: " & total & " equation(s) on slide(s) " & (items 2 thru -1 of argv as string)
end run
EOF
}

if [ $RENDER -eq 1 ]; then
  [ -n "$SLIDES" ] || { echo "--render needs --slides" >&2; exit 2; }
  render $(node -e 'import("'"$HERE"'/equations.mjs").then(m=>console.log(m.parseSlides(process.argv[1]).join(" ")))' "$SLIDES")
  exit $?
fi

# Anything to do? (Avoid closing the deck for nothing.)
PENDING=$(node "$HERE/kn-equations.mjs" "$DECK" "$SLIDES" | grep -c "WOULD CONVERT")
if [ "$PENDING" -eq 0 ]; then echo "no \$...\$ spans to convert in $NAME"; exit 0; fi

REPORT="$(mktemp -t kn-equations)"
KN_EQ_SLIDES="$SLIDES" KN_EQ_REPORT="$REPORT" "$HERE/kn-roundtrip.sh" "$HERE/equations-edit.mjs" "$NAME"; RC=$?
if [ $RC -ne 0 ]; then echo "equations NOT inserted (rc=$RC)" >&2; exit $RC; fi
TOUCHED=$(node -e 'const r=JSON.parse(require("fs").readFileSync(process.argv[1],"utf8"));console.log(r.slides.join(" "))' "$REPORT")
[ -n "$TOUCHED" ] || { echo "nothing was converted"; exit 0; }
sleep 1
render $TOUCHED
