# Single-file HTML talk: how it is put together

The talk is one `.html` file. Open it in any browser; press `?` for the keys.
The same file carries everything needed to change it: this folder, zipped, sits at the end of it.
It was made from the Keynote deck "@DECK@" by key2html on @DATE@. It is a snapshot: later changes to the deck are not in it
until key2html is run again (which replaces this file, and any edits made to it, only with `--force`).

## Edit cycle

    python3 tools/deck.py unpack TALK.html src     # get this folder out of the file
    (edit slides.html, theme.css, assets/ ...)
    python3 tools/deck.py pack src TALK.html       # renders new equations, rebuilds the file
    python3 tools/deck.py shots TALK.html out 7    # PNG of every step of slide 7, to check
    python3 tools/deck.py frames TALK.html out 4   # the animation into slide 4 as a film strip
    python3 tools/deck.py pptx TALK.html TALK.pptx # PowerPoint: one slide per click
    python3 tools/deck.py serve &                  # optional: keeps a browser running, so shots and frames take a fraction of a second

`unpack` then `pack` reproduces the file byte for byte, so the file itself is the source of truth.
pack needs Keynote Creator Studio installed (not running) for an equation that is new or changed, or else LaTeX; shots, frames and pptx need Python with playwright (and python-pptx, ffmpeg for pptx).

## Editing it yourself

    python3 tools/deck.py edit TALK.html          # or, where key2html is installed: talkedit TALK.html

opens the talk in the browser with an editor (`tools/editor.js`; `?` on its bar lists what it does): move, resize, retype,
add text, equations as `$...$`, notes, copy and reorder slides, undo. A small server on this Mac writes every change into
TALK.html at once; it works in any current browser (tested in Safari and Chrome) and stops by itself once the page has been closed for half
an hour (`deck.py edit stop` stops it now). `deck.py selection` and `deck.py reload` also see a talk open this way.

## Editing it by asking Claude

Open the talk in Safari or Chrome and press `e` for edit mode. A bar shows the slide number; a click selects an object (a
line of a body, a cell of a table, a picture) instead of advancing, and text can be selected with the mouse. Arrow keys
still move through the talk. `c` copies a reference such as `slide 12, object 5, the text "optimal"` to paste into a request;
`e` leaves edit mode. Then say what to change ("make this purple", "retitle this slide").

For Claude: `python3 tools/deck.py selection` prints, for every talk open in Safari or Chrome, its file, the slide and step on
screen, and in edit mode what is selected: `object` is the N-th element inside that slide's `<section>` in `slides.html`
(the comment `<!-- N -->` above each section is the slide number; the notes do not count), `line` the N-th `<p>` of a body,
`cell` the row and column of a table, `text` the selected words. "This slide" means the slide on screen even outside edit mode.
After an edit: `deck.py pack src TALK.html`, then `deck.py reload TALK.html` (same slide, edit mode kept), then check with `deck.py shots`.

## What is where

