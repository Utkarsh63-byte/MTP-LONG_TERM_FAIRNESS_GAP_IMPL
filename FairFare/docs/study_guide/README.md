# FairFare study guide (Hinglish)

`FairFare_Study_Guide_Hinglish.pdf` explains the whole project in simple Hinglish:
the thesis and the base paper, the tech stack, the architecture, every dispatch
rule with its formula, pseudo-code, a worked example and the offline numbers,
the live engine, every API call and WebSocket message (sequence diagrams), the
frontend, the screens, the tests, the commands, a viva drill and a glossary.

Every number is read or computed from the project when the guide is built:
`data/results/*/methods.csv`, `data/models/*`, `data/bundles/*/meta.json`, the
Learn content (`fairfare.algorithms.learn.build_learn`), the rule registry, the
live-engine constants and the thesis tables in `../outputs` (read-only).

## Rebuild

```sh
cd FairFare
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python docs/study_guide/build.py            # HTML + PDF
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python docs/study_guide/build.py --html-only
```

The PDF is printed by headless Google Chrome (`/Applications/Google Chrome.app`)
through the DevTools protocol: A4 pages, page numbers, a bookmark outline and a
tagged PDF. The Inter font is embedded from `frontend/node_modules`; screenshots
come from `docs/screenshots/`.

## Files

| file | what it does |
|---|---|
| `build.py` | builds the HTML (cover, contents, chapters) and prints the PDF |
| `facts.py` | loads every number from the project; number formatting |
| `markup.py` | small HTML builders (boxes, formulas, tables, code) |
| `diagrams.py` | inline SVG: sequence diagrams, box diagrams, bar chart, timelines |
| `printer.py` | Chrome DevTools `Page.printToPDF` |
| `part1.py` ... `part5.py` | the 18 chapters |
| `style.css` | A4 print layout |
