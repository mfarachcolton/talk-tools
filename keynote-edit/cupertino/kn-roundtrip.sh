#!/bin/bash
# Usage: kn-roundtrip.sh <edit.mjs> [document name]
# Saves and closes the Keynote deck (front document, or the named one),
# backs it up, applies <edit.mjs> with cupertino-files, reopens the deck and
# returns to the slide that was current. The deck is reopened even if the
# edit fails (the file is only replaced when the edit succeeds).
# The deck's window comes back with the same position and size, so on the same
# display. macOS gives no way to move a window to another Space (tested on
# macOS 27), so it lands on its old Space only if that Space is the one showing
# on that display; the script says so when it doesn't.
set -u
HERE="${KN_HERE_RT:-$(cd "$(dirname "$0")" && pwd)}"
# Which Keynote: Keynote Creator Studio (16) unless KEYNOTE_ID names another, e.g. com.apple.iWork.Keynote (14.5).
KID="${KEYNOTE_ID:-com.apple.Keynote}"
if [ "$KID" != "com.apple.Keynote" ] && [ -z "${KN_RETARGETED_RT:-}" ]; then
  T="$(mktemp -t kn-retarget)"; sed "s/com\\.apple\\.Keynote/$KID/g" "$0" >"$T"
  KN_RETARGETED_RT=1 KN_HERE_RT="$HERE" exec bash "$T" "$@"
fi
WINSPACE="$HERE/../winspace/winspace"
EDIT="$1"; DOCNAME="${2:-}"
BACKUPS="$HOME/.claude/keynote-edit/backups"
[ -f "$EDIT" ] || { echo "no edit script: $EDIT" >&2; exit 2; }

# 1. Record state, save, close.
KPID=$(osascript -e 'tell application "System Events" to get unix id of first process whose bundle identifier is "com.apple.Keynote"' 2>/dev/null)
# Window of the deck, before it closes: its bounds and its Space.
PRE=$(osascript - "$DOCNAME" <<'EOF'
on run argv
  set wanted to item 1 of argv
  tell application id "com.apple.Keynote"
    try
      if wanted is "" then
        set d to front document
      else
        set d to document wanted
      end if
      repeat with w in windows
        if (document of w) is d then
          set {x1, y1, x2, y2} to bounds of w
          return (x1 as text) & " " & y1 & " " & (x2 - x1) & " " & (y2 - y1)
        end if
      end repeat
    end try
  end tell
  return ""
end run
EOF
)
OLDSPACE=""
if [ -n "$PRE" ] && [ -n "$KPID" ] && [ -x "$WINSPACE" ]; then
  WID=$("$WINSPACE" find "$KPID" $PRE 2>/dev/null) && OLDSPACE=$("$WINSPACE" spaces "$WID" 2>/dev/null)
fi
INFO=$(osascript - "$DOCNAME" <<'EOF'
on run argv
  set wanted to item 1 of argv
  tell application id "com.apple.Keynote"
    if not running then return "ERR Keynote is not running"
    if playing then return "ERR a slideshow is playing; stop it first"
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
    set p to POSIX path of (f as alias)
    set nm to name of d
    set cur to 1
    try
      set cur to slide number of current slide of d
    end try
    set wb to ""
    repeat with w in windows
      try
        if (document of w) is d then
          set {x1, y1, x2, y2} to bounds of w
          set wb to (x1 as text) & " " & y1 & " " & x2 & " " & y2
          exit repeat
        end if
      end try
    end repeat
    save d
    close d saving yes
    repeat 40 times
      if not (exists document nm) then exit repeat
      delay 0.25
    end repeat
    return "OK" & linefeed & p & linefeed & cur & linefeed & wb
  end tell
end run
EOF
)
case "$INFO" in OK*) ;; *) echo "$INFO" >&2; exit 1;; esac
DECK=$(sed -n 2p <<<"$INFO"); CUR=$(sed -n 3p <<<"$INFO"); WB=$(sed -n 4p <<<"$INFO")
echo "closed: $DECK (was on slide $CUR)"

