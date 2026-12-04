# citation-forge

A local-first reference list and citation integrity workbench.

Paste your bibliography (and, optionally, the citations from your paper). citation-forge parses every
entry, checks it against the rules of the style you picked, checks the two halves against each other,
scores the result out of 100 across five axes, and hands back a rebuilt bibliography in the right format.

It is the tool you wish you had 20 minutes before submitting an essay.

## Why it matters

Every student, researcher, TA and journal author hits the same wall: the reference list is wrong, but the
error is always somewhere slightly different. A missing issue number. An "et al." that belongs in the text,
not in the list. A citation in the body that never made it into the bibliography. A DOI written as a bare
string that nobody can click. The style guide says to fix it, but it never says which of the 40 entries is
the problem.

citation-forge does the mechanical pass so you can spend the time on the argument:

- Every entry is parsed into fields (authors, year, title, container, volume, issue, pages, DOI, URL).
- Around 50 rules run across five axes, and each finding carries the exact text that triggered it,
  why it matters, and the concrete edit that fixes it.
- The in-text citations and the reference list are reconciled in both directions: citations with no
  reference, references that are never cited, and years that disagree.
- The bibliography is rebuilt from the parsed fields in the target style, so a messy list becomes a
  clean one.
- Nothing leaves your machine. No API keys, no network calls, no LLM.

## Quick start

~~~
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python3 app.py          # web UI on http://127.0.0.1:5000
~~~

Or use the command line:

~~~
python3 cli.py --list-samples
python3 cli.py --sample apa_clean --format markdown
python3 cli.py --sample apa_messy --format fixes
python3 cli.py --brief my-bibliography.txt --style mla9 --format bibtex
cat my-bibliography.txt | python3 cli.py --format json
~~~

## The brief format

Three optional blocks. Everything also works with the dropdowns in the UI.

~~~
[Meta]
Style: apa7
Doc type: research paper
Expected references: 12

[In-text]
(Alvarez, 2023)
(Chen & Okafor, 2022)
(Delgado et al., 2024)

[References]
Alvarez, M. (2023). Remote work and city planning. Journal of Urban Affairs, 45(2), 118-137. https://doi.org/10.1234/jua.2023.0145
Chen, L., & Okafor, N. (2022). Commute satisfaction after hybrid work mandates. Transport Research Part A, 158(3), 44-59. https://doi.org/10.1234/tra.2022.0088
Delgado, R., Weber, K., & Novak, P. (2024). Telemedicine uptake in rural counties. Health Services Research, 59(1), 12-29. https://doi.org/10.1234/hsr.2024.0112
~~~

The [In-text] block is optional, but it is where the two-way checks come from. Without it the tool still
reviews style, structure and quality, and says so in the notes.

## The scorecard

Five axes, weighted by the review profile you choose:

| Axis | What it measures | General weight |
| --- | --- | --- |
| Structure and consistency | Is every entry a well formed, complete reference? | 20% |
| Style compliance | Does the list follow the rules of the chosen style? | 25% |
| Citation integrity | Do the in-text citations and the reference list agree? | 25% |
| Source quality | Are the sources findable, current and scholarly? | 15% |
| Completeness | Does the list carry everything a reader needs? | 15% |

Five review profiles re-weight those axes: general, student essay, journal submission, literature review,
humanities / MLA.

### Structural caps

A list cannot score well by skipping the hard part, so hard failures cap the axes and the total:

- An in-text citation with no reference entry caps citation integrity at 40 and the review at 55.
- Duplicate reference entries cap structure at 35 and the review at 48.
- A reference with no year caps completeness at 45 and the review at 60.
- "et al." inside the reference list caps style at 45 and the review at 72.
- References that are never cited cap integrity at 55 and the review at 72.
- A numbered list in an author-date style caps style at 40 and the review at 58.
- No references at all scores 0.

### Verdict bands