| File | What it is |
|---|---|
| `slides.html` | The slides: one `<section class="slide">` each (a `<!-- N -->` comment gives its number), objects placed in px on a 1920 x 1080 stage, back to front. Layouts (`<template data-layout>`, the theme's own objects) come first. |
| `theme.css` | The look: colours, fonts, the named kinds of object. |
| `engine.js`, `engine.css` | The player. Its header comment lists every attribute it understands. |
| `title.txt` | The talk's title (browser tab, PowerPoint title). |
| `tex/preamble.tex` | LaTeX preamble, used only where Keynote's equation engine is missing. |
| `tools/eqk.m` | Keynote's equation engine run on its own: draws new equations exactly as Keynote does. |
| `eq/` | The equations as SVG outlines, and `index.json` (width, height, depth in em). Made by `pack`; never edit. |
| `assets/` | Pictures and movies. `assets/originals/` keeps the PDFs the pictures were made from. `object-*.png` are Keynote's pictures of objects that could not be converted. |
| `fonts/` | The embedded fonts. |
| `sources/` | The programs that made the figures and movies (when the deck had a "<deck name> sources" folder next to it): its README says which script makes which picture. To change a figure: change its script, run it, then `deck.py picture src NEW.pdf NAME.svg` puts it in place (`tools/keynote/pictures.json` gives the deck's name for each file in `assets/`). |
| `tools/deck.py` | pack, unpack, shots, frames, pptx, serve. |
| `tools/keynote/` | The conversion's report and the corrections it measured. |

## Slide markup

    <section class="slide" data-layout="content" data-enter="magic-move" data-duration="0.8">
      <h1 class="title">Title</h1>
      <div class="body" style="top:181.3px">
        <p class="l1">A statement, with math <span class="tex">O(\log n)</span></p>
        <p class="l2">A bulleted point under it</p>
        <p class="l2 cont">its second line (no bullet)</p>
      </div>
      <div class="t" style="left:120px;top:834.5px;width:413px;font-size:44px">A text box<br>second line</div>
      <div class="t aside" style="left:1344px;top:479px;width:552px;font-size:44px" data-build="2">handwritten aside</div>
      <img data-src="assets/t27.svg" style="left:696px;top:575px;width:96px;height:90px">
      <div class="r" style="left:100px;top:300px;width:91px;height:85px;background:#00A2FF;opacity:0.3"></div>
      <svg class="ln" style="left:60px;top:876px;width:1800px;height:1px"><line x1="0" y1="0" x2="1800" y2="0" stroke="#000000" stroke-width="2"/></svg>
      <video style="left:600px;top:318px;width:720px;height:540px" data-src="assets/clip.mp4" data-poster="assets/clip-poster.jpg" data-build="1" data-effect="play"></video>
      <div class="box" style="left:280px;top:935px;width:1360px" data-build="3">The conclusion</div>
      <aside class="notes">Presenter notes.</aside>
    </section>

* `data-enter` is how this slide arrives: `cut` (default), `dissolve`, `magic-move`; `data-duration` in seconds.
  Magic Move pairs objects on the two slides by content (same kind, same text, same picture);
  give two objects the same `data-mm="name"` to pair them explicitly.
* `data-auto="0.4"`: the slide arrives by itself, that many seconds after the slide before it is complete.
* `data-build="N"`: hidden until click N on that slide. `data-effect`: `dissolve` (default), `appear`, `play` (a movie).
  `data-dur`, `data-delay` in seconds. `data-build="0"`: builds by itself once the slide has arrived. A line of a body can carry its own `data-build`.
* Text: `.title`; `.body` holding one `<p>` per line (`l1` statement, `l2` bulleted point, `big` centred statement; other lines carry their own style,
  and a `<span class="bul">` if bulleted); `.t` a text box (centred; `.t.l` left, `.t.rt` right; `.t.c` one line centred in a box, used for turned labels).
  A body's `top`, and a text box's `left`, `top`, `width`, are those of its lines in Keynote. A body that Keynote shrank to fit
  carries `--k:0.89`: its sizes and spacing scale with it. Lines keep Keynote's own line breaks (text does not re-wrap).
* Math is LaTeX inside `<span class="tex">`. It takes the colour and size of the text around it. A line holding nothing but
  equations must start with `&#8203;` (a zero-width space), or the browser gives the line no height.
* Informal asides use class `aside` (Lemma Hand). Emoji are pictures (`<img class="emoji">`).
* Shapes: `.r` a rectangle (may hold text), `.ln` a straight line (its `<marker>`s are the line ends), `.sh` any other outline, `.box` the purple conclusion box.
* `.crop` is a cropped picture: the `<div>` is the visible window, the `<img>` inside is the whole picture, placed relative to it.
* Tables are real `<table class="tb">`: one `<col>` per column (its width), one `<tr>` per row (its height), text in the `<td>`.
  A cell's look (fill, the lines around it, type) is a class `kN` defined in `theme.css`; change a cell by giving it another
  class or its own `style`. Lines are shared between neighbouring cells: set the same line on both.
* `<div class="pic">` is Keynote's own drawing of something that could not be converted; it cannot be edited, only replaced.

## Equations

Every equation is drawn by Keynote's own equation engine (EquationKit, part of Keynote Creator Studio), so the math is identical
to Keynote's: the equations that came from the deck use the drawing Keynote stored, and `pack` draws any equation that is new or
changed with the same engine (`tools/eqk.m`, a small program built once on first use; Keynote itself is not opened and each
equation takes a fraction of a second). As in Keynote, math is 1.23 times the size of the text around it and `\text{...}` is at
the size of that text, in the font the deck's equations use (`index.json` records it; `DECK_EQ_FONT=HelveticaNeue` chooses
another). Only on a Mac without Keynote Creator Studio does `pack` fall back to LaTeX (`tex/preamble.tex`, STIX), which looks
very slightly different. `DECK_EQUATIONS=latex` forces LaTeX.

## Fonts

* Deck Sans is TeX Gyre Heros (GUST Font License) with Helvetica Neue's vertical metrics, advance widths and kerning pairs, so
  text is as long and sits as high as in Keynote. Helvetica Neue itself cannot be embedded; the letter shapes are Heros's.
* Fonts listed in key2html's `embed-fonts.txt` (licences that allow it, e.g. Lemma Hand, SIL OFL) are embedded, subset.
* Any other font is only named: it shows where it is installed. The report says so.

## The conversion's report

@REPORT@
