---
name: html-slides
description: Edit a single-file HTML talk (one .html file that holds a whole slide deck, made by key2html or by this skill's deck.py), on macOS or Linux, with no Keynote or PowerPoint involved. Use whenever the user asks to change, retitle, restyle, move, add or delete anything in an HTML talk or "this slide" of one, to open a talk for editing in the browser (talkedit), to find out what slide or object they have selected in it, or to export it (PNG per click, PowerPoint). Also when the user asks how such a talk is put together.
---

# Editing an HTML talk

A talk is **one `.html` file**: the slides as readable HTML, the player, and a zip (base64, at the end of the file) with the
pictures, fonts, movies, equation drawings and the tools that build it (`tools/deck.py`, `tools/editor.js`). It plays in any
browser (`?` lists the keys). Everything here works on macOS and Linux with Python 3 and nothing else, except where noted.

## The tools

This skill carries the newest `deck.py` and `editor.js` next to this file. Every talk also carries its own copy in
`tools/`; a talk made before the editor existed has an older one, so use this skill's copy:

    DECK=~/.claude/skills/html-slides/deck.py          # (or the folder this skill is installed in)
    python3 $DECK edit TALK.html                       # the user edits it in the browser (below)
    python3 $DECK unpack TALK.html SRC                 # the talk's sources into SRC: slides.html, theme.css, assets/, README.md ...
    python3 $DECK pack SRC TALK.html                   # rebuild the one file (draws new equations); unpack + pack is byte-identical
    python3 $DECK selection                            # what the user is looking at and has selected, as JSON
    python3 $DECK shots TALK.html OUT [SLIDE ...]      # PNG of every click (needs playwright and Chrome or Chromium)
    python3 $DECK frames TALK.html OUT SLIDE[.BUILD]   # an animation as a strip of frames
    python3 $DECK pptx TALK.html OUT.pptx              # only when a venue insists on PowerPoint (one slide per click)

`install.sh` (next to this file) puts a `talkedit` command in `~/bin` or `~/.local/bin`: `talkedit TALK.html` is
`deck.py edit TALK.html`.

## The user edits it: the browser editor

`talkedit TALK.html` (or `deck.py edit TALK.html`) starts a small server on 127.0.0.1, opens the talk in the default browser
(`--browser NAME` for another; `--no-open` to only print the address) and returns. In edit mode (key `e`, on by default
there) a bar at the bottom has the tools: select by clicking, drag to move (snaps to other objects and the slide; Cmd or Ctrl
turns snapping off), handles to resize, double-click or Return to edit text, `+ Text` and `+ Aside` (a handwritten aside in Lemma Hand; also the key `+`) add text, `$...$` typed in text becomes an equation,
double-click an equation to change its LaTeX, arrows nudge, Delete, Cmd/Ctrl+D duplicate, bold, italic, underline, colour,
presenter notes, copy, move and delete slides, Cmd/Ctrl+Z and Shift+Cmd/Ctrl+Z (undo is kept by the server, across reloads).
Every change is written into TALK.html within a second. `talkedit list` shows running editors, `talkedit stop [TALK.html]`
stops them; each also stops by itself half an hour after its page was closed.

Not in the editor: rotating, resizing drawn lines and outlines, font size, builds and transitions, new pictures. Do those by
editing the sources (below).

## Claude edits it

1. **Find out what "this" is.** Run `deck.py selection`. For every talk open in the editor it gives the file, the `slide` and
   `step` on screen and, when something is selected, `object` (the N-th element of that slide's `<section>` in
   `slides.html`, not counting the notes; the comment `<!-- N -->` above each section is the slide number), `line` (N-th
   `<p>` of a body), `cell` ([row, column] of a table), `text` (the selected words) and `objectText`. `front` says which
   page has focus, `editingText` that the user is in the middle of typing. "This slide" means the slide on screen even with
   nothing selected; say which slide you took it to be. On a Mac it also reads talks opened as plain files in Safari or
   Chrome (from the page title, edit mode `e` in the player). On Linux, a talk opened as a plain file cannot be read: ask the
   user to open it with `talkedit`.
2. **If the user is typing in the editor** (`editingText`), ask them to finish (Esc) first.
3. `deck.py unpack TALK.html SRC`, change `SRC/slides.html` (or `theme.css`, `assets/`), `deck.py pack SRC TALK.html`.
   A page open in the editor sees the new file and reloads itself within two seconds, on the same slide; the editor's undo
   does not reach past an outside change. (`deck.py reload TALK.html` reloads plain-file tabs on a Mac.)
4. **Check** with `deck.py shots TALK.html OUT N` and look at the PNG of slide N, or ask the user to look.

The markup (positions in px on a 1920 x 1080 stage, builds, Magic Move, tables, text boxes, equations) is described in the
talk's own `README.md` (in SRC after unpack) and in the header comment of `engine.js`. In short: `<section class="slide">` per
slide; objects are absolutely placed children (`.title`, `.body` with one `<p>` per line, `.t` text boxes, `img`, `.r`
rectangles, `svg.ln` lines, `svg.sh` outlines, `table.tb`); `data-build="N"` shows an object at click N; math is LaTeX in
`<span class="tex">...</span>`; presenter notes are `<aside class="notes">`.

Keep what the talk has: an object's `data-k` is its id in the Keynote deck it came from (a tool, html2key, uses it to carry
changes back into Keynote); never invent one, and leave it off new and copied objects.

