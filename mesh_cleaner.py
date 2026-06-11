"""
Mesh Cleaner — Scan repair for SolidWorks
Cleans point clouds and meshes from the Creality RaptorX (and other scanners)
into solid-ready STL files.
"""

import json
import os
import sys
import threading
import traceback
from pathlib import Path

import customtkinter as ctk
from tkinter import filedialog, messagebox
import numpy as np

SETTINGS_FILE = Path(__file__).parent / "settings.json"

HELP_TEXT = """
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  MESH CLEANER — WORKFLOW GUIDE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

WHAT THIS TOOL DOES
───────────────────
Takes raw 3D scan output from scanners like the Creality
RaptorX and produces a clean, watertight STL file ready
for use as a reference body in SolidWorks or other CAD
software.

It does NOT convert the scan to a parametric solid —
it cleans the mesh so you can model over it accurately.


SUPPORTED INPUT FORMATS
───────────────────────
  Point clouds:  .asc  .xyz  .pts  .ply  .pcd
  Mesh files:    .stl  .obj  .off  .ply

Point cloud files go through a full pipeline:
  remove noise → downsample → estimate normals →
  Poisson surface reconstruction → repair

Mesh files skip reconstruction and go straight to repair.

TIP: The STL exported directly from Creality Scan Studio
gives better detail than the .asc point cloud, because it
is already meshed. Use that STL as input when you can.


CLEANING OPTIONS
────────────────
  Noise Reduction (1–5)
    How aggressively stray points and scanner artifacts
    are removed. Start at 3. Increase if the output has
    floating blobs or spikes.

  Reconstruction Detail (1–5)
    Controls the Poisson reconstruction depth for point
    cloud inputs. Higher = finer surface detail but slower
    and uses more RAM. 3 is a good starting point.
    Has no effect on mesh (.stl/.obj) inputs.

  Auto Downsample
    Reduces the point count before reconstruction to keep
    memory usage reasonable. Recommended ON for most scans.
    Turn OFF only for very small, sparse point clouds.

PRESETS
───────
  Quick Repair   — fast, low detail. Good for mesh inputs
                   or checking that the pipeline works.
  Balanced       — default. Works well for most scans.
  High Detail    — slow, maximum detail. Use for small
                   parts where fine features matter.


SOLIDWORKS WORKFLOW
───────────────────
After Mesh Cleaner produces a cleaned .stl:

  Step 1 — Import as a Graphic Body
    In SolidWorks: Insert → Mesh → Mesh Body
    Choose the cleaned .stl file.
    It appears in the feature tree as "Graphic1".
    Do NOT use ScanTo3D — it attempts an automatic
    conversion that rarely works on complex organic shapes.

  Step 2 — Orient the model
    Right-click the Graphic Body in the tree → Move/Copy
    Align flat faces to the Front, Top, or Right plane
    so your sketches are in sensible orientations.

  Step 3 — Capture cross-sections
    View → Section View — cut a plane through the mesh
    Start a Sketch on that cutting plane
    Trace the profile with lines, arcs, and splines
    This gives you accurate 2D outlines to model from

  Step 4 — Model over the reference
    Extrude / Loft / Sweep from your traced sketches
    Use Shell to match wall thickness visible in the mesh
    Add clips, bosses, and mounting features by referencing
    the mesh geometry for position and size

  Step 5 — Hide when done
    Right-click Graphic1 → Hide Body
    The graphic body does not affect mass properties or
    drawings — it is reference-only


TIPS FOR BETTER SCANS
──────────────────────
  • Scan in good lighting, avoid reflective surfaces
  • Spray matte chalk on shiny/transparent parts before
    scanning (washes off with water)
  • Scan all sides including the underside for closed mesh
  • Export from Creality Scan Studio at highest resolution
  • Use the STL export (not .asc) for better detail


TROUBLESHOOTING
───────────────
  "Loaded 0 points"
    The file format wasn't recognized. Try re-exporting
    from your scanner software as .ply or .stl.

  Output looks blobby / missing detail
    Use the Creality STL instead of the .asc point cloud.
    The STL preserves the scanner's own meshing.

  Tool stops / window closes during processing
    Out of memory. Lower Reconstruction Detail and make
    sure Auto Downsample is ON. Close other programs.

  SolidWorks shows error on Mesh Body
    The mesh may still have open boundaries. This is normal
    for scans missing the back face. Use it as a Graphic
    Body for reference — you don't need it to be solid.


━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
  Built for Volvo 240 reverse engineering.
  github: anyoagain.com
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
"""

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