# 2. Back up (APFS clone, so fast and space-cheap); keep the 15 newest of this deck.
# Only this deck's dated backups are pruned: other decks' and hand-named ones (Name.before-x.key) stay.
mkdir -p "$BACKUPS"
STEM="$(basename "$DECK" .key)"
BK="$BACKUPS/$STEM-$(date +%Y%m%d-%H%M%S).key"
cp -cR "$DECK" "$BK" 2>/dev/null || cp -R "$DECK" "$BK"
ls -1td "$BACKUPS/$STEM"-[0-9]*-[0-9]*.key 2>/dev/null | tail -n +16 | while read -r old; do rm -rf "$old"; done
echo "backup: $BK"

# 3. Edit.
node "$HERE/kn-apply.mjs" "$DECK" "$EDIT"; RC=$?
[ $RC -eq 0 ] || echo "EDIT FAILED (rc=$RC); deck left unchanged" >&2
case "$DECK" in *"Mobile Documents"*) sleep 2;; esac   # let iCloud settle

# 4. Reopen and return to the slide.
NEWB=$(osascript - "$DECK" "$CUR" "$WB" <<'EOF'
on run argv
  set p to item 1 of argv
  set n to (item 2 of argv) as integer
  set wb to item 3 of argv
  -- parse "l t r b" here: inside the Keynote block "text item" means a Keynote text box
  set target to {}
  if wb is not "" then
    set AppleScript's text item delimiters to " "
    set b to text items of wb
    set AppleScript's text item delimiters to ""
    set target to {(item 1 of b) as integer, (item 2 of b) as integer, (item 3 of b) as integer, (item 4 of b) as integer}
  end if
  tell application id "com.apple.Keynote"
    open (POSIX file p)
    -- wait for the deck (open can return before the document exists)
    set d to missing value
    repeat 60 times
      repeat with x in documents
        try
          if POSIX path of ((file of x) as alias) is p then set d to contents of x
        end try
      end repeat
      if d is not missing value then exit repeat
      delay 0.25
    end repeat
    if d is missing value then return ""
    try
      if n > (count of slides of d) then set n to count of slides of d
      set current slide of d to slide n of d
    end try
    -- put the window back where it was (same display, position and size).
    -- Keynote places a reopened window itself, a moment after the document appears,
    -- so wait for its frame to settle, then set it and re-check.
    set w to missing value
    repeat 40 times
      repeat with x in windows
        try
          if (document of x) is d then set w to contents of x
        end try
      end repeat
      if w is not missing value then exit repeat
      delay 0.25
    end repeat
    if w is missing value then return ""
    set prev to {}
    repeat 20 times
      delay 0.3
      set cb to bounds of w
      if cb is prev then exit repeat
      set prev to cb
    end repeat
    if target is not {} then
      repeat 4 times
        set bounds of w to target
        delay 0.5
        if (bounds of w) is target then exit repeat
      end repeat
    end if
    set {x1, y1, x2, y2} to bounds of w
    return (x1 as text) & " " & y1 & " " & (x2 - x1) & " " & (y2 - y1)
  end tell
end run
EOF
)
echo "reopened: $DECK"
[ -n "${KN_DEBUG:-}" ] && echo "debug: pid=$KPID pre=[$PRE] oldspace=[$OLDSPACE] wb=[$WB] newb=[$NEWB]" >&2
if [ -n "$OLDSPACE" ] && [ -n "$NEWB" ]; then
  sleep 0.3
  NWID=$("$WINSPACE" find "$KPID" $NEWB 2>/dev/null) && NEWSPACE=$("$WINSPACE" spaces "$NWID" 2>/dev/null)
  if [ "${NEWSPACE:-}" = "$OLDSPACE" ]; then
    echo "window: same position, size and Space as before"
  else
    echo "window: same position and size, but it reopened on Space ${NEWSPACE:-?} instead of $OLDSPACE (that Space was not showing on its display; macOS does not let scripts move windows between Spaces)"
  fi
fi
exit $RC
