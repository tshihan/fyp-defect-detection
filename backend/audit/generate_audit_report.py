"""PDF audit report across the whole pipeline.

Sections:
  1. Summary                — what the pipeline has processed, current model per domain
  2. Model versions         — test scores of every version (fixed test split)
  3. Retraining             — every run, v1 vs control vs new model (charts), promotion checks
  4. Annotator audit trail  — who reviewed what, when, how, and what changed
  5. Detection log          — every inspection run and the defect classes found

Usage (from the repo root, main .venv — needs matplotlib and fpdf2):
  .venv/bin/python -m backend.audit.generate_audit_report [--output DIR]
"""
import argparse
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from fpdf import FPDF  # noqa: E402

from backend.audit.audit_data import (  # noqa: E402
    latest_comparison,
    load_audit_trail,
    load_detection_log,
    load_model_history,
)
from backend.dataset_config import AUDIT_REPORTS_DIR as REPORTS_DIR  # noqa: E402

# Categorical palette (validated: CVD-safe on a light surface; aqua < 3:1 so bars carry value labels)
SERIES = [("v1 (base)", "#2a78d6"), ("Control (no corrections)", "#eb6834"), ("New model (with corrections)", "#1baf7a")]
INK, INK_MUTED, GRID = "#1f1f1e", "#6b6a64", "#e4e3df"
METRICS = [("mAP50_95", "mAP@50-95"), ("mAP50", "mAP@50"), ("precision", "Precision"), ("recall", "Recall")]


def _ascii(text):
    """Core PDF fonts are Latin-1 only."""
    return (str(text).replace("→", "->").replace("≥", ">=").replace("≤", "<=").replace("—", "-")
            .replace("–", "-").replace("…", "...").replace("✅", "").replace("❌", "")
            .encode("latin-1", "replace").decode("latin-1"))