POINT_CLOUD_EXTS = {".ply", ".xyz", ".pts", ".pcd", ".asc", ".txt"}
MESH_EXTS = {".stl", ".obj", ".off"}

# Lazy-loaded heavy dependencies
o3d = None
pymeshfix = None
deps_ok = False
deps_error = ""


def _load_deps():
    global o3d, pymeshfix, deps_ok, deps_error
    try:
        import open3d as _o3d
        import pymeshfix as _pmf
        o3d = _o3d
        pymeshfix = _pmf
        deps_ok = True
    except ImportError as e:
        deps_error = str(e)


# ── Main application window ─────────────────────────────────────────────────

class MeshCleanerApp(ctk.CTk):

    def __init__(self):
        super().__init__()
        self.title("Mesh Cleaner")
        self.geometry("720x880")
        self.resizable(True, True)
        self.minsize(640, 760)

        self.input_path = ""
        self.output_path = ""
        self.file_type = "unknown"   # "pointcloud" | "mesh"
        self.running = False

        self._build_ui()
        self._load_settings()

        # Drag-and-drop: register the whole window
        self.drop_target_register = getattr(self, "drop_target_register", None)
        try:
            self._setup_drop()
        except Exception:
            pass  # drag-and-drop not available on this platform

        # Import heavy libs in background so the window opens instantly
        self._status("Loading libraries — please wait...")
        threading.Thread(target=self._finish_load, daemon=True).start()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── UI construction ──────────────────────────────────────────────────────

    def _build_ui(self):
        self._build_header()
        self._build_input()
        self._build_options()
        self._build_output()
        self._build_action()
        self._build_log()

    def _build_header(self):
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.pack(fill="x", padx=24, pady=(20, 2))

        ctk.CTkLabel(
            hdr, text="MESH CLEANER",
            font=ctk.CTkFont(family="Consolas", size=22, weight="bold"),
            text_color="#FECC02",
        ).pack(side="left")

        ctk.CTkButton(
            hdr, text="? Help & Workflow",
            width=130, height=28,
            fg_color="transparent", border_width=1,
            border_color="#2a2a2a", text_color="#555555",
            hover_color="#1a1a1a",
            font=ctk.CTkFont(size=11),
            command=self._show_help,
        ).pack(side="right", pady=(4, 0))

        self._hdr_status = ctk.CTkLabel(
            hdr, text="",
            font=ctk.CTkFont(family="Consolas", size=10),
            text_color="#444444",
        )
        self._hdr_status.pack(side="right", pady=(6, 0), padx=(0, 12))

        ctk.CTkLabel(
            self,
            text="Clean and repair scan output for SolidWorks import  ·  Drag a file onto this window to load it",
            font=ctk.CTkFont(size=12), text_color="#555555",
        ).pack(anchor="w", padx=24, pady=(0, 14))

    def _build_input(self):
        inner = self._section("INPUT FILE")

        row = ctk.CTkFrame(inner, fg_color="transparent")
        row.pack(fill="x")

        self._input_lbl = ctk.CTkLabel(
            row, text="No file selected",
            font=ctk.CTkFont(size=12), text_color="#444444",
            anchor="w", wraplength=480,
        )
        self._input_lbl.pack(side="left", fill="x", expand=True)

        ctk.CTkButton(row, text="Browse…", width=90,
                      command=self._browse_input).pack(side="right")

        self._type_lbl = ctk.CTkLabel(
            inner, text="",
            font=ctk.CTkFont(family="Consolas", size=10),
            text_color="#3a3a3a",
        )
        self._type_lbl.pack(anchor="w", pady=(6, 0))

    def _build_options(self):
        inner = self._section("CLEANING OPTIONS")

        # Presets
        preset_row = ctk.CTkFrame(inner, fg_color="transparent")
        preset_row.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(
            preset_row, text="Preset",
            font=ctk.CTkFont(size=12), width=80, anchor="w",
        ).pack(side="left")
        for label, cmd in [
            ("Quick Repair",  lambda: self._apply_preset(2, 2, True)),
            ("Balanced",      lambda: self._apply_preset(3, 3, True)),
            ("High Detail",   lambda: self._apply_preset(2, 5, False)),
        ]:
            ctk.CTkButton(
                preset_row, text=label, width=110, height=28,
                fg_color="#1a1a1a", hover_color="#252525",
                border_width=1, border_color="#2a2a2a",
                text_color="#888888",
                font=ctk.CTkFont(size=11),
                command=cmd,
            ).pack(side="left", padx=(0, 6))

        # Noise reduction
        self._noise_slider, self._noise_val = self._slider_row(
            inner, "Noise Reduction",
            tooltip="How aggressively to remove stray points and scanner noise.",
            default=3,
        )

        # Detail level (only for point clouds)
        self._detail_slider, self._detail_val = self._slider_row(
            inner, "Reconstruction Detail",
            tooltip="Surface detail captured during Poisson reconstruction. Higher = slower.",
            default=3,
        )

        # Downsample toggle
        tog = ctk.CTkFrame(inner, fg_color="transparent")
        tog.pack(fill="x", pady=(4, 0))
        ctk.CTkLabel(
            tog, text="Auto Downsample",
            font=ctk.CTkFont(size=12), width=180, anchor="w",
        ).pack(side="left")
        self._downsample_sw = ctk.CTkSwitch(tog, text="")
        self._downsample_sw.select()
        self._downsample_sw.pack(side="left")
        ctk.CTkLabel(
            tog,
            text="Reduces point count before meshing for faster processing",
            font=ctk.CTkFont(size=10), text_color="#3a3a3a",
        ).pack(side="left", padx=(10, 0))

        self._pc_note = ctk.CTkLabel(
            inner,
            text="Reconstruction Detail and Downsample apply to point cloud input only.",
            font=ctk.CTkFont(size=10), text_color="#2e2e2e",
        )
        self._pc_note.pack(anchor="w", pady=(10, 0))

    def _build_output(self):
        inner = self._section("OUTPUT FILE")

        row = ctk.CTkFrame(inner, fg_color="transparent")
        row.pack(fill="x")

        self._output_lbl = ctk.CTkLabel(
            row, text="Will be set automatically when you pick an input file",
            font=ctk.CTkFont(size=12), text_color="#444444",
            anchor="w", wraplength=480,
        )
        self._output_lbl.pack(side="left", fill="x", expand=True)

        ctk.CTkButton(row, text="Change…", width=90,
                      command=self._browse_output).pack(side="right")

    def _build_action(self):
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(fill="x", padx=24, pady=(8, 8))

        self._run_btn = ctk.CTkButton(
            frame,
            text="▶   CLEAN MESH",
            font=ctk.CTkFont(size=14, weight="bold"),
            height=50,
            fg_color="#FECC02", hover_color="#e6b800",
            text_color="#111111",
            command=self._start,
            state="disabled",
        )
        self._run_btn.pack(fill="x")

        self._progress = ctk.CTkProgressBar(frame, height=5)
        self._progress.set(0)
        self._progress.pack(fill="x", pady=(6, 0))

    def _build_log(self):
        inner = self._section("PROCESSING LOG")

        self._log = ctk.CTkTextbox(
            inner, height=220,
            font=ctk.CTkFont(family="Consolas", size=11),
            fg_color="#0e0e0e", text_color="#666666",
            wrap="word",
        )
        self._log.pack(fill="x")
        self._log.configure(state="disabled")

        # Tag colours applied to the underlying tk.Text widget
        self._log._textbox.tag_configure("ok",      foreground="#FECC02")
        self._log._textbox.tag_configure("success",  foreground="#55cc77")
        self._log._textbox.tag_configure("error",    foreground="#ff5555")
        self._log._textbox.tag_configure("dim",      foreground="#444444")

        self._folder_btn = ctk.CTkButton(
            inner, text="Open Output Folder",
            fg_color="transparent", border_width=1,
            border_color="#2a2a2a", text_color="#555555",
            hover_color="#1a1a1a",
            command=self._open_folder,
            state="disabled",
        )
        self._folder_btn.pack(anchor="e", pady=(8, 0))

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _section(self, title: str) -> ctk.CTkFrame:
        """Labeled card frame."""
        outer = ctk.CTkFrame(self, fg_color="#141414", corner_radius=6)
        outer.pack(fill="x", padx=24, pady=(0, 10))
        ctk.CTkLabel(
            outer, text=title,
            font=ctk.CTkFont(family="Consolas", size=9, weight="bold"),
            text_color="#FECC02",
        ).pack(anchor="w", padx=16, pady=(12, 4))
        inner = ctk.CTkFrame(outer, fg_color="transparent")
        inner.pack(fill="x", padx=16, pady=(0, 14))
        return inner

    def _slider_row(self, parent, label, tooltip, default=3):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=(0, 8))
        ctk.CTkLabel(
            row, text=label,
            font=ctk.CTkFont(size=12), width=200, anchor="w",
        ).pack(side="left")
        ctk.CTkLabel(row, text="Low", font=ctk.CTkFont(size=10),
                     text_color="#444").pack(side="left", padx=(4, 4))
        slider = ctk.CTkSlider(row, from_=1, to=5, number_of_steps=4, width=180)
        slider.set(default)
        slider.pack(side="left")
        ctk.CTkLabel(row, text="High", font=ctk.CTkFont(size=10),
                     text_color="#444").pack(side="left", padx=(4, 0))
        val_lbl = ctk.CTkLabel(
            row, text=str(default),
            font=ctk.CTkFont(family="Consolas", size=10),
            text_color="#FECC02", width=24,
        )
        val_lbl.pack(side="left", padx=(8, 0))
        slider.configure(command=lambda v, lbl=val_lbl: lbl.configure(text=str(int(v))))
        return slider, val_lbl

    def _status(self, msg: str):
        self.after(0, lambda: self._hdr_status.configure(text=msg))

    # ── Dependency loading ────────────────────────────────────────────────────

    def _finish_load(self):
        _load_deps()
        self.after(0, self._on_deps_ready)

    def _on_deps_ready(self):
        if deps_ok:
            self._status("Ready")
            self._run_btn.configure(state="normal")
            self._append_log("Libraries loaded. Select a scan file to begin.", tag="dim")
        else:
            self._status("Libraries missing")
            self._append_log(
                f"Required libraries not found: {deps_error}\n"
                "Close this window and run install.bat to install them.",
                tag="error",
            )

    # ── File browsing ─────────────────────────────────────────────────────────

    def _browse_input(self):
        path = filedialog.askopenfilename(
            title="Select scan file",
            filetypes=[
                ("All supported", "*.ply *.xyz *.pts *.pcd *.asc *.stl *.obj *.off"),
                ("Point clouds",  "*.ply *.xyz *.pts *.pcd *.asc"),
                ("Mesh files",    "*.stl *.obj *.off *.ply"),
                ("All files",     "*.*"),
            ],
        )
        if path:
            self._load_file(path)

    def _detect_ply(self, path: str) -> str:
        """Peek at PLY header to distinguish point cloud from mesh PLY."""
        try:
            with open(path, "rb") as f:
                header = f.read(1024).decode("ascii", errors="ignore")
            for line in header.split("\n"):
                if line.startswith("element face"):
                    count = int(line.split()[-1])
                    return "mesh" if count > 0 else "pointcloud"
        except Exception:
            pass
        return "pointcloud"

    def _fmt_size(self, path: str) -> str:
        try:
            b = os.path.getsize(path)
            return f"{b/1_000_000:.1f} MB" if b > 1_000_000 else f"{b/1_000:.0f} KB"
        except Exception:
            return ""

    def _browse_output(self):
        init = os.path.basename(self.output_path) if self.output_path else "cleaned.stl"
        path = filedialog.asksaveasfilename(
            title="Save cleaned mesh as",
            defaultextension=".stl",
            filetypes=[("STL", "*.stl"), ("PLY", "*.ply"), ("OBJ", "*.obj")],
            initialfile=init,
        )
        if path:
            self.output_path = path
            self._output_lbl.configure(text=path, text_color="#aaaaaa")

    def _open_folder(self):
        if self.output_path:
            os.startfile(str(Path(self.output_path).parent))

    # ── Processing ────────────────────────────────────────────────────────────

    def _start(self):
        if self.running:
            return
        if not self.input_path:
            messagebox.showwarning("No file", "Select a scan file first.")
            return
        if not self.output_path:
            messagebox.showwarning("No output", "Set an output path first.")
            return
        if not deps_ok:
            messagebox.showerror("Not ready", "Run install.bat first.")
            return

        self.running = True
        self._run_btn.configure(state="disabled", text="Processing…")
        self._folder_btn.configure(state="disabled")
        self._progress.set(0)
        self._progress.configure(progress_color="#FECC02")

        # Clear log
        self._log.configure(state="normal")
        self._log.delete("1.0", "end")
        self._log.configure(state="disabled")

        params = {
            "noise":      int(self._noise_slider.get()),
            "detail":     int(self._detail_slider.get()),
            "downsample": bool(self._downsample_sw.get()),
        }

        t = threading.Thread(
            target=self._pipeline,
            args=(self.input_path, self.output_path, self.file_type, params),
            daemon=True,
        )
        t.start()
        self._watch_thread(t)

    def _watch_thread(self, t):
        if t.is_alive():
            self.after(2000, lambda: self._watch_thread(t))
        elif self.running:
            self._log_line(
                "Processing stopped unexpectedly — likely ran out of memory.\n"
                "Try: lower Reconstruction Detail, enable Auto Downsample, or close other programs.",
                tag="error",
            )
            self.after(0, self._on_failure)

    def _pipeline(self, in_path, out_path, ftype, p):
        try:
            if ftype == "pointcloud":
                self._run_pointcloud(in_path, out_path, p)
            else:
                self._run_mesh(in_path, out_path)
            self.after(0, self._on_success)
        except Exception as e:
            self._log_line(f"FAILED: {e}", tag="error")
            self._log_line(traceback.format_exc(), tag="error")
            self.after(0, self._on_failure)

    # ── Point cloud pipeline ──────────────────────────────────────────────────

    def _run_pointcloud(self, in_path, out_path, p):
        # 1. Load
        self._log_line("Loading point cloud…")
        self._prog(0.05)
        ext = Path(in_path).suffix.lower()
        # Text-based formats open3d can't read natively
        if ext in (".pts", ".asc", ".xyz", ".txt"):
            pcd = self._load_text_pointcloud(in_path, has_count_line=(ext == ".pts"))
        else:
            pcd = o3d.io.read_point_cloud(in_path)
            if len(pcd.points) == 0:
                self._log_line("open3d returned 0 points — retrying as plain text…")
                pcd = self._load_text_pointcloud(in_path, has_count_line=False)
        n = len(pcd.points)
        self._log_line(f"Loaded {n:,} points")
        if n < 100:
            raise ValueError("Too few points loaded — check file format.")

        # 2. Statistical outlier removal
        # noise 1→5 maps std_ratio 3.0→0.8, nb_neighbors 14→30
        std_ratio   = 3.2 - (p["noise"] - 1) * 0.55
        nb_neighbors = 10 + p["noise"] * 4
        self._log_line(f"Removing outliers (strength {p['noise']}/5)…")
        self._prog(0.15)
        pcd, _ = pcd.remove_statistical_outlier(nb_neighbors=nb_neighbors, std_ratio=std_ratio)
        removed = n - len(pcd.points)
        self._log_line(f"Removed {removed:,} outlier points ({removed/n*100:.1f}%)")

        # 3. Downsample — two-pass: optional quality pass + hard memory cap
        # Pass A: user-controlled quality downsample
        TARGET_QUALITY = {1: 80_000, 2: 120_000, 3: 200_000, 4: 300_000, 5: 400_000}
        target_a = TARGET_QUALITY[p["detail"]]
        if p["downsample"] and len(pcd.points) > target_a:
            pcd = self._voxel_to_target(pcd, target_a, "Downsampling")
            self._prog(0.25)

        # Pass B: hard cap — Poisson above ~400k points risks OOM on most systems
        HARD_CAP = 400_000
        if len(pcd.points) > HARD_CAP:
            self._log_line(f"Enforcing memory-safe cap ({HARD_CAP:,} points)…")
            pcd = self._voxel_to_target(pcd, HARD_CAP, "Capping")
            self._prog(0.28)

        # 4. Estimate normals
        self._log_line("Estimating surface normals…")
        self._prog(0.35)
        radius = self._estimate_normal_radius(pcd)
        pcd.estimate_normals(
            search_param=o3d.geometry.KDTreeSearchParamHybrid(radius=radius, max_nn=30)
        )
        pcd.orient_normals_consistent_tangent_plane(100)

        # 5. Screened Poisson reconstruction — depth scaled to point count
        n_final = len(pcd.points)
        max_safe_depth = 8 if n_final > 200_000 else 9 if n_final > 80_000 else 10
        depth = min(5 + p["detail"], max_safe_depth)  # detail 1→6, 5→10, capped
        self._log_line(f"Screened Poisson reconstruction  (depth {depth})…")
        self._log_line("This can take 30–90 seconds on a dense scan — please wait…")
        self._prog(0.45)
        mesh, densities = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(
            pcd, depth=depth, width=0, scale=1.1, linear_fit=False
        )
        self._log_line(f"Reconstruction done — {len(mesh.triangles):,} faces")

        # 6. Trim low-density boundary artifacts
        self._prog(0.65)
        dens = np.asarray(densities)
        mask = dens < np.quantile(dens, 0.02)
        mesh.remove_vertices_by_mask(mask)
        self._log_line(f"Trimmed boundary artifacts → {len(mesh.triangles):,} faces")

        self._repair_and_save(mesh, out_path)

    # ── Mesh-only pipeline ────────────────────────────────────────────────────

    def _run_mesh(self, in_path, out_path):
        self._log_line("Loading mesh…")
        self._prog(0.1)
        mesh = o3d.io.read_triangle_mesh(in_path)
        self._log_line(f"Loaded — {len(mesh.vertices):,} vertices, {len(mesh.triangles):,} faces")
        self._prog(0.4)
        self._repair_and_save(mesh, out_path)

    # ── Shared: repair + export ───────────────────────────────────────────────

    def _repair_and_save(self, mesh, out_path):
        self._log_line("Repairing mesh  (non-manifold edges, holes, intersecting faces)…")
        self._prog(0.75)

        verts = np.asarray(mesh.vertices)
        faces = np.asarray(mesh.triangles)
        if len(faces) == 0:
            raise ValueError(
                "No faces in mesh after reconstruction.\n"
                "Try increasing Detail Level, or check that normals are consistent in your scanner software."
            )

        out_mesh = self._run_meshfix(verts, faces, mesh)
        out_mesh.compute_vertex_normals()
        self._prog(0.90)

        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        self._log_line(f"Saving  →  {Path(out_path).name}…")
        o3d.io.write_triangle_mesh(out_path, out_mesh)

        size = os.path.getsize(out_path)
        self._log_line(
            f"Done — {Path(out_path).name}  ({size/1_000_000:.2f} MB)",
            tag="success",
        )
        self._prog(1.0)

    # ── Mesh repair ───────────────────────────────────────────────────────────

    def _run_meshfix(self, verts, faces, fallback_mesh):
        """Run pymeshfix repair, handling both old (.v/.f) and new (.mesh) API."""
        try:
            tin = pymeshfix.MeshFix(verts, faces)
            tin.repair()

            # New API (pymeshfix ≥ 0.16): result is a PyVista PolyData in tin.mesh
            if hasattr(tin, "mesh") and tin.mesh is not None:
                v = np.array(tin.mesh.points, dtype=np.float64)
                # PyVista face array: [3, i0, i1, i2,  3, i0, i1, i2, ...]
                f = tin.mesh.faces.reshape(-1, 4)[:, 1:].astype(np.int32)
            elif hasattr(tin, "v"):
                # Old API fallback
                v, f = tin.v, tin.f
            else:
                raise AttributeError("Cannot extract vertices from MeshFix result")

            out = o3d.geometry.TriangleMesh()
            out.vertices  = o3d.utility.Vector3dVector(v)
            out.triangles = o3d.utility.Vector3iVector(f)
            self._log_line(f"Repaired — {len(v):,} vertices, {len(f):,} faces")
            return out

        except Exception as e:
            self._log_line(f"pymeshfix: {e} — falling back to open3d cleanup…")
            return self._o3d_cleanup(fallback_mesh)

    def _o3d_cleanup(self, mesh):
        """Lightweight open3d mesh repair when pymeshfix is unavailable."""
        mesh.remove_degenerate_triangles()
        mesh.remove_duplicated_triangles()
        mesh.remove_duplicated_vertices()
        mesh.remove_non_manifold_edges()
        self._log_line(f"Cleaned — {len(mesh.vertices):,} vertices, {len(mesh.triangles):,} faces")
        return mesh

    # ── Point cloud helpers ───────────────────────────────────────────────────

    def _voxel_to_target(self, pcd, target: int, label: str):
        """Downsample to approximately `target` points using random sampling.
        Voxel downsampling based on bounding-box volume is unreliable for surface
        scans (the volume can be huge while points only exist on a thin shell).
        Random downsampling hits the target exactly every time.
        """
        n = len(pcd.points)
        if n <= target:
            return pcd
        ratio = target / n
        self._log_line(f"{label}  ({n:,} → ~{target:,} pts)…")
        result = pcd.random_down_sample(ratio)
        self._log_line(f"Result: {len(result.points):,} points")
        return result

    def _estimate_normal_radius(self, pcd):
        """Estimate a sane normal-search radius from the point cloud extent."""
        bbox   = pcd.get_axis_aligned_bounding_box()
        extent = bbox.get_extent()
        diag   = float(np.linalg.norm(np.asarray(extent)))
        return max(diag * 0.02, 0.5)

    # ── Text point cloud loader ───────────────────────────────────────────────

    def _load_text_pointcloud(self, path: str, has_count_line: bool = False):
        """
        Parse plain-text point cloud files: .asc, .xyz, .pts, .txt
        Handles space- or comma-delimited rows; first 3 columns are X Y Z.
        Skips any line that can't be parsed as numbers (headers, comments).
        has_count_line: skip first line when it's a bare integer count (.pts).
        """
        ext = Path(path).suffix.lower()
        self._log_line(f"Parsing {ext} file as plain text…")
        pts = []
        with open(path, encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()

        start = 0
        if has_count_line and lines and lines[0].strip().isdigit():
            start = 1

        for line in lines[start:]:
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("//"):
                continue
            # Accept comma or whitespace as delimiter
            parts = line.replace(",", " ").split()
            if len(parts) >= 3:
                try:
                    pts.append((float(parts[0]), float(parts[1]), float(parts[2])))
                except ValueError:
                    continue  # skip header/label rows

        self._log_line(f"Parsed {len(pts):,} points from text")
        pcd = o3d.geometry.PointCloud()
        if pts:
            pcd.points = o3d.utility.Vector3dVector(np.array(pts, dtype=np.float64))
        return pcd

    # ── Completion callbacks ──────────────────────────────────────────────────

    def _on_success(self):
        self.running = False
        self._run_btn.configure(state="normal", text="▶   CLEAN MESH")
        self._progress.configure(progress_color="#55cc77")
        if Path(self.output_path).exists():
            self._folder_btn.configure(state="normal")
        self._status("Done")

    def _on_failure(self):
        self.running = False
        self._run_btn.configure(state="normal", text="▶   CLEAN MESH")
        self._progress.configure(progress_color="#ff5555")
        self._status("Failed — see log")

    # ── Thread-safe UI helpers ────────────────────────────────────────────────

    def _log_line(self, msg: str, tag: str = "normal"):
        icons = {"error": "✗", "success": "✓", "dim": "·", "normal": "▸"}
        icon = icons.get(tag, "▸")
        def _do():
            self._log.configure(state="normal")
            self._log._textbox.insert("end", f"{icon} {msg}\n", tag)
            self._log.configure(state="disabled")
            self._log.see("end")
        self.after(0, _do)

    def _append_log(self, msg: str, tag: str = "normal"):
        self._log_line(msg, tag)

    def _prog(self, val: float):
        self.after(0, lambda: self._progress.set(val))


    # ── Presets ───────────────────────────────────────────────────────────────

    def _apply_preset(self, noise: int, detail: int, downsample: bool):
        self._noise_slider.set(noise)
        self._noise_val.configure(text=str(noise))
        self._detail_slider.set(detail)
        self._detail_val.configure(text=str(detail))
        if downsample:
            self._downsample_sw.select()
        else:
            self._downsample_sw.deselect()

    # ── Help dialog ───────────────────────────────────────────────────────────

    def _show_help(self):
        win = ctk.CTkToplevel(self)
        win.title("Help & Workflow Guide")
        win.geometry("660x700")
        win.resizable(True, True)
        win.grab_set()

        txt = ctk.CTkTextbox(
            win,
            font=ctk.CTkFont(family="Consolas", size=11),
            fg_color="#0e0e0e", text_color="#aaaaaa",
            wrap="word",
        )
        txt.pack(fill="both", expand=True, padx=16, pady=16)
        txt.insert("1.0", HELP_TEXT)
        txt.configure(state="disabled")

        ctk.CTkButton(
            win, text="Close",
            fg_color="#FECC02", text_color="#111",
            hover_color="#e6b800",
            command=win.destroy,
        ).pack(pady=(0, 16))

    # ── Drag-and-drop ─────────────────────────────────────────────────────────

    def _setup_drop(self):
        """Wire up Windows drag-and-drop via tkinterdnd2 if available."""
        try:
            from tkinterdnd2 import DND_FILES
            self.drop_target_register(DND_FILES)
            self.dnd_bind("<<Drop>>", self._on_drop)
        except Exception:
            pass  # tkinterdnd2 not installed — silent fallback

    def _on_drop(self, event):
        path = event.data.strip().strip("{}")
        if path:
            self._load_file(path)

    # ── Settings persistence ──────────────────────────────────────────────────

    def _load_settings(self):
        try:
            if SETTINGS_FILE.exists():
                s = json.loads(SETTINGS_FILE.read_text())
                self._apply_preset(
                    s.get("noise", 3),
                    s.get("detail", 3),
                    s.get("downsample", True),
                )
        except Exception:
            pass

    def _save_settings(self):
        try:
            s = {
                "noise":      int(self._noise_slider.get()),
                "detail":     int(self._detail_slider.get()),
                "downsample": bool(self._downsample_sw.get()),
            }
            SETTINGS_FILE.write_text(json.dumps(s, indent=2))
        except Exception:
            pass

    def _on_close(self):
        self._save_settings()
        self.destroy()

    # ── Shared file loader (browse + drag-drop) ───────────────────────────────

    def _load_file(self, path: str):
        if not os.path.isfile(path):
            return
        ext = Path(path).suffix.lower()
        allowed = POINT_CLOUD_EXTS | MESH_EXTS
        if ext not in allowed:
            messagebox.showwarning(
                "Unsupported format",
                f"{ext} files are not supported.\n\nSupported: "
                + ", ".join(sorted(allowed)),
            )
            return

        self.input_path = path

        if ext in MESH_EXTS:
            self.file_type = "mesh"
        elif ext == ".ply":
            self.file_type = self._detect_ply(path)
        else:
            self.file_type = "pointcloud"

        label = "Point Cloud" if self.file_type == "pointcloud" else "Mesh"
        size_str = self._fmt_size(path)
        self._input_lbl.configure(text=os.path.basename(path), text_color="#cccccc")
        self._type_lbl.configure(
            text=f"Detected: {label}  ({ext})  ·  {size_str}",
            text_color="#555555",
        )

        dim_col = "#2e2e2e" if self.file_type == "pointcloud" else "#1a1a1a"
        self._pc_note.configure(text_color=dim_col)

        p = Path(path)
        suggested = p.parent / (p.stem + "_cleaned.stl")
        self.output_path = str(suggested)
        self._output_lbl.configure(text=str(suggested), text_color="#aaaaaa")


# ── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = MeshCleanerApp()
    app.mainloop()
