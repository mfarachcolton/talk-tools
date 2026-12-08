#!/usr/bin/env python3
"""Convert light LaTeX math into plain Unicode text for the Lemma Hand font.

    python3 lemma_math.py 'O(n^{1/10} \\log^2 n)'      ->  O(n¹ᐟ¹⁰ log² n)
    python3 lemma_math.py '\\sum_{i=1}^n 2^{-i} \\le 1'  ->  ∑ᵢ₌₁ⁿ 2⁻ⁱ ≤ 1

Exponents and indices become Lemma Hand's handwritten superscript/subscript
characters. If a script contains a character that has no superscript/subscript
form, the script is kept as ^(...) / _(...) and a warning goes to stderr.
"""
import re
import sys

SUP = dict(zip("0123456789+-=()in", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁱⁿ"))
SUP.update({"−": "⁻", "/": "ᐟ", " ": " "})
SUP.update(dict(zip("abcdefghjklmoprstuvwxyz", "ᵃᵇᶜᵈᵉᶠᵍʰʲᵏˡᵐᵒᵖʳˢᵗᵘᵛʷˣʸᶻ")))
SUB = dict(zip("0123456789+-=()", "₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎"))
SUB.update({"−": "₋", " ": " "})
SUB.update(dict(zip("aeoxhklmnpstijruv", "ₐₑₒₓₕₖₗₘₙₚₛₜᵢⱼᵣᵤᵥ")))

CMDS = {
    # Greek
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε",
    "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "θ", "iota": "ι", "kappa": "κ",
    "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ",
    "tau": "τ", "upsilon": "υ", "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π",
    "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
    # relations and logic
    "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠", "approx": "≈",
    "equiv": "≡", "sim": "~", "in": "∈", "notin": "∉", "subseteq": "⊆", "subset": "⊂",
    "supseteq": "⊇", "supset": "⊃", "cup": "∪", "cap": "∩", "emptyset": "∅", "setminus": "\\",
    "forall": "∀", "exists": "∃", "neg": "¬", "land": "∧", "lor": "∨", "wedge": "∧", "vee": "∨",
    "to": "→", "rightarrow": "→", "leftarrow": "←", "Rightarrow": "⇒", "implies": "⇒",
    "Leftrightarrow": "⇔", "iff": "⇔", "mapsto": "↦",
    # operators and misc
    "sum": "∑", "prod": "∏", "int": "∫", "partial": "∂", "nabla": "∇", "infty": "∞",
    "pm": "±", "times": "×", "cdot": "·", "circ": "∘", "ell": "ℓ", "dots": "…", "ldots": "…",
    "cdots": "⋯", "lceil": "⌈", "rceil": "⌉", "lfloor": "⌊", "rfloor": "⌋", "langle": "⟨",
    "rangle": "⟩", "mid": "|", "{": "{", "}": "}", "%": "%", "#": "#", "&": "&", "_": "_",
    # spacing
    ",": " ", ";": " ", ":": " ", "!": "", "quad": "\x00\x00", "qquad": "\x00\x00\x00", " ": " ",
    # named functions
    "log": "log", "lg": "lg", "ln": "ln", "exp": "exp", "max": "max", "min": "min",
    "Pr": "Pr", "E": "E", "poly": "poly", "polylog": "polylog", "sin": "sin", "cos": "cos",
    # sizing commands are dropped
    "left": "", "right": "", "big": "", "Big": "", "bigl": "", "bigr": "",
}
WRAPPERS = {"text", "mathrm", "mathit", "mathbf", "textbf", "textit", "operatorname", "mathsf", "mbox"}
RELS = set("≤≥≠≈≡∈∉⊆⊂⊇⊃∪∩→←⇒⇔↦×·±")


def group(s, i):
    """Return (content, next_index) for a {group} or a single token starting at i."""
    while i < len(s) and s[i] == " ":
        i += 1
    if i < len(s) and s[i] == "{":
        depth, j = 1, i + 1
        while j < len(s) and depth:
            depth += {"{": 1, "}": -1}.get(s[j], 0)
            j += 1
        return s[i + 1:j - 1], j
    if i < len(s) and s[i] == "\\":
        m = re.match(r"\\([A-Za-z]+|.)", s[i:])
        return m.group(0), i + len(m.group(0))
    return s[i:i + 1], i + 1


def script(text, table, mark):
    if all(c in table for c in text):
        return "".join(table[c] for c in text)
    print(f"lemma_math: no {'super' if mark == '^' else 'sub'}script form for some of {text!r}; kept as {mark}(...)",
          file=sys.stderr)
    return f"{mark}({text})" if len(text) > 1 else mark + text


def convert(s):
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+|.)", s[i:])
            name, i = m.group(1), i + len(m.group(0))
            if name in WRAPPERS:
                body, i = group(s, i)
                out.append(body if name in ("text", "mbox", "textbf", "textit") else convert(body))
            elif name == "frac":
                a, i = group(s, i)
                b, i = group(s, i)
                a, b = convert(a), convert(b)
                wrap = lambda t: f"({t})" if re.search(r"[+\-−]", t.strip()) else t
                out.append(f"{wrap(a)}/{wrap(b)}")
            elif name == "sqrt":
                body, i = group(s, i)
                body = convert(body)
                out.append("√" + (body if len(body) == 1 else f"({body})"))
            elif name in CMDS:
                val = CMDS[name]
                if name.isalpha():                      # TeX ignores spaces after a control word
                    while i < len(s) and s[i] == " ":
                        i += 1
                if val in RELS:
                    val = f" {val} "
                out.append(val)
                # a named function such as \log is followed by a space before its argument
                if val.isalpha() and len(val) > 1 and i < len(s) and (s[i].isalnum() or s[i] == "\\"):
                    out.append(" ")
            else:
                print(f"lemma_math: unknown command \\{name}; kept as text", file=sys.stderr)
                out.append(name)
        elif c in "^_":
            body, i = group(s, i + 1)
            body = convert(body).replace("-", "−")
            out.append(script(body, SUP if c == "^" else SUB, c))
        elif c in "{}":
            i += 1
        elif c == "-":
            out.append("−")
            i += 1
        elif c == "~":
            out.append(" ")
            i += 1
        else:
            out.append(c)
            i += 1
    text = re.sub(r" {2,}", " ", "".join(out))
    text = re.sub(r"([⌈⌊⟨(\[]) ", r"\1", text)
    text = re.sub(r" ([⌉⌋⟩)\]])", r"\1", text)
    return text.replace("\x00", " ").strip()


if __name__ == "__main__":
    src = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else sys.stdin.read()
    print(convert(src.strip().strip("$")))
