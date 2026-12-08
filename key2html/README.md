# key2html

Turns a Keynote deck into one self-contained HTML talk, without Claude, and says how close the result is.

    key2html "My Talk.key"                 # -> "My Talk.html" and "My Talk conversion report.txt" next to the deck
    key2html "My Talk.key" -o out.html     # choose the output
    key2html "My Talk.key" --force         # replace an existing output (it may hold edits made since the last conversion)
    key2html "My Talk.key" --pptx          # also "My Talk.pptx": one PowerPoint slide per click
    key2html "My Talk.key" --keep DIR      # keep the work folder: screenshots, comparisons with Keynote, intermediate data
    key2html "My Talk.key" --math keynote  # the math exactly as Keynote drew it
    key2html "My Talk.key" --math latex    # the math set by LaTeX: nothing in the talk is tied to Keynote

Without `--math` it asks which (in a terminal; run from a script it stops and says to choose). With `--math keynote`, equations
added to the talk later are drawn by Keynote's equation engine where it is installed; on a computer without it, every equation
is set again by LaTeX at once, so the math never mixes. With `--math latex` the math is LaTeX (STIX Two) from the start, and its
spacing is still checked against Keynote's slides like everything else; math in handwritten asides can then be LaTeX too
(LuaLaTeX in Lemma Hand; see the html-slides skill).

It takes two to three minutes for a 100-slide deck. The deck itself is never touched: a scratch copy is opened in Keynote in
the background and closed again. Keynote may ask once a day to allow "Claude keynote-edit" to connect.

## Editing a converted talk yourself, in the browser: talkedit

    talkedit "My Talk.html"                 # opens it in the default browser, ready to edit
    talkedit "My Talk.html" --browser Safari
    talkedit stop                           # (it also stops by itself half an hour after the page was closed)

