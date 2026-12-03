"""Inspect page (Module 1): batch inference, the end-to-end pipeline with a PDF, and the conveyor demo."""
import time
from pathlib import Path

import cv2
import streamlit as st
from PIL import Image
from ultralytics import YOLO

from dataset_config import IMAGE_EXT, needs_grayscale
from generate_report import generate_report
from predict_batch_images import predict_batch
from ui.common import MODULE1_REPORTS_DIR, OUTPUT_DIR, count_images, page_header, save_uploads


def _folder_size(ctx):
    return count_images(ctx.input_folder) if ctx.input_folder.exists() else 0


def _results_view(results, key):
    """Pass/defect summary, then the annotated images with defects first."""
    defect = [r for r in results if r["detections"]]
    total_time = sum(r["processing_time_s"] for r in results)

    m1, m2, m3, m4 = st.columns(4, gap="small")
    m1.metric("Images inspected", len(results))
    m2.metric("Pass", len(results) - len(defect))
    m3.metric("Defect", len(defect), help=f"{sum(len(r['detections']) for r in results)} defect boxes in total")
    m4.metric("Time per image", f"{total_time / len(results):.2f} s")

    show = st.segmented_control(
        "Show", ["Defects", "All images"], default="Defects" if defect else "All images",
        key=f"{key}_show", label_visibility="collapsed",
    ) or "All images"
    shown = sorted(results, key=lambda r: -len(r["detections"]))
    if show == "Defects":
        shown = defect
    if not shown:
        st.success("Every image passed: no defects above the confidence threshold.")

    cols_n = 3
    for i in range(0, len(shown), cols_n):
        for col, r in zip(st.columns(cols_n, gap="small"), shown[i : i + cols_n]):
            with col:
                n = len(r["detections"])
                if n:
                    classes = ", ".join(sorted({d["class"] for d in r["detections"]}))
                    st.badge(f"Defect · {n} · {classes}", icon=":material/error:", color="red")
                else:
                    st.badge("Pass", icon=":material/check_circle:", color="green")
                st.image(Image.open(r["output_path"]), caption=r["filename"], width="stretch")

    with st.expander("Raw results JSON"):
        st.json(results)


def _batch_tab(ctx):
    st.markdown("## Inspect a batch of images")
    st.caption(
        "Runs the detector on the selected input folder, or on images you upload. Uploads are kept in "
        "`module1/input_images/uploads/` so they can be sent to review; results go to `module1/output_images/`."
    )

    uploaded_files = st.file_uploader(
        "Upload images (optional, otherwise the sidebar's input folder is used)",
        type=["jpg", "jpeg", "png", "bmp", "tiff"],
        accept_multiple_files=True,
        key="batch_uploader",
    )
    if uploaded_files:
        preview_cols = 8
        cols = st.columns(preview_cols, gap="small")
        for i, uf in enumerate(uploaded_files):
            try:
                cols[i % preview_cols].image(Image.open(uf), caption=uf.name, width=120)
            except Exception:
                cols[i % preview_cols].write(uf.name)
            finally:
                try:
                    uf.seek(0)  # so the file can be read again when saving
                except Exception:
                    pass

    source = (f"{len(uploaded_files)} uploaded image(s)" if uploaded_files
              else f"{_folder_size(ctx)} images in the {ctx.input_folder.name} folder")
    if st.button(f"Inspect {source}", type="primary", icon=":material/play_arrow:", key="run_batch"):
        folder = save_uploads(uploaded_files, ctx.label) if uploaded_files else ctx.input_folder
        with st.spinner(f"Inspecting with {ctx.model_path.name}…"):
            results = predict_batch(str(ctx.model_path), str(folder), ctx.conf_threshold, str(OUTPUT_DIR))
        if results:
            st.session_state.batch_results = results
        else:
            st.error("No images found in the selected input folder. Pick another folder in the sidebar "
                     "or upload images.")

    if st.session_state.batch_results:
        st.divider()
        _results_view(st.session_state.batch_results, "batch")


