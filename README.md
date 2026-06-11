# Mesh Cleaner

A Windows desktop tool that cleans raw 3D scan output into watertight STL files ready for use as reference bodies in SolidWorks.

Built for the Creality RaptorX, but works with any scanner that exports point clouds or mesh files.

![Mesh Cleaner UI](https://github.com/mattymatty2x4/MeshCleaner/raw/master/screenshot.png)

---

## The Problem

Scanners produce one of two things:

- **Point clouds** (`.asc`, `.xyz`, `.pts`) — raw distance data, no surface
- **Mesh files** (`.stl`, `.obj`) — a surface, but often with holes, intersecting faces, and non-manifold edges

Neither can be used directly in SolidWorks as a solid model. ScanTo3D rarely produces usable results on complex organic shapes, and manually fixing broken meshes takes hours.

## What This Tool Does

- **Point cloud input** → removes noise → downsamples → estimates normals → runs Screened Poisson surface reconstruction → repairs the resulting mesh → exports a clean STL
- **Mesh input** → runs repair only → exports a clean STL

The output is a watertight mesh you can import into SolidWorks as a Graphic Body and model over accurately.

---

## Installation

### Requirements
- Windows 10 or 11
- Python 3.10 or newer — [python.org/downloads](https://www.python.org/downloads/)
  - **Check "Add Python to PATH"** during install

### Steps
1. Download or clone this repo
2. Double-click **`install.bat`**
3. Wait for libraries to install (~2–5 minutes depending on connection)
4. A **Mesh Cleaner** shortcut will appear on your Desktop
5. Double-click the shortcut to launch

That's it. No command line needed after install.

---

## Usage

1. **Load a file** — click Browse or drag a scan file onto the window
2. **Choose a preset** or adjust the sliders manually
3. **Click CLEAN MESH**
4. When done, click **Open Output Folder**

The cleaned STL is saved alongside your input file as `originalname_cleaned.stl`.

### Supported Formats

| Type | Extensions |
|---|---|
| Point cloud | `.asc` `.xyz` `.pts` `.ply` `.pcd` |
| Mesh | `.stl` `.obj` `.off` `.ply` |

> **Tip:** If your scanner exports both a point cloud and an STL, use the STL. It preserves the scanner's own meshing and retains more detail than reconstructing from the point cloud.

### Cleaning Options

| Setting | What it does |
|---|---|
| **Noise Reduction** (1–5) | How aggressively stray points and scanner artifacts are removed. Start at 3. |
| **Reconstruction Detail** (1–5) | Poisson reconstruction depth for point cloud inputs. Higher = finer detail, slower, more RAM. No effect on mesh inputs. |
| **Auto Downsample** | Reduces point count before reconstruction to keep memory usage manageable. Recommended ON for scans over 50 MB. |

### Presets

| Preset | Best for |
|---|---|
| **Quick Repair** | Mesh inputs (.stl), or checking the pipeline works |
| **Balanced** | Most scans — good starting point |
| **High Detail** | Small parts where fine features matter; slower |

---

## SolidWorks Workflow

After Mesh Cleaner produces a cleaned STL:

### Step 1 — Import as a Graphic Body
In SolidWorks: **Insert → Mesh → Mesh Body**

Select the cleaned `.stl` file. It appears in the feature tree as `Graphic1`.

> Do **not** use ScanTo3D — it attempts automatic conversion that rarely works on complex organic shapes.

### Step 2 — Orient the model
Right-click the Graphic Body → **Move/Copy Body**

Align flat faces to the Front, Top, or Right plane so your sketches are in sensible orientations.

### Step 3 — Capture cross-sections
**View → Section View** — cut a plane through the mesh

Start a Sketch on that cutting plane and trace the profile with lines, arcs, and splines. These become your base sketches for modeling.

### Step 4 — Model over the reference
- **Extrude / Loft / Sweep** from your traced sketches
- **Shell** to match wall thickness visible in the mesh
- Add clips, bosses, and mounting features by referencing the mesh geometry for position and size

### Step 5 — Hide when done
Right-click `Graphic1` → **Hide Body**

The graphic body does not affect mass properties or drawings — it is reference only.

---

## Tips for Better Scans

- Scan in good, even lighting — avoid direct sunlight on the part
- Spray matte chalk or scanning spray on shiny or transparent parts before scanning (washes off with water)
- Scan all sides including the underside for a more complete mesh
- Export at highest resolution from your scanner software
- Use the STL export (not `.asc`) when available

---

## Troubleshooting

**"Loaded 0 points"**
The file format wasn't recognized. Try re-exporting from your scanner software as `.ply` or `.stl`.

**Output looks blobby or missing detail**
Use the scanner's STL output instead of the point cloud. The STL preserves the scanner's own meshing.

**Tool stops / window closes mid-processing**
Out of memory. Lower Reconstruction Detail, make sure Auto Downsample is ON, and close other programs. Large scans (250 MB+) need 8+ GB of available RAM for high detail settings.

**SolidWorks shows an error on the Mesh Body**
The mesh may still have open boundaries — normal for scans missing the back face. Use it as a Graphic Body for reference. It doesn't need to be a closed solid to be useful.

---

## Dependencies

Installed automatically by `install.bat`:

- [open3d](https://www.open3d.org/) — point cloud processing and Poisson reconstruction
- [pymeshfix](https://github.com/pyvista/pymeshfix) — mesh repair
- [customtkinter](https://github.com/TomSchimansky/CustomTkinter) — modern dark-themed GUI
- [numpy](https://numpy.org/) — array math
- [tkinterdnd2](https://github.com/pmgagne/tkinterdnd2) — drag-and-drop support

---

## License

MIT — free to use, modify, and share.
