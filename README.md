# Talk Tools

Edit and give Keynote-style talks on any computer, without Keynote. A talk is **one HTML file** that holds everything:
slides, builds and Magic Move, fonts, pictures, movies, equations and presenter notes. You edit it right in the browser
(move things, retype text, add equations, rearrange slides) or by asking [Claude Code](https://claude.com/claude-code),
and it plays in any browser. macOS or Linux.

As an extra, **key2html** converts an existing Keynote deck into an HTML talk (on a Mac with Keynote). It works in the
other direction too: if you edit the HTML talk, **html2key** copies those changes into the Keynote deck the talk was made
from, so you can keep both.

| | |
|---|---|
| **html-slides** | Edit an HTML talk yourself in the browser (`talkedit`), or ask Claude Code to. macOS or Linux; no Keynote needed. |
| **lemma-hand** | Lemma Hand, a handwriting font with Greek and math symbols (SIL Open Font License), for informal asides and handwritten math. |
| **key2html** *(extra)* | Convert a Keynote deck into an HTML talk; `html2key` copies changes made in the HTML talk into the Keynote deck it came from. Mac with Keynote Creator Studio. |
| **keynote-edit** *(extra)* | The Claude Code skill that edits open Keynote decks; key2html uses it. |

## Install

You need [Claude Code](https://claude.com/claude-code). Paste this into it:

> Install the talk tools from https://github.com/mfarachcolton/talk-tools and follow INSTALL.md there.

Claude installs what your computer can use (the Keynote converter only where Keynote Creator Studio is installed) and
tells you what is left, such as MacTeX for equations. To update later, tell Claude *"update the talk tools in ~/TalkTools."*

Without Claude: clone this repository and run `zsh "Install Talk Tools.command"` (macOS) or `sh install.sh` (Linux), or

```bash
curl -fsSL https://raw.githubusercontent.com/mfarachcolton/talk-tools/main/install.sh | sh
```

## Keyboard shortcuts

To show a talk, double-click the `.html` file. It opens in your browser.

| Key | |
|---|---|
| → ↓ Space, or click | next step |
| ← ↑ Backspace | previous step |
| `]` `[` (or Shift + arrows) | next / previous slide |
| a number, then Return | go to that slide |
| `f` | full screen |
| `s` | presenter window: notes, next slide, timer |
| `b` or `.` | black screen |
| `+` | new handwritten aside, ready to type (while editing) |
| `?` | all the keys |

## Editing with Claude

Say what you want in plain words:

> In My Talk.html, retitle slide 12 "Lower bounds".

> Make this purple. *(with the talk open in `talkedit` and something selected)*

> Bring the table in on the second click.

> Export the talk as PNGs. / Make a PowerPoint copy for the organizers.

Claude reads which slide you are on and what you have selected in the browser, so "this slide" and "this" work. It checks
each change by looking at a picture of the slide. If you are typing in the editor, press Esc first.

## Editing a talk yourself

```bash
talkedit "My Talk.html"
```

The talk opens in your browser, ready to edit, and **every change is saved into the file within a second**.

* **Select** by clicking; **move** by dragging (it snaps to other objects and to the slide; hold ⌘ for no snapping);
  **resize** with the handles; nudge with the arrow keys.
* **Edit text** by double-clicking or pressing Return. Bold, italic, underline and colour are in the bar at the bottom.
* **Math:** type `$...$` and it becomes a LaTeX equation. Double-click an equation to change it.
* **Slides:** copy, move and delete them in the bar; presenter notes too.
* **Undo** with ⌘Z and redo with ⇧⌘Z. Undo survives a reload.
* `e` switches between editing and playing.

`talkedit list` shows running editors and `talkedit stop` stops them. They also stop on their own half an hour after you
close the page.

The editor does not rotate objects, change font sizes, add builds or transitions, or add new pictures. Ask Claude for those.

## Handwritten asides

For informal comments on a slide ("spoiler: it's tight!") there are **handwritten asides** in Lemma Hand, a handwriting
font with Greek and math symbols. In the editor, press **+**
(or click the "+ Aside" button in the bar at the bottom of the window): a new aside appears on the slide, ready for you to type in. Math typed as `$...$` inside an aside comes out
handwritten too: `\left( … \right)` gives the font's own brackets stretched to fit, and `\sqrt` is drawn as one pen stroke.
Or ask Claude Code: *add a handwritten aside next to the bound saying it's tight*. The same works in Keynote decks, and the
font is installed, so you can use it there yourself.

## Your slide style guide

Claude follows a style guide of your own, `~/.claude/slide-style.md`, whenever it writes or changes a slide, in HTML
talks and in Keynote. The quickest way to make one is to give Claude several of your talks as examples:

> Make my slide style guide from these talks: Hashing.key, Lower Bounds.html, Job Talk.key.

Claude works out your style from them: the look, how you write titles and citations, how you set math, how a slide ends,
your asides and builds. It shows you the rules it found, with examples from your slides, and saves them. Then change it on
the fly whenever something isn't right:

> Add to my slide style guide: citations go first, as [Author year], then the claim with a capital letter.

> From now on, a slide's conclusion goes in a purple box that comes in on its own click.

> Drop the rule about tilted asides.

You can also edit the file yourself. Rules for one talk only go under a heading with that talk's name.

## Extra: converting a Keynote deck (Mac)

```bash
key2html "My Talk.key"
```

This makes `My Talk.html` and a **conversion report** next to the deck. It asks how to set the math:

* `--math latex` (LaTeX does the math, and nothing in the talk depends on Keynote), or
* `--math keynote` (the equations exactly as Keynote drew them).

A 100-slide deck takes two to three minutes. **Your deck is never changed:** a copy is opened in Keynote in the
background. The report says how close each slide came out and lists anything shown as Keynote's own drawing rather than
converted (charts are redrawn from their data once you edit it). Other options: `--pptx` also writes a PowerPoint copy, and
`--force` replaces an existing talk, which loses any edits made in it.

To copy changes you made in the HTML talk into the Keynote deck it was made from:

```bash
html2key "My Talk.html" --dry-run   # what would change
html2key "My Talk.html"             # change My Talk.key to match (it is backed up first)
```

In the Keynote deck, only what you changed in the HTML talk is touched. Everything else stays exactly as it was.

The first time each day, Keynote asks whether **"Claude keynote-edit"** may connect. Click Allow.

## Where things go

The installer puts the skills in `~/.claude/skills`, key2html in `~/.claude/key2html`, and the commands `talkedit`,
`key2html` and `html2key` in `~/bin` or `~/.local/bin`. The font goes in `~/Library/Fonts` (Linux: `~/.local/share/fonts`).
Nothing is sent anywhere: the editor runs only on your own computer.

## License

MIT (see [LICENSE](LICENSE)). The Lemma Hand font is under the SIL Open Font License 1.1 ([OFL.txt](lemma-hand/assets/OFL.txt)).
