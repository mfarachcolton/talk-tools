# Installing the talk tools (instructions for Claude Code)

You are installing tools for slide decks kept as **one HTML file**, which play in any browser and are edited in the
browser or by Claude Code, plus an optional converter from Keynote:

| Folder | What it is | Installed to |
|---|---|---|
| `html-slides/` | **html-slides** skill: edit an HTML talk (read the user's slide and selection in the browser, unpack, edit, pack), and the `talkedit` command, a local browser editor that saves every change into the .html | `~/.claude/skills/html-slides/`, command in `~/bin` or `~/.local/bin` |
| `lemma-hand/` | **lemma-hand** skill and the Lemma Hand handwriting font (SIL OFL), for handwritten asides and handwritten math | `~/.claude/skills/lemma-hand/`, font in `~/Library/Fonts` |
| `key2html/` | *Mac with Keynote Creator Studio only:* `key2html` (Keynote deck → HTML talk) and `html2key` (copies changes made in the HTML talk into the Keynote deck it came from) | `~/.claude/key2html/`, commands in `~/bin` or `~/.local/bin` |
| `keynote-edit/` | *Mac with Keynote Creator Studio only:* **keynote-edit** skill, which edits open Keynote decks; key2html needs it | `~/.claude/skills/keynote-edit/` |

## Getting the files

```
git clone https://github.com/mfarachcolton/talk-tools ~/TalkTools
```

If `~/TalkTools` already exists, this is an **update**: run `git -C ~/TalkTools pull`, then run the installer again
(macOS step 1, or the Linux steps), and skip the one-time steps unless the installer says something is missing.

Run the steps below from `~/TalkTools`. Keep the user informed in short steps.

## macOS

1. Run `zsh "Install Talk Tools.command" --no-prompt` from this folder and show the user its "Still to do" list.
   It installs what this Mac can use: html-slides and lemma-hand always; key2html and keynote-edit only if
   `/Applications/Keynote Creator Studio.app` exists (they need macOS 27). It installs Node, poppler, ffmpeg and
   Python with Homebrew where needed.
   - If it says Apple's command line tools are missing, tell the user to finish the installer window that opened,
     wait for them, and run it again.
   - No Homebrew: give the user the command it printed (https://brew.sh); it asks for their password, so they run
     it themselves in Terminal. Then run the installer again.
   - **MacTeX** (needed for new equations and handwritten math; about 5 GB) and **Google Chrome** (key2html uses it
     to check its work) are only listed, never installed with `--no-prompt`. Offer them; MacTeX's installer asks for
     the user's password, so give them `brew install --cask mactex-no-gui` to run in Terminal themselves. Chrome:
     `brew install --cask google-chrome`.
2. **Keynote** (only if key2html was installed): the user turns on Keynote > Settings > General > "Allow external
   assistants to connect to Keynote". The first time each day a tool connects, Keynote asks whether
   "Claude keynote-edit" may connect: they click Allow. Never click it for them.
3. Optional, for exporting PNGs and PowerPoint (`deck.py shots`, `deck.py pptx`): `python3 -m pip install --user
   playwright pillow python-pptx && python3 -m playwright install chromium`. Ask first; it is a few hundred MB.
4. Tell the user to open a new Terminal window (the installer added the commands' folder to the PATH in `~/.zshrc`),
   and to quit and reopen Claude Code so it loads the skills, and Keynote so it sees the font. Then suggest a first
   try: `talkedit "<some talk>.html"`, or, with Keynote, `key2html "<deck>.key"`.

## Style guide (macOS and Linux)

The skills follow the user's own slide style guide, `~/.claude/slide-style.md`, and add rules to it when the user asks.
If that file does not exist, offer to make one from a few of the user's own talks or decks (they name them; see
"Making a guide from examples" in the html-slides skill), or to start an empty one: a file with the title
"# My slide style guide" and the headings "## Look", "## Voice and structure", "## Writing and layout" and
"## Handwritten asides". Never overwrite an existing guide.

## Linux

Only html-slides and the font apply: key2html and keynote-edit need Keynote, and the lemma-hand skill writes into
Keynote decks (handwritten asides in HTML talks come with html-slides).

1. **Needs:** Python 3 and a current browser. For new equations and handwritten math: TeX Live with LuaLaTeX,
   dvisvgm and poppler (Debian/Ubuntu: `sudo apt-get install texlive-latex-extra texlive-fonts-extra dvisvgm
   texlive-luatex texlive-pictures poppler-utils`; other distributions: the equivalent packages, or
   https://tug.org/texlive/). Ask the user before installing; they run anything that needs sudo.
2. Run `sh install.sh --no-prompt` from this folder. It installs the html-slides skill and `talkedit` (adding
   `~/.local/bin` to the PATH in `~/.bashrc` or `~/.zshrc`), copies the Lemma Hand font to `~/.local/share/fonts`,
   and lists what is still missing.
3. `deck.py selection` (which slide and object the user has selected) reads only editors started with `talkedit`
   on Linux; tell the user to open talks with `talkedit` when they want Claude to see their selection.
4. Optional export tools, as in macOS step 3 (plus `ffmpeg` from the package manager).
5. Tell the user to open a new terminal and restart Claude Code.

## Checking it worked

`talkedit --help` prints its usage, `ls ~/.claude/skills` shows the skills, and on a Mac with Keynote
`key2html --help` prints its usage. To check the editor end to end, take any HTML talk:
`python3 ~/.claude/skills/html-slides/deck.py unpack T.html /tmp/src && python3 ~/.claude/skills/html-slides/deck.py
pack /tmp/src /tmp/T.html` should report the file and the number of files inside.
