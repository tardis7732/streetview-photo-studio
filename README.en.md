# Street View Photo Studio

[한국어](README.md) · [English](README.en.md)

**A Windows app that turns a Google Street View link into photographs, cubemaps, and 360° environment maps.**

Load a panorama, draw a rectangle, choose an aspect ratio and projection, and preview the photograph before saving it. A separate **Export full map** panel offers a six-face cubemap or a single 360° environment map.

**Current release: 3.1.0** · [Download for Windows](https://github.com/tardis7732/streetview-photo-studio/releases/latest/download/StreetViewPhotoStudio.exe) · [Release notes and files](https://github.com/tardis7732/streetview-photo-studio/releases/latest)

![The English photo editor with the source panorama and reprojected preview](docs/screenshots/05-english-editor.png)

## Quick start

1. Download **StreetViewPhotoStudio.exe**. No separate Python installation or GPU is needed.
2. Open the desired **Street View panorama** in Google Maps and copy its URL.
3. Paste the URL at the top of the app and click **Load from link**.
4. Choose an **Aspect ratio** and drag over the source panorama to select an area.
5. Check the photo preview, then click **Save selected photo**.

The default output location is `Downloads/StreetView`. **Open output folder** opens the most recent completed export. Every export gets a new folder, so earlier files are not overwritten.

Use a URL copied from inside Street View. A regular place or map URL may not contain a panorama ID. The app uses the exact linked panorama and does not substitute another date or a nearby location.

## Switch between Korean and English

Open **설정 / Settings** at the top right, then choose **한국어** or **English** under **Language / 언어**. The language changes immediately while keeping the loaded source, selection, aspect ratio, projection, and export options.

Buttons, dropdowns, empty-state hints, progress messages, and app-owned error messages are translated together. The preference is stored in `%LOCALAPPDATA%/StreetViewPhotoStudio/settings.json` and restored on the next launch. Native Windows file-dialog buttons follow the operating system language.

![Language settings](docs/screenshots/06-language-settings.png)

## Choose a projection

| Option | Best for | Maximum horizontal selection |
| --- | --- | --- |
| **Standard · Rectilinear** | Conventional photographs with straight architectural lines | **110°** |
| **Wide · Panini** | A wider view with less edge stretching; some horizontal lines may curve | **160°** |
| **Extra wide · Cylindrical** | Long street or harbor views, accepting more curvature | **300°** |

Start around **60–90°** for a conventional photograph. Choose **Extra wide · Cylindrical** for a longer view. Cylindrical photo export still produces one cropped PNG at the selected aspect ratio; it is separate from full 360° export.

No flat projection can perfectly preserve straight lines, edge proportions, and a very wide field of view at the same time. Adjust the box and projection while checking the preview.

## Aspect-ratio presets

**1:1 · 4:3 · 3:2 · 16:9 · 2:1 · 2.35:1 · 2.5:1**

The selection follows the chosen ratio, and the saved photograph uses integer pixel dimensions with that exact ratio.

## Selection controls

| Action or indicator | Meaning |
| --- | --- |
| Drag over the panorama | Create a selection |
| Drag inside the box | Move the selection |
| Drag a corner | Resize the selection |
| **Shift + drag** / **Reset selection** | Start a new selection |
| **Rotate panorama** | Move the panorama seam so subjects split across the edges can be selected together |
| Blue box | Selected source area |
| Orange outline | Area included in the exported photograph |
| **Enter**, with the source canvas focused | Create a centered selection |
| **Arrow keys** / **Shift + arrow keys** | Move the selection in small / larger steps |

Reprojecting a rectangle from a spherical panorama changes its boundary. The photo frame is fitted inside the selection so that pixels outside the selected area are excluded. Some edges can therefore be trimmed; check the orange outline and preview.

If the selection exceeds a projection's supported range, the app displays guidance. Reduce the selection or choose a wider projection.

## Resolution

- **Source quality**: Quick / Standard / Maximum requests the resolution available for that exact panorama. Standard uses zoom 4 and Maximum uses zoom 5; actual dimensions depend on the source.
- **Maximum width**: 1920px / 3840px / Keep source detail. The source resolution and selected area determine the final photo dimensions.
- Export reprojects the **full-resolution source**, rather than capturing the small preview. It respects the selected aspect ratio and avoids unnecessary enlargement beyond the source's center detail.

## Full-map export: two choices

Use the **Export full map** panel on the lower right. Both choices use the **entire original 360° panorama**, independently of the photo selection. Viewer rotation is not applied to full-map exports.

| Choice | Output | Options |
| --- | --- | --- |
| **6-face cubemap** | Six square PNGs, each with a 90° field of view | 1024 / 1280 / 2048px per face |
| **360° map** | One **2:1 equirectangular** panorama | **PNG** or **HDR** |

### 360° environment map

This is an environment background suitable for 3D software. It retains the original dimensions: an 8192×4096 source exports as 8192×4096.

- **PNG · Source colors** preserves the original RGB pixels.
- **HDR · Linear RGB** converts sRGB to linear RGB and writes a Radiance `.hdr` file.

**Street View imagery is LDR. Saving an HDR file does not recover additional sun or light-source brightness from a real HDR capture.** The output can be used as an environment background, but it does not have the captured dynamic range of a lighting HDRI. The accompanying manifest records this limitation and the color space.

### Six-face cubemap

| File | Direction |
| --- | --- |
| `front.png` | Front |
| `right.png` | Right |
| `back.png` | Back |
| `left.png` | Left |
| `up.png` | Up |
| `down.png` | Down |

Directions are relative to the **original panorama**, which may differ from geographic north or the direction shown in the Google Maps URL. Calibration uses CV coordinates: **+X right, +Y down, +Z forward**.

## Output files

```text
StreetView/
├─ Photo_<time>_<unique-id>/
│  ├─ photo.png
│  └─ photo.json          # Source information, selection, projection, dimensions
├─ Cubemap_<time>_<unique-id>/
│  ├─ manifest.json       # Source information and face calibration matrices
│  └─ cubemap/
│     ├─ front.png
│     ├─ right.png
│     ├─ back.png
│     ├─ left.png
│     ├─ up.png
│     └─ down.png
└─ Environment_<time>_<unique-id>/
   ├─ manifest.json       # Source information, map format, color space
   └─ environment.png     # Or environment.hdr, according to your selection
```

Saving a selected photograph does not automatically export the full panorama or cubemap.

## Requirements and scope

- The downloadable application is for **64-bit Windows** and needs an internet connection to collect a panorama.
- No Gaussian model, separate 3D viewer, GPU, or Google API-key entry is required.
- Currently supports **Google-captured Street View**. User-uploaded Photo Spheres are not supported.
- Expired or inaccessible panorama IDs produce an error. Collection may be affected by changes to Google's services.
- No generative AI, inpainting, or removal of people, vehicles, sky, or ground is used. Source content and capture dates are retained.
- In smaller windows, scroll the right-hand settings panel to reach the lower export controls.

## Run from source

Use **Python 3.11 or later**. Installing the requirements also installs `streetlevel`'s dependencies. These steps are unnecessary when using the Windows executable.

```powershell
git clone https://github.com/tardis7732/streetview-photo-studio.git
cd streetview-photo-studio
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

For development and offline verification, an existing panorama can be opened through the command line:

```powershell
python main.py --image panorama.png
```

The CLI can collect a full panorama PNG and cubemap directly:

```powershell
python main.py --cli --url "GOOGLE_STREET_VIEW_URL" --output ./saved --only both
```

## Tests and build

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
.\build.ps1
```

The build produces `dist/StreetViewPhotoStudio.exe`. Verify its SHA256 against `SHA256SUMS.txt` in the release.

The suite contains **55 passing tests**, covering exact panorama IDs, tile stitching, cube orientation, projection boundaries, aspect ratios, environment-map pixel preservation, independent HDR decoding, export cleanup, translated messages, and language-preference persistence and failure recovery. GUI checks cover live language switching and selection retention. Photo, cube, and 8192×4096 PNG/HDR exports have been checked in the source GUI; HDR orientation and linear RGB were also verified with an independent OpenCV decoder. Executable build, bundled modules, resources, and version are checked separately.

## Credits

Panorama metadata and tile URLs use [streetlevel 0.13.0](https://github.com/sk-zk/streetlevel). The interface uses CustomTkinter and follows relevant layout, typography, contrast, and state-feedback guidance from [UI UX Pro Max](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill).

See [NOTICE.md](NOTICE.md) and [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt) for attribution and distribution scope. Street View imagery in screenshots belongs to Google and other applicable providers. This is not an official Google, Carrot, or Toss product, and it does not use their official branding or design-system assets.
