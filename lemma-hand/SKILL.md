---
name: lemma-hand
description: Write informal, handwritten-looking asides and handwritten math on Apple Keynote slides in the Lemma Hand font (e.g. "← the o(1) is doing a lot of work here", log² n, n¹ᐟ¹⁰, ∑ᵢ₌₁ⁿ 2⁻ⁱ ≤ 1). Use whenever the user asks for a handwritten aside, informal note, quip, margin comment, annotation or handwritten-looking math on a Keynote slide, or mentions Lemma Hand.
---

# Handwritten asides and math in Keynote with Lemma Hand

Lemma Hand is a handwriting font with full Greek, the common math symbols, and handwritten superscripts and subscripts. It is a modified version of Monaspace Radon under the SIL OFL. These are the rules for using it on Keynote slides.

## The two voices

- **Formal content** (definitions, theorems, bounds, bullet points) stays in the deck's normal font. Its math uses Keynote's own LaTeX equations (Insert ▸ Equation).
- **Informal asides** (commentary, quips, "spoiler: yes", arrows pointing at a bound) are written in **Lemma Hand Bold**, and so is any math inside them. An aside's math must look handwritten. Write it as plain text in Lemma Hand, not as a Keynote equation.

Defaults; the user may override any of these:

| Setting | Default |
|---|---|
| Font | `LemmaHand-Bold` (`LemmaHand-SemiBold` is a lighter alternative) |
| Color | dark blue #0076BA, written in Keynote AppleScript as `{0, 30326, 47802}`. Its 4.9:1 contrast on white passes WCAG AA. Light blues like #00A2FF fail. On a dark slide, use a light color with at least 4.5:1 contrast. |
| Size | at least the slide's body-text size, never smaller |
| Tilt | `rotation` 357–359 degrees. A slight tilt reads as handwritten; skip it for long text. |
| Length | 1–2 lines. Never put the only copy of important content in an aside. |
| Timing | Bring each aside in when the speaker says it: a build-in, or the next slide in a sequence of duplicated slides. |

The user's own preferences for asides (arrows, tilt, size, tone) are in their slide style guide,
`~/.claude/slide-style.md`, under "Handwritten asides". Read it first; it beats the defaults above. Add lasting
preferences there (see the keynote-edit skill, "The user's slide style").

## Before using it: check the font is installed

```bash
osascript -l JavaScript -e 'ObjC.import("AppKit"); var m=$.NSFontManager.sharedFontManager.availableMembersOfFontFamily("Lemma Hand"); (m && !m.isNil()) ? "installed" : "MISSING"'
```

If it reports MISSING, install it from this skill's `assets/` folder, which holds `LemmaHand-Bold.ttf`, `LemmaHand-SemiBold.ttf` and the license `OFL.txt`. (This skill's folder is the base directory shown when the skill loads.) Run `mkdir -p ~/Library/Fonts`, copy the two `.ttf` files there, then ask the user to **quit and reopen Keynote**: Keynote only loads new or changed fonts at launch. Don't quit Keynote yourself, because the user may have unsaved decks open.

## Writing handwritten math