| Score | Verdict |
| --- | --- |
| 90-100 | Citation ready |
| 75-89 | Minor fixes needed |
| 60-74 | Needs attention |
| 40-59 | Needs work |
| 0-39 | Not citation ready |

## What the rules look for

**Structure** - entries too short to be references, missing year, missing author, missing title, no
container or publisher, dangling trailing punctuation, numbering that is not consecutive (IEEE), numbered
entries in an author-date list, a list that is not in alphabetical order, the same source listed twice,
two different works claiming the same author and year and outlet.

**Style** - the year not in parentheses, "and" where the style wants "&", "et al." in the reference list,
"Retrieved from" in APA 7 or Chicago 17, a missing issue number, a book with no publisher, a publisher
location in APA 7, an unquoted title in MLA / Chicago / IEEE, a missing "vol." or "pp." or month in IEEE,
a missing access date in MLA, a DOI that is not written as a link, a DOI and a conflicting URL together,
a malformed DOI, a title in block capitals, a journal name in lower case.

**Citation integrity** - a citation with no reference entry (critical), a reference that is never cited,
a year that disagrees between the text and the list, a year suffix that disagrees, an author that does not
appear in the list, a citation number with no entry, the same citation repeated.

**Quality** - a literature base that is mostly more than ten years old, journal articles with no DOI at
all, more than half the sources being web pages, Wikipedia used as a source, a reference list dominated by
one journal or publisher, a web source with no URL.

**Completeness** - fewer references than the document type expects, online sources with no access date,
journal articles with no page range, no journal name, no volume number.

## Exports

- **Markdown** - the whole review: score, axes, caps, findings, fix plan, rebuilt bibliography.
- **JSON** - the same thing for scripts.
- **BibTeX** - the parsed references as a .bib file.
- **RIS** - the parsed references as a .ris file.
- **CSV** - the findings as a checklist you can hand to a co-author.
- **Plain text** - just the rebuilt bibliography, for pasting into your document.

## REST API

~~~
GET  /api/meta                 styles, profiles, document types, sample names
GET  /api/sample/<name>        a built in sample brief
POST /api/review               {brief, style, profile, doc_type} -> full review
POST /api/export               {brief, format} -> a downloadable file
GET  /api/runs                 the saved run log
POST /api/runs                 save a run
POST /api/runs/<id>/rating     rate a run 1-5 and add notes
DELETE /api/runs/<id>          delete a run
GET  /api/health
~~~

~~~
curl -s localhost:5000/api/review \
  -H 'Content-Type: application/json' \
  -d '{"brief":"[References]\nSmith, J. (2020). Work. Journal, 1(1), 1-2.","style":"apa7"}' | jq .score
~~~

## Built in samples

~~~
python3 -m unittest discover -s tests
~~~

| Sample | Score | What it shows |
| --- | --- | --- |
| apa_clean | 100.0 | A clean APA 7 list. Zero findings. |
| apa_messy | 48.0 | Mixed styles, a duplicate, an orphan citation, a year missing, a numbered list. |
| mla_humanities | 72.0 | MLA 9 literature essay with uncited sources and an unquoted title. |
| ieee_engineering | 55.0 | IEEE with a numbering gap, a citation that points at nothing, missing months. |
| harvard_thesis | 93.5 | Harvard with "and" instead of "&" and a thin source base. |
| chicago_history | 97.5 | Chicago 17 with a dated "Retrieved from". |

## Layout

~~~
engine.py          the whole analysis engine: parsing, rules, scorecard, formatting, exports
app.py             Flask application and REST API
db.py              SQLite run log
cli.py             command line interface
templates/         dark single page UI
static/            app.js and style.css
samples/           six worked briefs
tests/             64 tests (engine + API + frontend contract)
~~~

## Privacy

Everything runs locally. The engine imports nothing but the Python standard library, makes no network
calls and uses no model. Your drafts never leave the machine.

## License

MIT