def _pipeline_tab(ctx):
    st.markdown("## Inspect and generate the inspection report")
    st.caption(
        "Runs the detector on the whole input folder, then writes a PDF inspection report "
        "(one page per image with its detections) that you can download here."
    )

    if st.button(f"Inspect {_folder_size(ctx)} images in the {ctx.input_folder.name} folder and build report",
                 type="primary",
                 icon=":material/play_arrow:", key="run_pipeline"):
        with st.spinner("Step 1 of 2: inspecting images…"):
            results = predict_batch(str(ctx.model_path), str(ctx.input_folder), ctx.conf_threshold,
                                    str(OUTPUT_DIR))
        if not results:
            st.error("No images found in the input folder. Pick another folder in the sidebar.")
        else:
            with st.spinner("Step 2 of 2: writing the PDF report…"):
                report_path = generate_report(
                    results, str(ctx.input_folder), str(MODULE1_REPORTS_DIR), ctx.model_path.stem
                )
            st.session_state.pipeline_results = results
            st.session_state.pipeline_report_path = report_path

    if st.session_state.pipeline_results:
        if st.session_state.pipeline_report_path:
            report_path = Path(st.session_state.pipeline_report_path)
            st.download_button(
                f"Download inspection report ({report_path.name})",
                report_path.read_bytes(),
                file_name=report_path.name,
                mime="application/pdf",
                icon=":material/download:",
            )
        st.divider()
        _results_view(st.session_state.pipeline_results, "pipeline")


def _conveyor_tab(ctx):
    st.markdown("## Conveyor demo")
    st.caption(
        "Streams the input folder through the detector one image at a time, like parts passing an "
        "inspection camera on a line."
    )

    fps = st.slider("Speed (images per second)", min_value=0.5, max_value=5.0, value=1.0, step=0.5,
                    key="conveyor_fps")

    if st.button("Start conveyor", type="primary", icon=":material/play_arrow:", key="run_conveyor"):
        image_paths = sorted(p for p in ctx.input_folder.iterdir() if p.suffix.lower() in IMAGE_EXT)

        if not image_paths:
            st.error("No images found in the input folder.")
            return

        model = YOLO(str(ctx.model_path))
        delay = 1.0 / fps
        grayscale = needs_grayscale(ctx.model_path)

        header_slot = st.empty()
        img_slot = st.empty()
        status_slot = st.empty()
        prog = st.progress(0)

        pass_count = fail_count = 0
        for idx, img_path in enumerate(image_paths):
            img_bgr = cv2.imread(str(img_path))
            img_for_model = (
                cv2.cvtColor(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
                if grayscale else img_bgr
            )
            result = model.predict(img_for_model, conf=ctx.conf_threshold, save=False, verbose=False)[0]
            annotated = cv2.cvtColor(result.plot(img=img_bgr), cv2.COLOR_BGR2RGB)

            n = len(result.boxes)
            if n:
                fail_count += 1
            else:
                pass_count += 1

            header_slot.markdown(
                f"**{idx + 1} / {len(image_paths)}** `{img_path.name}` · "
                f":green-badge[Pass {pass_count}] :red-badge[Defect {fail_count}]"
            )
            if n:
                classes = ", ".join(sorted({result.names[int(b.cls)] for b in result.boxes}))
                status_slot.error(f"Defect: {n} found ({classes})", icon=":material/error:")
            else:
                status_slot.success("Pass: no defects found", icon=":material/check_circle:")

            img_slot.image(annotated, caption=img_path.name, width=500)
            prog.progress((idx + 1) / len(image_paths))
            time.sleep(delay)

        header_slot.markdown(
            f"**Run complete** · {len(image_paths)} images · "
            f":green-badge[Pass {pass_count}] :red-badge[Defect {fail_count}]"
        )
        status_slot.empty()


def render(ctx):
    page_header("Inspect", ctx, "Run the detector on production images and see which parts pass.")
    batch, pipeline, conveyor = st.tabs(["Batch inspection", "Inspection report", "Conveyor demo"])
    with batch:
        _batch_tab(ctx)
    with pipeline:
        _pipeline_tab(ctx)
    with conveyor:
        _conveyor_tab(ctx)