**In an HTML talk whose math is LaTeX** (not Keynote's drawings; see the html-slides skill), math in an aside is not typed
as text: write it as `<span class="tex hand">LaTeX</span>` in the aside, and the talk sets it with LuaLaTeX in Lemma Hand
(real fractions, limits and scripts, the font's own brackets stretched to fit, a hand-drawn root). Everything below is for
Keynote, which cannot set math in Lemma Hand.

Convert LaTeX-style math to Lemma Hand text with `lemma_math.py`, the helper script in this skill's folder. In the examples, `SKILL_DIR` stands for that folder:

```bash
python3 SKILL_DIR/lemma_math.py '\Omega(n \log^{(k)} n)'      # Ω(n log⁽ᵏ⁾ n)
python3 SKILL_DIR/lemma_math.py '\sum_{i=1}^n 2^{-i} \le 1'    # ∑ᵢ₌₁ⁿ 2⁻ⁱ ≤ 1
python3 SKILL_DIR/lemma_math.py 'n^{1/10}, \lceil k\ell/w \rceil'  # n¹ᐟ¹⁰, ⌈kℓ/w⌉
```

The script handles Greek, relations (≤ ≥ ≠ ∈ ⊆ ⇒ → …), ⌈⌉ ⌊⌋, √, ∞ and ℓ. It turns `^`/`_` into Lemma Hand's handwritten superscript/subscript characters, and `\frac{a}{b}` into `a/b`. If a character has no script form, the script prints a warning on stderr. In that case rephrase, or use one of the fallbacks below.

**Script characters available.**
- Superscripts: `⁰¹²³⁴⁵⁶⁷⁸⁹ ⁺⁻⁼⁽⁾ ᐟ` (ᐟ is a raised slash for n¹ᐟ¹⁰), plus the lowercase letters `ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ`. There is no superscript q and no capital letters.
- Subscripts: `₀₁₂₃₄₅₆₇₈₉ ₊₋₌₍₎`, plus the letters `ₐₑₒₓₕᵢⱼₖₗₘₙₚᵣₛₜᵤᵥ`. There are no subscripts for b c d f g q w y z.
- A script inside a script (e.g. e^{-δ²μ/3}) can't be made small twice. Write it on one level, `e^(−δ²μ/3)`, or use a stacked layout.

**Stacked layouts.** For a display-style sum with limits above and below, build it from separate Lemma Hand text items:
- a large `∑` at about 1.6× the aside size;
- the upper limit (`n`) centered just above it and the lower limit (`i=1`) centered just below, both at about 0.6× the aside size;
- the summand (`2⁻ⁱ ≤ 1`) to the right, vertically centered on the ∑.

For a stacked fraction, either write it inline (`n/log n`) or have the user insert a Keynote equation `\frac{\text{n}}{\text{log n}}` while the text font is Lemma Hand. Keynote draws `\text{…}` in the equation's own font, and the fraction bar is just a line, so it blends in.

**Avoid `\text{…}` exponents inside Keynote equations.** Keynote never shrinks `\text` inside `^{…}`/`_{…}`, so exponents come out full size. `\scriptstyle` has no effect, and `\small` produces an error marker. Use the Unicode script characters instead.

## Adding an aside with AppleScript

```applescript
tell application id "com.apple.Keynote"
  set d to front document
  tell slide 5 of d to set t to make new text item with properties {object text:"← the o(1) is doing a lot of work here"}
  set font of object text of t to "LemmaHand-Bold"
  set size of object text of t to 56
  set color of object text of t to {0, 30326, 47802}
  set width of t to 1250            -- wide enough for one line (see below)
  set position of t to {640, 250}   -- top-left corner, in points (slides are usually 1920×1080)
  set rotation of t to 358
end tell
```

Things to know:
- **Creating items:** use `tell slide N to make new text item …`. The form `make new text item at end of slide N` fails.
- **Alignment:** text items made by AppleScript come out center-aligned (with `km`, pass `align: "left"` instead). For a flush-left aside made by AppleScript, set the box width to the text width plus about 30 pt, and measure the text with Pillow using the real font file:
  ```bash
  python3 -c "from PIL import ImageFont; f=ImageFont.truetype('$HOME/Library/Fonts/LemmaHand-Bold.ttf', 56); print(f.getlength('← the o(1) is doing a lot of work here'))"
  ```
- **Lining items up:** to put several items on one row, center each one vertically: y = row center − (height of item)/2.
- **Colors:** Keynote colors are 16-bit RGB, `{r, g, b}` from 0 to 65535. When you read a color back it may be slightly off, so compare approximately.
- **Arrows:** Lemma Hand's `←` `→` `↑` `↓` glyphs look hand-drawn. Put them in the text rather than drawing Keynote arrow shapes.
- **Two Keynotes installed:** if both Keynote Creator Studio (Keynote 16, `com.apple.Keynote`) and the old Keynote 14.5 (`com.apple.iWork.Keynote`) are on the Mac, the bare name `application "Keynote"` can resolve to the wrong one. Address the one that has the deck by bundle id: `tell application id "com.apple.Keynote"`.
- **In Keynote 16 the keynote-edit skill's `km` is faster** and can left-align: `await H.addText(5, {text: "…", x: 640, y: 250, w: 1250, font: "LemmaHand-Bold", size: 44, color: "#0076BA", align: "left"})`. With `align: "left"` the box width no longer has to be measured.
- **Several lines:** join them with `linefeed` (never `return`) in one text item, and size the box to the widest line plus about 30 pt. Break the lines yourself; don't let the box wrap them.
- **Replacing a line of body text with an aside:** delete that paragraph from the body and add the aside as its own text item. If it was the last paragraph, also delete the body's last character, or an empty bullet stays behind. Don't rewrite the whole body: that destroys its inline equations.
- **Bringing it in on a click** needs a build, which AppleScript can't add. In Keynote 16 use the keynote-edit skill's `km`: `await H.build(t.id, "Dissolve", {duration: 0.5})`, live and without closing the deck. In Keynote 14.5 use its file round trip (`addBuild` with `apple:dissolve`). Either way the new build plays after the slide's existing builds.
- **While a slideshow is playing, the deck is locked** and `make` fails with "locked iWork document". Wait for the show to end; don't stop it.

## Check your work

Export the slide and look at it before reporting:

```applescript
tell application id "com.apple.Keynote" to export front document to POSIX file "/tmp/lemma-check" as slide images with properties {image format:PNG}
```

In Keynote 16, `km render <dir> 5` (keynote-edit skill) gives the one slide in a fraction of a second.

Check that the aside doesn't overlap formal content, nothing wraps unexpectedly, and the math reads correctly. If you see boxes or another font, a character isn't in Lemma Hand, or Keynote hasn't reloaded the font.

## Sharing decks

Keynote doesn't embed fonts. Anyone opening the deck needs Lemma Hand installed; otherwise the asides fall back to a default font. When sending the deck to someone without the font, export a PDF as well. To give them the font, send the two `.ttf` files and `OFL.txt` from this skill's `assets/` folder, or the whole skill. The OFL requires `OFL.txt` to travel with the font.
