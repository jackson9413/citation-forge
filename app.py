"""citation-forge - Flask application and REST API."""

from __future__ import annotations

import io
import os

from flask import Flask, jsonify, render_template, request, send_file

import db
import engine

BASE = os.path.dirname(os.path.abspath(__file__))
SAMPLES_DIR = os.path.join(BASE, "samples")

app = Flask(__name__, template_folder="templates", static_folder="static")


def _payload():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        data = {}
    return data


def _run_review(data):
    return engine.review_brief(
        data.get("brief", "") or "",
        style=data.get("style"),
        profile=data.get("profile"),
        doc_type=data.get("doc_type"),
    )


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/meta")
def api_meta():
    return jsonify({
        "styles": [{"id": k, "label": engine.STYLE_LABELS[k]} for k in engine.STYLES],
        "profiles": [
            {"id": k, "label": v["label"], "weights": v["weights"]}
            for k, v in engine.PROFILES.items()
        ],
        "doc_types": [
            {"id": k, "label": v["label"], "expected_refs": v["expected_refs"]}
            for k, v in engine.DOC_TYPES.items()
        ],
        "samples": [{"id": s, "label": l} for s, l in engine.samples_list()],
    })


@app.route("/api/sample/<name>")
def api_sample(name):
    safe = os.path.basename(name)
    path = os.path.join(SAMPLES_DIR, safe + ".md")
    if not os.path.isfile(path):
        return jsonify({"error": "sample not found"}), 404
    with open(path, "r", encoding="utf-8") as handle:
        brief = handle.read()
    return jsonify({"name": safe, "brief": brief})


@app.route("/api/review", methods=["POST"])
def api_review():
    review = _run_review(_payload())
    return jsonify(review)


@app.route("/api/export", methods=["POST"])
def api_export():
    data = _payload()
    review = _run_review(data)
    fmt = (data.get("format") or "markdown").lower()
    if fmt == "markdown":
        body = engine.export_markdown(review)
        name = "citation-review.md"
        mime = "text/markdown"
    elif fmt == "json":
        body = engine.export_json(review)
        name = "citation-review.json"
        mime = "application/json"
    elif fmt == "bibtex":
        body = engine.export_bibtex_review(review)
        name = "references.bib"
        mime = "application/x-bibtex"
    elif fmt == "ris":
        body = engine.export_ris_review(review)
        name = "references.ris"
        mime = "application/x-research-info-systems"
    elif fmt == "checklist":
        body = engine.export_checklist_csv(review["findings"])
        name = "citation-checklist.csv"
        mime = "text/csv"
    elif fmt == "bibliography":
        body = review["formatted_bibliography"]
        name = "bibliography.txt"
        mime = "text/plain"
    else:
        return jsonify({"error": "unknown export format"}), 400
    return send_file(
        io.BytesIO(body.encode("utf-8")),
        mimetype=mime,
        as_attachment=True,
        download_name=name,
    )


@app.route("/api/runs")
def api_runs():
    return jsonify({"runs": db.list_runs()})


@app.route("/api/runs", methods=["POST"])
def api_save_run():
    data = _payload()
    review = data.get("review") or {}
    run_id = db.save_run({
        "style": review.get("style", data.get("style", "apa7")),
        "doc_type": review.get("doc_type", data.get("doc_type", "research_paper")),
        "profile": review.get("profile", data.get("profile", "general")),
        "score": review.get("score", 0),
        "verdict": review.get("verdict", "unknown"),
        "reference_count": review.get("stats", {}).get("reference_count", 0),
        "finding_count": review.get("stats", {}).get("finding_count", 0),
        "brief": data.get("brief", ""),
        "rating": data.get("rating"),
        "notes": data.get("notes", ""),
    })
    return jsonify({"id": run_id, "runs": db.list_runs()})


@app.route("/api/runs/<int:run_id>/rating", methods=["POST"])
def api_rate_run(run_id):
    data = _payload()
    row = db.rate_run(run_id, rating=data.get("rating"), notes=data.get("notes"))
    if row is None:
        return jsonify({"error": "run not found"}), 404
    return jsonify({"run": row, "runs": db.list_runs()})


@app.route("/api/runs/<int:run_id>", methods=["DELETE"])
def api_delete_run(run_id):
    db.delete_run(run_id)
    return jsonify({"runs": db.list_runs()})


@app.route("/api/health")
def api_health():
    return jsonify({"status": "ok", "app": "citation-forge"})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