This part has nothing to do with Keynote: talkedit only reads and writes the .html. It is a skill of its own, html-slides (ClaudeTools/html-slides, installed by its install.sh), which works on macOS and Linux and can be shared without key2html; key2html puts its tools (deck.py, editor.js) into every talk it makes. A small server on this Mac (127.0.0.1 only) shows the talk with an editor and writes every change straight back into the
.html file, within a second; it works in any current browser (tested in Safari and Chrome). The editor: click an object to select it, drag
to move it (it snaps to the edges and centres of the other objects and of the slide; Cmd: no snapping), handles to resize
(pictures keep their proportions from a corner, text boxes change width), double-click or Return to edit text (`$...$`
becomes an equation, drawn by Keynote's equation engine), double-click an equation to change its LaTeX, arrows nudge,
Delete, Cmd+D duplicate, B I U and colour, presenter notes, copy, move and delete slides, Cmd+Z and Shift+Cmd+Z (undo is kept
by the server, across reloads). `e` leaves edit mode and plays the talk. `html2key` then carries the changes into the deck.
Not in the editor (ask Claude, or do it in Keynote): rotating, resizing drawn lines and outlines, font size, builds and
transitions, new pictures. Talks made before the editor existed get it the first time they are edited this way.

## Editing a converted talk by asking Claude

Press `e` in the talk for edit mode: it shows the slide number, and a click or a text selection points at something without
advancing. Claude reads what is on screen and selected with `tools/deck.py selection` (the talk's own README says how).

## Back into Keynote: html2key

    html2key "My Talk.html"                # carry the changes made in the talk into "My Talk.key" (the deck it was made from)
    html2key "My Talk.html" --dry-run      # only list what would change
    html2key "My Talk.html" --deck D.key   # into another copy of that deck
    html2key "My Talk.html" --no-reconvert # leave the talk as it is afterwards

Every object in a talk carries its Keynote id (`data-k`), and the talk holds a copy of itself as converted (`base/`).
html2key compares the two and changes only what differs, in the deck itself, through Keynote's own interface; everything
not touched in the talk stays exactly as it is in the deck (charts, brush strokes, Magic Move settings, ...). The deck is
backed up first (`~/.claude/key2html/backups`), and afterwards the talk is made again from the deck so the two agree.

Carried back: text (as edits, so the rest of a text keeps its styles), its colour, size, font, bold, italic and underline;
links (added, changed, removed); equations (new, changed or removed, through `$...$` and Keynote's equation tool); where
objects are, their size, turn, opacity, fill (colour, gradient, picture) and border; redrawn outlines of drawn shapes; deleted objects; new text boxes, rectangles, lines and pictures; pictures that show
another file (also inside groups); presenter notes; slide backgrounds (colour, gradient, picture); layouts; new, copied,
deleted and reordered slides; builds in and out (new, removed, effect, duration); actions (moves along a path and blinks:
new, changed, removed); the order and timing of a slide's builds, also on a copied slide; a chart's data and type (the
chart's `data-chart`: edit it and the talk redraws the chart from it, and html2key puts the data into Keynote's chart).

What Keynote's own interface cannot change (links, actions, outlines, picture fills, pictures in groups, chart data,
build order) goes in by editing the saved file once (html2key closes and reopens the deck for that).

Text changed in Keynote since the conversion is left alone (html2key says so). A redrawn outline may use any SVG path
command; arcs become curves. Keynote builds the paragraphs of one text from top to bottom, so paragraphs given another order
are done the way one does it by hand: the text is there from the start, each paragraph sits under a box in the slide's
background colour, and each box leaves (Dissolve, or Disappear for Appear) at its paragraph's click; the text stays one text.
On a picture or gradient background, or with another effect, each paragraph becomes its own copy of the text holding only
that paragraph, placed so it lands exactly where it was (bullets, equations and styles kept), built in at its click.

A talk made before html2key existed has no ids: make it again with key2html first.

## What it does

1. Opens a scratch copy in Keynote and reads every object through Keynote's own interface (`lib/dump.js`): geometry, fills,
   strokes, and for text the rectangle of every line as Keynote laid it out.
2. Reads the saved file (`lib/kx.mjs`): fonts, sizes, colours, equations (LaTeX and Keynote's stored drawing), builds, transitions.
3. Has Keynote export its own picture of every slide: the reference.
4. Converts (`lib/convert.py`): pictures to SVG, fonts, equations, slides. Every line of text goes where Keynote put it.
5. Tables become real tables (cells, fills, lines, text), read from the saved file. Each table, and each object converted by a
   less certain rule (connection lines, unusual line ends, turned shapes, text in shapes, cropped pictures), is then compared with
   Keynote's picture of it; one that does not look the same goes back to being Keynote's picture, and the report says so.
6. Anything it cannot convert as such (charts, gradient fills, shaped masks ...)
   is shown with Keynote's own drawing of it: Keynote prints those objects alone to PDF and the talk shows that, as a vector picture.
7. Screenshots its own result, compares it with Keynote's pictures line by line (`lib/compare.py`), corrects each line's
   position (and in a line with equations, the room before and after each equation, and an equation's size where Keynote
   draws it differently, as in a title shrunk to fit), and repeats three times.
8. Writes the talk and a report: how far text is from Keynote's, which slides differ most, and what was not converted as such.

## What is converted as such

Text (any installed font; see Fonts), titles and bodies including shrink-to-fit, bullets (as dots), equations (in text and
standing by themselves), tables (plain text and numbers in cells), pictures (PDF, PNG, JPEG, ...), movies, rectangles, rounded rectangles, lines and straight connection lines (with any of Keynote's line ends), any other outline (also turned, also with
text on it), cropped pictures, groups, shadows, opacity,
rotation; builds in (dissolve, appear, start movie; other effects play as a dissolve), builds out, builds by paragraph,
automatic builds; transitions Magic Move and dissolve (others play as a dissolve), automatic transitions; presenter notes;
skipped slides are left out.

## What is not

* Charts are shown as Keynote drew them, with their data beside them (`data-chart`): once the data is edited (also while the
  talk is open), the talk redraws the plot from it (columns, bars, lines, areas, pies) in the series colours stored in the deck,
  with the plot's fill, value labels, label size and colour measured on Keynote's picture; axis titles, chart titles and, while
  the series stay the same, the legend remain Keynote's own drawing.
* A table is a picture when it has styled text or an equation inside a cell, a number format other than plain numbers and percentages, hidden rows, a visible name, or that simply did not come out
  looking like Keynote's (for example two tables stacked on each other).
* Still pictures: pictures with a shaped (non-rectangular) mask or instant alpha; gradient and picture fills that did not come out
  looking like Keynote's; curved or
  cornered connection lines; arrowheads on curved lines; brush strokes; text in columns; turned text of several lines; flipped
  objects; reflections.
* Bullets are drawn as the deck has them (characters, triangles, numbers, pictures); only a picture bullet whose picture
  cannot be read is drawn as a dot, and a numbering style that is not Latin uses ordinary numbers.
* Fonts: Helvetica Neue, Helvetica and Arial are shown with a metric-compatible stand-in (same line lengths, slightly different
  letter shapes; only Regular and Bold weights). Families listed in `embed-fonts.txt` are embedded. Any other font is only
  named in the talk and shows where it is installed.
* Sound, slide numbers, and actions other than moves along a path and blinks (rotate, scale, opacity) are not converted.
* Only 1920 x 1080 decks.
* The report tells what applied to the deck at hand; read it.

## Needs

Keynote Creator Studio (Settings > General > "Allow external assistants to connect to Keynote"), Google Chrome, node, poppler
(pdftocairo), ffmpeg, TeX Live (TeX Gyre Heros for the stand-in font), Apple's compiler (clang, from the Xcode command line tools: builds `bin/eqk`, Keynote's equation engine run on its own), and the
keynote-edit tools in `~/.claude/skills/keynote-edit` (Keynote connection and the reader of saved Keynote files).
Its own Python environment is in `venv/` (pillow, numpy, fonttools, brotli, playwright, python-pptx, lxml).

## Tested on

* "Learned Indexes Di Tella.key", 75 slides: vertical 90% of lines within 0.5 px, none over 2 px; sideways 90% within 0.6 px.
* "Hash Table Overview.key", 85 shown slides, 57 tables, 451 equations: vertical 90% within 0.5 px, 2 lines over 2 px;
  sideways 90% within 0.9 px. 56 tables became real tables; the only picture left is 1 table (two tables stacked on each other).
* The Mosaic Pages talk, 111 slides (charts, brush strokes, connection lines, emoji, 11 tables): vertical 90% within 0.5 px,
  5 lines over 2 px; sideways 90% within 0.2 px; worst slide 2.2% of pixels different.
* html2key round trips on copies of the Di Tella and Mosaic decks (text, styles, equations, new and copied slides, new shapes
  with builds and moves, gradient and picture fills, a redrawn outline with an arc, actions, links, chart data): every change
  reached the deck, and the talk made again from it had nothing left to carry over.
All use the NYU theme. Other themes go through the same code but have not been tried.