## The user's style guide

Before writing or changing slide content, read **`~/.claude/slide-style.md`** if it exists: the user's own rules for
how slides are written and laid out (citations, pictures over words, conclusion boxes, asides ...). Follow it. When the
user states a lasting preference ("from now on ...", "add to my slide style guide: ..."), add it there as one short
rule with an example and the date, under Look, Voice and structure, Writing and layout, or Handwritten asides (create the file with those
headings if it is missing), and say so. A rule about the look of one talk (colours, fonts) can also go into that talk's
`theme.css`. A rule for one talk only goes under a heading with the talk's name.

**Making a guide from examples.** When the user gives several of their talks or decks (HTML talks, .key files) and
asks for a style guide from them ("make my slide style guide from these"), study them before writing anything: for
HTML talks, `deck.py unpack` and read `slides.html` and `theme.css`, and look at `deck.py shots` of a sample of slides;
for Keynote decks, `km see` every slide and `km render` a sample (keynote-edit skill). Write down only what recurs across
the examples, not one-offs: the look (theme, fonts, colours, sizes), how titles and bullets are written (case, length,
punctuation, citations), how math is set, pictures versus text, how a slide ends (conclusion line, box, question), asides,
and builds and transitions. Each rule gets a short example taken from the decks. Show the user the draft rules and the
ones you were unsure of, then write the file (merge into an existing guide, never overwrite it). After that the user
refines it on the fly as above.

## Equations

`pack` draws each new or changed equation once and keeps the drawing in the talk. All of a talk's math stays in one engine:

* **A talk whose math Keynote drew** (converted from a Keynote deck with `key2html --math keynote`) draws new equations with
  Keynote's own equation engine, so they match exactly: on a Mac with Keynote Creator Studio installed (Keynote is not
  opened) and `pdftocairo` (poppler). On a computer without that engine, the next `pack` sets **every** equation again with
  LaTeX (all at once, a few seconds), so the talk never mixes the two; from then on its math is LaTeX.
* **Every other talk** uses LaTeX: `latex` and `dvisvgm` with the `preview` package and STIX Two (the talk's
  `tex/preamble.tex`; Debian/Ubuntu: `apt install texlive-latex-extra texlive-fonts-extra dvisvgm`; macOS: MacTeX).

`DECK_EQUATIONS=latex` forces LaTeX (and so converts a Keynote-drawn talk's math for good); `DECK_EQUATIONS=keynote` forces
Keynote's engine for new ones. With neither engine, a talk with no new equations still packs and edits normally; a new one is
refused with a message saying what to install.

## Handwritten math in asides

Informal asides (`class="aside"`, in the hand font Lemma Hand) can hold math that looks handwritten:
`<span class="tex hand">LaTeX</span>`. In the browser editor, `+ Aside` makes a new aside, and `$...$` typed in an aside becomes this. A new aside is `<div class="t aside" style="left:..;top:..;width:..;font-size:44px">`; `pack` adds the `.aside` style to `theme.css` and embeds the Lemma Hand font (from this computer's fonts) in a talk that lacks them. `pack` sets it with
LuaLaTeX in the hand font itself: letters, digits, Greek and operators are the font's own, TeX does the layout (fractions,
limits, scripts), the font's minus is used, fraction bars are as thick as the pen. Inline (text) style, as in a line of words;
write `\displaystyle` for big fractions. `\left( ... \right)` (and `[ ]`, `\{ \}`, `|`, `\lceil \rceil`, `\lfloor
\rfloor`) give the font's own brackets, stretched vertically to what they enclose, and `\sqrt{...}` is a root drawn as one
pen stroke. The preamble is the talk's `tex/hand.tex`, and the talk carries the font as `tex/LemmaHand-Bold.ttf` (taken from
this computer's fonts the first time, or unpacked from the talk's web font with `pip install fonttools brotli`). Needs LuaLaTeX
and `pdftocairo` (Debian/Ubuntu: `apt install texlive-luatex texlive-pictures texlive-latex-extra poppler-utils`; macOS: MacTeX
and poppler). Asides typed as plain text with Unicode math (log² n, n¹ᐟ¹⁰) stay as they are.

## Fonts

A talk embeds the fonts it may embed. Text in fonts it may not embed (Helvetica Neue) shows in the real font where it is
installed (macOS) and elsewhere in an embedded stand-in with the same widths and line positions, so nothing moves, only the
letter shapes differ slightly. The talk's README says which.

## Needs

Python 3 (standard library only) and a browser, for editing. `shots`, `frames` and `pptx` also need the Python packages
`playwright` (with Chrome or `playwright install chromium`), `pillow`, `python-pptx`, and `ffmpeg`.
