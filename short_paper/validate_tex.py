"""Static checks on the generated LaTeX, for when no TeX toolchain is present.

Run:  .venv/bin/python -m short_paper.validate_tex

Checks performed:
  1. non-ASCII characters (pdflatex chokes on undeclared ones)
  2. balanced braces
  3. balanced math delimiters \\( \\)
  4. every \\includegraphics target exists on disk
  5. every \\cite key is defined in references.bib
  6. unescaped % _ & # $ in text mode (heuristic)
  7. required environments are closed
"""
from __future__ import annotations

import collections
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEX = HERE / "short_paper.tex"
BIB = HERE / "references.bib"


def main() -> int:
    s = TEX.read_text()
    fails: list[str] = []
    warns: list[str] = []

    # 1 ---------------------------------------------------------- non-ASCII
    bad = collections.Counter(ch for ch in s if ord(ch) > 127)
    if bad:
        detail = ", ".join(f"U+{ord(c):04X} {c!r} x{n}"
                           for c, n in bad.most_common())
        fails.append(f"non-ASCII characters present: {detail}")
    else:
        print("  ok  no non-ASCII characters")

    # 2 ------------------------------------------------------------- braces
    depth = 0
    for i, ch in enumerate(s):
        if ch == "{" and (i == 0 or s[i - 1] != "\\"):
            depth += 1
        elif ch == "}" and (i == 0 or s[i - 1] != "\\"):
            depth -= 1
            if depth < 0:
                fails.append(f"unbalanced closing brace at offset {i}")
                break
    if depth > 0:
        fails.append(f"{depth} unclosed brace(s)")
    elif depth == 0:
        print("  ok  braces balanced")

    # 3 --------------------------------------------------------- math spans
    n_open, n_close = s.count(r"\("), s.count(r"\)")
    if n_open != n_close:
        fails.append(rf"math spans unbalanced: {n_open} \( vs {n_close} \)")
    else:
        print(rf"  ok  math spans balanced ({n_open} pairs)")

    # 4 ---------------------------------------------------------- graphics
    figs = re.findall(r"\\includegraphics\[[^\]]*\]\{([^}]*)\}", s)
    missing = [f for f in figs if not (HERE / f).exists()]
    if missing:
        fails.append(f"missing figure files: {missing}")
    else:
        print(f"  ok  all {len(figs)} figure file(s) present")

    # 5 -------------------------------------------------------------- cites
    keys = set()
    for m in re.finditer(r"\\cite\{([^}]*)\}", s):
        keys.update(k.strip() for k in m.group(1).split(","))
    defined = set(re.findall(r"@misc\{([^,]+),", BIB.read_text()))
    undef = keys - defined
    if undef:
        fails.append(f"cited but not in references.bib: {sorted(undef)}")
    else:
        print(f"  ok  all {len(keys)} cite key(s) defined in references.bib")
    unused = defined - keys
    if unused:
        warns.append(f"in references.bib but never cited: {sorted(unused)}")

    # 6 ------------------------------------------- unescaped specials (rough)
    probe = s
    probe = re.sub(r"(?m)^\s*%.*$", " ", probe)               # comments
    probe = re.sub(r"\\\(.*?\\\)", " ", probe, flags=re.S)    # inline math
    probe = re.sub(r"\\begin\{equation\*?\}.*?\\end\{equation\*?\}", " ",
                   probe, flags=re.S)
    probe = re.sub(r"\\texttt\{[^}]*\}", " ", probe)
    probe = re.sub(r"\\url\{[^}]*\}", " ", probe)
    # tabular bodies: & is the column separator there, not an error
    probe = re.sub(r"\\begin\{tabular\}.*?\\end\{tabular\}", " ", probe,
                   flags=re.S)
    # includegraphics / label / ref arguments may legitimately hold _
    probe = re.sub(r"\\includegraphics(\[[^\]]*\])?\{[^}]*\}", " ", probe)
    probe = re.sub(r"\\(label|ref|cite|bibliography|bibliographystyle)"
                   r"\{[^}]*\}", " ", probe)
    probe = probe.replace(r"\%", " ").replace(r"\_", " ")     # correctly escaped
    probe = probe.replace(r"\&", " ").replace(r"\#", " ")
    probe = probe.replace(r"\$", " ")
    probe = re.sub(r"\\[a-zA-Z]+", " ", probe)                # command names
    for ch, name in [("%", "percent"), ("_", "underscore"), ("&", "ampersand"),
                     ("#", "hash")]:
        hits = [m.start() for m in re.finditer(re.escape(ch), probe)]
        if hits:
            ctx = probe[max(0, hits[0] - 45):hits[0] + 45].replace("\n", " ")
            warns.append(f"possible unescaped {name} ({len(hits)}x), "
                         f"first context: ...{ctx.strip()}...")

    # 7 ------------------------------------------------------- environments
    for env in ["document", "abstract", "table", "figure", "itemize",
                "enumerate", "proposition", "proof", "tcolorbox", "tabular"]:
        nb = len(re.findall(r"\\begin\{" + env + r"\}", s))
        ne = len(re.findall(r"\\end\{" + env + r"\}", s))
        if nb != ne:
            fails.append(f"environment {env}: {nb} begin vs {ne} end")
    if not any("environment" in f for f in fails):
        print("  ok  all environments balanced")

    # ------------------------------------------------------------- verdict
    print()
    for w in warns:
        print(f"  WARN  {w}")
    if fails:
        print()
        for f in fails:
            print(f"  FAIL  {f}")
        print(f"\n{len(fails)} problem(s) found")
        return 1
    print("\nLaTeX passes all static checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
