"""citation-forge command line interface.

    python3 cli.py --sample apa_clean --format markdown
    python3 cli.py --brief my-list.txt --style mla9 --format fixes
    cat my-list.txt | python3 cli.py --format json
"""

from __future__ import annotations

import argparse
import os
import sys

import db
import engine

SAMPLES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples")


def read_sample(name):
    path = os.path.join(SAMPLES_DIR, os.path.basename(name) + ".md")
    if not os.path.isfile(path):
        raise SystemExit("sample not found: " + name)
    with open(path, "r", encoding="utf-8") as handle:
        return handle.read()


def build_parser():
    parser = argparse.ArgumentParser(
        prog="citation-forge",
        description="Review a reference list and its in-text citations.",
    )
    parser.add_argument("--brief", help="path to a brief file")
    parser.add_argument("--sample", help="name of a built in sample")
    parser.add_argument("--style", help="apa7, mla9, chicago17, ieee, harvard")
    parser.add_argument("--profile", help="review profile id")
    parser.add_argument("--doc-type", dest="doc_type", help="document type id")
    parser.add_argument(
        "--format",
        default="markdown",
        choices=["markdown", "json", "fixes", "bibtex", "ris", "csv", "bibliography"],
    )
    parser.add_argument("--save", action="store_true", help="save the run to the SQLite log")
    parser.add_argument("--rating", type=int, default=None, choices=[1, 2, 3, 4, 5])
    parser.add_argument("--notes", default="", help="notes stored with a saved run")
    parser.add_argument("--list-samples", action="store_true")
    return parser


def render_fixes(review):
    lines = []
    for i, step in enumerate(review["fix_plan"], 1):
        lines.append(
            str(i) + ". [" + step["severity"] + "] " + step["title"]
            + " (+" + str(step["gain"]) + " points)"
        )
        lines.append("   fix: " + step["fix"])
        if step["evidence"]:
            lines.append("   evidence: " + " ".join(str(step["evidence"]).split())[:160])
    if not lines:
        lines.append("Nothing to fix.")
    return chr(10).join(lines)


def main(argv=None):
    args = build_parser().parse_args(argv)

    if args.list_samples:
        for name, label in engine.samples_list():
            print(name + "  -  " + label)
        return 0

    if args.sample:
        brief = read_sample(args.sample)
    elif args.brief:
        with open(args.brief, "r", encoding="utf-8") as handle:
            brief = handle.read()
    else:
        brief = sys.stdin.read()

    review = engine.review_brief(
        brief,
        style=args.style,
        profile=args.profile,
        doc_type=args.doc_type,
    )

    fmt = args.format
    if fmt == "markdown":
        output = engine.export_markdown(review)
    elif fmt == "json":
        output = engine.export_json(review)
    elif fmt == "fixes":
        output = render_fixes(review)
    elif fmt == "bibtex":
        output = engine.export_bibtex_review(review)
    elif fmt == "ris":
        output = engine.export_ris_review(review)
    elif fmt == "csv":
        output = engine.export_checklist_csv(review["findings"])
    else:
        output = review["formatted_bibliography"]

    print(output)

    if args.save:
        run_id = db.save_run({
            "style": review["style"],
            "doc_type": review["doc_type"],
            "profile": review["profile"],
            "score": review["score"],
            "verdict": review["verdict"],
            "reference_count": review["stats"]["reference_count"],
            "finding_count": review["stats"]["finding_count"],
            "brief": brief,
            "rating": args.rating,
            "notes": args.notes,
        })
        print("saved run #" + str(run_id), file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