# ── Charts ─────────────────────────────────────────────────────────────────────
def _grouped_bars(ax, categories, series_values, ylabel):
    """series_values: list of (label, color, [values or None per category])."""
    present = [s for s in series_values if any(v is not None for v in s[2])]
    n = len(present)
    width = 0.8 / max(n, 1)
    for i, (label, color, values) in enumerate(present):
        xs = [c + (i - (n - 1) / 2) * width for c in range(len(categories))]
        ys = [v if v is not None else 0 for v in values]
        bars = ax.bar(xs, ys, width * 0.9, color=color, label=label, edgecolor="white", linewidth=1, zorder=3)
        for bar, v in zip(bars, values, strict=False):
            if v is not None:
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.01, f"{v:.3f}",
                        ha="center", va="bottom", fontsize=6.5, color=INK_MUTED, rotation=90)
    ax.set_xticks(range(len(categories)), categories, fontsize=8, color=INK)
    ax.set_ylim(0, 1.15)
    ax.set_ylabel(ylabel, fontsize=8, color=INK_MUTED)
    ax.tick_params(axis="y", labelsize=7, colors=INK_MUTED, length=0)
    ax.tick_params(axis="x", length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.6, zorder=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.legend(fontsize=7, frameon=False, loc="upper left", ncol=n)


def comparison_chart(comp, path):
    fig, ax = plt.subplots(figsize=(7.2, 3.0), dpi=200)
    series = [(label, color, [comp[key][m] if comp[key] else None for m, _ in METRICS])
              for (label, color), key in zip(SERIES, ("base", "control", "new"), strict=False)]
    _grouped_bars(ax, [label for _, label in METRICS], series, "Score on fixed test split")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def per_class_chart(comp, path):
    classes = list(comp["base"]["per_class_AP50"])
    fig, ax = plt.subplots(figsize=(7.2, 3.0), dpi=200)
    series = [(label, color, [comp[key]["per_class_AP50"].get(c) if comp[key] else None for c in classes])
              for (label, color), key in zip(SERIES, ("base", "control", "new"), strict=False)]
    _grouped_bars(ax, [c.replace("_", " ") for c in classes], series, "AP@50 per class")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


# ── PDF helpers ────────────────────────────────────────────────────────────────
class _AuditPDF(FPDF):
    def __init__(self):
        super().__init__()
        self.set_auto_page_break(auto=True, margin=15)
        self.generated = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def header(self):
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(130, 130, 130)
        self.cell(0, 8, "Industrial Defect Detection - Pipeline Audit Report", align="C")
        self.ln(2)
        self.set_draw_color(210, 210, 210)
        self.line(10, self.get_y(), 200, self.get_y())
        self.ln(4)
        self.set_text_color(30, 30, 30)

    def footer(self):
        self.set_y(-15)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(150, 150, 150)
        self.cell(0, 10, f"Page {self.page_no()} | Generated: {self.generated}", align="C")

    def section(self, title):
        self.ln(3)
        self.set_font("Helvetica", "B", 13)
        self.set_text_color(30, 30, 30)
        self.cell(0, 8, _ascii(title), new_x="LMARGIN", new_y="NEXT")
        self.ln(1)

    def note(self, text, size=8.5):
        self.set_font("Helvetica", "", size)
        self.set_text_color(90, 90, 90)
        self.multi_cell(0, 4.5, _ascii(text), new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(30, 30, 30)
        self.ln(1)

    def table(self, cols, rows, size=7.5):
        """cols: list of (header, width, align). Header repeats after page breaks."""
        def head():
            self.set_fill_color(235, 235, 235)
            self.set_font("Helvetica", "B", size)
            for label, width, _ in cols:
                self.cell(width, 6, _ascii(label), border=1, fill=True, align="C")
            self.ln()
            self.set_font("Helvetica", "", size)

        head()
        for row in rows:
            if self.get_y() > self.h - 22:
                self.add_page()
                head()
            for (_, width, align), value in zip(cols, row, strict=False):
                text = _ascii("" if value is None else value)
                while text and self.get_string_width(text) > width - 2:
                    text = text[:-2] + "~"
                self.cell(width, 5, text, border=1, align=align)
            self.ln()
        self.ln(2)


def _f(v, digits=4):
    return "-" if v is None else f"{v:.{digits}f}"


def _delta(a, b):
    return "-" if a is None or b is None else f"{b - a:+.4f}"


# ── Report ─────────────────────────────────────────────────────────────────────
def generate_audit_report(output_dir=None):
    output_dir = Path(output_dir) if output_dir else REPORTS_DIR
    output_dir.mkdir(parents=True, exist_ok=True)
    runs, detections, images = load_detection_log()
    trail = load_audit_trail()
    versions, model_runs = load_model_history()
    tmp = Path(tempfile.mkdtemp())

    pdf = _AuditPDF()
    pdf.set_margins(10, 15, 10)

    # 1. Summary ──────────────────────────────────────────────────────────────────
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 22)
    pdf.ln(10)
    pdf.cell(0, 12, "Pipeline Audit Report", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 12)
    pdf.set_text_color(90, 90, 90)
    pdf.cell(0, 7, "Inference, human-in-the-loop review and model retraining", align="C",
             new_x="LMARGIN", new_y="NEXT")
    pdf.ln(8)
    current = {v["domain"]: v["file"] for v in versions if v["current"]}
    summary = [
        ("Generated", pdf.generated),
        ("Module 1 runs", f"{len(runs)}  ({min(r['run_time'] for r in runs)[:10]} to "
                          f"{max(r['run_time'] for r in runs)[:10]})" if runs else "0"),
        ("Images inspected", str(len(images))),
        ("Defects detected", str(len(detections))),
        ("Images flagged for review", str(sum(r["flagged"] for r in runs))),
        ("Images reviewed", f"{len(trail)}  ({sum(not t['unchanged'] for t in trail)} corrected)"),
        ("Model versions", str(len(versions))),
        ("Retraining runs", f"{sum(r['kind'] == 'retrain' for r in model_runs)} retrain, "
                            f"{sum(r['kind'] == 'control' for r in model_runs)} control"),
        ("Current models", ", ".join(f"{d}: {f}" for d, f in current.items()) or "v1 (no registry yet)"),
    ]
    pdf.table([("Item", 60, "L"), ("Value", 130, "L")], summary, size=9)
    pdf.note("All model scores in this report are measured on each dataset's fixed test split, which is "
             "never used for training. Times from Label Studio are UTC.")

    # 2. Model versions ───────────────────────────────────────────────────────────
    pdf.section("2. Model versions")
    if versions:
        pdf.table(
            [("Domain", 16, "L"), ("Ver.", 11, "C"), ("File", 30, "L"), ("Current", 15, "C"),
             ("mAP50-95", 18, "R"), ("mAP50", 16, "R"), ("Precision", 18, "R"), ("Recall", 16, "R"),
             ("Source", 50, "L")],
            [(v["domain"], v["version"], v["file"], "yes" if v["current"] else "", _f(v["mAP50_95"]),
              _f(v["mAP50"]), _f(v["precision"]), _f(v["recall"]), v["source"]) for v in versions])
        benched = [v for v in versions if v["latency_ms"] is not None]
        if benched:
            pdf.set_font("Helvetica", "B", 9)
            pdf.cell(0, 6, "Speed and suggested confidence threshold", new_x="LMARGIN", new_y="NEXT")
            pdf.table(
                [("Domain", 16, "L"), ("Ver.", 11, "C"), ("ms/image", 18, "R"), ("p95 ms", 16, "R"),
                 ("img/s", 14, "R"), ("Measured on", 45, "L"), ("Sugg. conf", 18, "R"), ("F1", 14, "R"),
                 ("Prec.", 14, "R"), ("Recall", 14, "R")],
                [(v["domain"], v["version"], _f(v["latency_ms"], 1), _f(v["latency_p95_ms"], 1),
                  _f(v["images_per_s"], 1), v["latency_machine"], _f(v["suggested_conf"], 3),
                  _f(v["suggested_f1"]), _f(v["suggested_precision"]), _f(v["suggested_recall"]))
                 for v in benched], size=7)
            pdf.note("Speed: median time per image for Module 1's steps (read image, preprocessing, model) on "
                     "test images after 5 warm-up images, on the device the app uses. Suggested threshold: the "
                     "confidence with the best F1 (balance of precision and recall) on the validation split "
                     "minus the production pool - never the test split. The app slider uses it rounded to 0.05.")
        for v in versions:
            pipe = v.get("pipeline")
            if not (v["current"] and pipe):
                continue
            pdf.set_font("Helvetica", "B", 9)
            pdf.cell(0, 6, f"End-to-end latency vs requirement (<= {pipe['total_budget_s']:.0f} s per image) - "
                           f"{v['domain']} {v['file']}", new_x="LMARGIN", new_y="NEXT")
            rows = [(s["stage"], f"<= {s['budget_s']} s" if s["budget_s"] else "-",
                     _f(s["median_ms"], 1) if s["measured"] else "not measured",
                     _f(s["p95_ms"], 1) if s["measured"] else "-",
                     "-" if s["passed"] is None else ("PASS" if s["passed"] else "FAIL"))
                    for s in pipe["stages"]]
            rows.append(("TOTAL per image", f"<= {pipe['total_budget_s']} s", _f(pipe["total_median_ms"], 1),
                         _f(pipe["total_p95_ms"], 1),
                         ("PASS" if pipe["passed"] else "FAIL") if pipe["complete"] else "INCOMPLETE"))
            rows.append((f"PDF report ({pipe['pdf_report_images']} images, whole batch)", "-",
                         f"{pipe['pdf_report_s'] * 1000:.0f} total" if pipe["pdf_report_s"] is not None else "-",
                         "-", "-"))
            pdf.table([("Stage", 70, "L"), ("Budget", 25, "C"), ("Median ms", 30, "R"), ("p95 ms", 30, "R"),
                       ("Result", 25, "C")], rows, size=7.5)
        if any(v.get("pipeline") for v in versions):
            pdf.note("Budgets from the FYP1 non-functional requirement: raw input to Label Studio confirmation "
                     "<= 5 s per image. Each stage is timed per image on 50 test images (after 5 warm-up "
                     "images) with the same code as Modules 1 and 2; the Label Studio export imports one task "
                     "per image into a temporary project that is deleted afterwards. A stage passes if its "
                     "p95 (95% of images faster) is within budget.")
    else:
        pdf.note("No retraining has run yet, so only the original v1 models exist.")

    # 3. Retraining ───────────────────────────────────────────────────────────────
    pdf.section("3. Retraining runs")
    if model_runs:
        pdf.table(
            [("Domain", 14, "L"), ("Run", 50, "L"), ("Type", 14, "L"), ("Base", 24, "L"), ("Ep.", 8, "C"),
             ("Corr.", 10, "C"), ("mAP50-95", 30, "C"), ("mAP50", 30, "C"), ("Result", 10, "C")],
            [(r["domain"], r["run"], r["kind"], r["base_model"], r["epochs"], r["corrections_used"],
              f"{_f(r['base_mAP50_95'], 3)} -> {_f(r['new_mAP50_95'], 3)}",
              f"{_f(r['base_mAP50'], 3)} -> {_f(r['new_mAP50'], 3)}",
              "-" if r["kind"] == "control" else ("kept" if r["promoted"] else "no"))
             for r in model_runs], size=7)
        for domain in sorted({r["domain"] for r in model_runs}):
            comp = latest_comparison(model_runs, domain)
            if not comp:
                continue
            run = comp["run"]
            pdf.add_page()
            pdf.section(f"3.{sorted({r['domain'] for r in model_runs}).index(domain) + 1} "
                        f"{domain.upper()}: v1 vs control vs new model ({run['run']})")
            chart = tmp / f"{domain}_metrics.png"
            comparison_chart(comp, chart)
            pdf.image(str(chart), w=185)
            rows = []
            for key, label in METRICS:
                b, n = comp["base"][key], comp["new"][key]
                c = comp["control"][key] if comp["control"] else None
                rows.append((label, _f(b), _f(c), _f(n), _delta(b, n), _delta(c, n)))
            pdf.table([("Metric", 30, "L"), ("v1 (base)", 28, "R"), ("Control", 28, "R"), ("New", 28, "R"),
                       ("New - v1", 36, "R"), ("New - control", 40, "R")], rows, size=8)
            chart = tmp / f"{domain}_classes.png"
            per_class_chart(comp, chart)
            pdf.image(str(chart), w=185)
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 9)
            pdf.cell(0, 6, "Promotion checks (new model vs v1)", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 8.5)
            for c in run["checks"]:
                status = "PASS" if c["passed"] else "FAIL"
                pdf.multi_cell(0, 4.5, _ascii(f"[{status}] {c['check']}: {c['detail']}"), new_x="LMARGIN", new_y="NEXT")
            outcome = (f"Promoted as {run['promoted_as']}." if run["promoted"]
                       else f"Not promoted; {run['base_model']} stayed current.")
            pdf.ln(1)
            pdf.note(f"{outcome} Trained on {run['train_images']} images ({run['corrections_used']} corrections), "
                     f"{run['epochs']} epochs, {run['train_minutes']} min on {run['machine']}. "
                     + (f"Control run: {comp['control_run']['run']} - same training without corrections, "
                        "to separate the effect of the corrections from the effect of extra training."
                        if comp["control_run"] else "No control run was recorded for this retrain."))
    else:
        pdf.note("No retraining runs recorded yet (data/models/registry.json).")

    # 4. Annotator audit trail ───────────────────────────────────────────────────
    pdf.add_page()
    pdf.section("4. Annotator audit trail")
    if trail:
        groups = defaultdict(list)
        for t in trail:
            groups[(t["export"], t["domain"], t["reviewer"], t["review_mode"])].append(t)
        pdf.table(
            [("Export", 30, "L"), ("Domain", 14, "L"), ("Reviewer", 32, "L"), ("Review mode", 52, "L"),
             ("Images", 14, "C"), ("Corrected", 16, "C"), ("Kept", 10, "C"), ("Rem./chg.", 11, "C"),
             ("Add./chg.", 11, "C")],
            [(e, d, rv, mode, len(ts), sum(not t["unchanged"] for t in ts),
              sum(t["boxes_kept"] or 0 for t in ts), sum(t["boxes_removed_or_changed"] or 0 for t in ts),
              sum(t["boxes_added_or_changed"] or 0 for t in ts))
             for (e, d, rv, mode), ts in groups.items()], size=7)
        if any(not t["review_mode"].startswith("Label Studio") for t in trail):
            pdf.note("Review mode shows how each review was produced. 'Simulated' reviews used the dataset's "
                     "ground-truth labels in place of a human reviewer (an oracle annotator) and are not "
                     "human judgements. A ground-truth box never matches a predicted box exactly, so "
                     "simulated reviews keep 0 boxes and count every box as changed.")
        pdf.note("Kept = predicted boxes left exactly as they were. Rem./chg. = predicted boxes deleted or "
                 "edited. Add./chg. = final boxes that were not predicted (new, or the edited version).")
        pdf.table(
            [("Image", 62, "L"), ("Domain", 13, "L"), ("Reason", 24, "L"), ("Reviewed at (UTC)", 33, "L"),
             ("Pred.", 11, "C"), ("Final", 11, "C"), ("Kept", 11, "C"), ("Rem.", 11, "C"), ("Add.", 11, "C")],
            [(t["image"], t["domain"], t["review_reasons"], (t["reviewed_at_utc"] or "")[:19].replace("T", " "),
              t["predicted_boxes"], t["final_boxes"], t["boxes_kept"], t["boxes_removed_or_changed"],
              t["boxes_added_or_changed"]) for t in trail], size=6.5)
    else:
        pdf.note("No reviews collected yet.")

    # 5. Detection log ───────────────────────────────────────────────────────────
    pdf.add_page()
    pdf.section("5. Detection log")
    pdf.table(
        [("Run", 30, "L"), ("Domain", 14, "L"), ("Model", 26, "L"), ("Input folder", 24, "L"), ("Conf.", 12, "C"),
         ("Images", 14, "C"), ("Defects", 15, "C"), ("Flagged", 15, "C"), ("Reviewed", 16, "C")],
        [(r["run"], r["domain"], r["model"] + ("*" if r["model_inferred"] else ""), r["input_folder"],
          "-" if r["conf_threshold"] is None else r["conf_threshold"], r["images"], r["detections"],
          r["flagged"], r["reviewed"]) for r in reversed(runs)], size=7)
    if any(r["model_inferred"] for r in runs):
        pdf.note("* Run made before Module 2 started recording the model; domain inferred from the detected "
                 "class names, model assumed to be the original v1.")
    by_domain = defaultdict(Counter)
    for d in detections:
        by_domain[d["domain"]][d["class"]] += 1
    rows = [(dom, cls, n, f"{n / sum(c.values()):.1%}") for dom, c in sorted(by_domain.items())
            for cls, n in c.most_common()]
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 6, "Defects found per class (all runs)", new_x="LMARGIN", new_y="NEXT")
    pdf.table([("Domain", 25, "L"), ("Class", 50, "L"), ("Detections", 25, "C"), ("Share", 25, "C")], rows, size=8)
    pdf.note("The full per-box log with coordinates is available as CSV/JSON from backend/audit/export_audit.py "
             "or the Inspection history page of the web app.")

    path = output_dir / f"audit_report_{datetime.now():%Y-%m-%d_%H%M%S}.pdf"
    pdf.output(str(path))
    return path


def main():
    parser = argparse.ArgumentParser(description="Generate the pipeline audit report (PDF).")
    parser.add_argument("--output", default=None, help="Output folder (default data/audit_reports)")
    print(f"Audit report saved → {generate_audit_report(parser.parse_args().output)}")


if __name__ == "__main__":
    main()
