"""The bounded first-alpha review catalog; importing it creates no graphics resources."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKENDS = ("matplotlib", "datoviz")


@dataclass(frozen=True)
class Case:
    id: str
    title: str
    group: str
    description: str
    expected: tuple[str, ...]
    script: str
    kind: str = "launch"
    scenario: str = ""
    limitations: tuple[str, ...] = ()
    video: bool = False
    backends: tuple[str, ...] = BACKENDS
    capture_size: tuple[int, int] | None = None

    def public(self) -> dict:
        value = asdict(self)
        value["runnable"] = self.kind != "reading"
        value["code"] = {"path": self.script, "content": (ROOT / self.script).read_text()}
        if self.kind == "motion":
            path = ROOT / "tools/review_media.py"
            source = path.read_text()
            recipes = [
                ast.get_source_segment(source, node)
                for node in ast.parse(source).body
                if isinstance(node, ast.FunctionDef)
                and node.name in ("motion_figure", "capture_motion")
            ]
            value["code"]["content"] += (
                "\n\n# Recording recipe in tools/review_media.py\n\n" + "\n\n".join(recipes)
            )
            value["code"]["path"] += " + tools/review_media.py"
        return value


CASES = (
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Pan/zoom changes only the intended panel; step corners, gaps, bar baselines, segment endpoints and widths remain intact.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; no pixel-parity claim.",
                "Gallery adaptations omit unsupported legends, shared-axis links, embedded line markers and error-bar caps.",
            ),
        )
        for name, title in (
            ("steps", "Step placement: pre, post and mid"),
            ("gaps", "Removed, masked and NaN samples"),
            ("stacked", "Three stacked signal panels"),
            ("grid", "Four-panel signal grid"),
            ("images", "Four nearest-sampled images"),
            ("scatter", "Size and color mapped scatter grid"),
            ("bars", "Grouped, stacked and horizontal bars"),
            ("histograms", "Opaque bar histograms"),
            ("errorbars", "Uncapped asymmetric error bars"),
            ("segments", "hlines, vlines and line segments"),
        )
    ),
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Marker shapes, orientation and point-sized extents match the reference and stay constant on screen during pan/zoom.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; no pixel-parity claim.",
                "Only disc, square, diamond and triangle markers; scatter shapes use linewidths=0 and line triangles markeredgewidth=0. Agg pixel-snaps marker centres; native markers are not snapped.",
            ),
        )
        for name, title in (
            ("markers", "Square, diamond and triangle scatter markers"),
            ("line-markers", "Solid lines with markers"),
        )
    ),
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Outline corners, baselines and stroke widths match the reference; each outline overlaps neighbouring fills in source order and stays point-sized during pan/zoom.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; no pixel-parity claim.",
                "Only opaque solid mitred rectangle edges and open unfilled step outlines; stepfilled/closed polygons, dashes, hatching and transparency are refused. Agg pixel-snaps rectilinear strokes; native strokes are not snapped.",
            ),
        )
        for name, title in (
            ("bar-outlines", "Bars with opaque edges and unfilled bars"),
            ("step-histograms", "Step histograms and stairs"),
        )
    ),
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Cell boundaries, masked (empty) cells and resolved colours match the reference; cells follow the data during pan/zoom.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; no pixel-parity claim.",
                "Flat rectilinear meshes only, with Matplotlib's resolved RGBA prebaked (no live colour scale or colorbar). Gouraud shading, curvilinear cells, edges and translucency are refused; native cells are not antialiased.",
            ),
        )
        for name, title in (
            ("pcolormesh", "Flat rectilinear pcolormesh"),
            ("pcolormesh-norms", "pcolormesh colour normalizations"),
        )
    ),
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Filled regions, crossings, gaps and layer order match the reference; fills follow the data during pan/zoom.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; no pixel-parity claim.",
                "Opaque fill_between/fill_betweenx/stackplot bands only, verified as monotone and split exactly into triangles; edges, transparency, hatching and general polygons are refused. Native fill edges are not antialiased.",
            ),
        )
        for name, title in (
            ("fill-between", "fill_between and fill_betweenx bands"),
            ("stackplot", "Stacked area plots"),
        )
    ),
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Contour shapes, level colours, widths, closed loops and layer order match the reference; lines follow the data during pan/zoom.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; no pixel-parity claim.",
                "Unlabelled, unfilled, opaque solid line contours with Matplotlib's resolved level colours prebaked (no live colour scale or colorbar). Labels, filled contours, dashed levels, translucency and hatching are refused.",
            ),
        )
        for name, title in (
            ("contours", "Line contours"),
            ("contour-overlays", "Contours over meshes and under lines"),
        )
    ),
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Point and image colours, colorbar ramps, limits, tick values/labels and colorbar labels match the reference.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; native colorbar placement and size differ; no pixel-parity claim.",
                "Vertical right-hand colorbars for disc scatters and scalar images only: GSP named colormaps (gray, viridis, magma, plasma, inferno, cividis) without custom extremes, linear Normalize, finite unmasked values. Colour-scaled image values are static (GSP frame image updates are RGBA8 only); scatter values update in place.",
            ),
        )
        for name, title in (
            ("colorbars", "Colorbars for scatters and images"),
            ("colorbar-ranges", "Colorbar ranges and explicit ticks"),
        )
    ),
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Edges, steps, category tick positions and labels match the reference; data follow pan/zoom.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; no pixel-parity claim.",
                "triplot edges are solid opaque Line2D runs; drawstyle 'steps' is steps-pre; invisible lines are skipped. String categories use stock converters only and become fixed explicit ticks (adding categories requires recreating the figure); dates and other converters are refused.",
            ),
        )
        for name, title in (
            ("triplot-steps", "triplot edges and the steps drawstyle"),
            ("categorical", "String category axes"),
        )
    ),
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Images, lines, markers, bars, contours and colorbars keep the reference painter order; overlays follow the image during pan/zoom.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; no pixel-parity claim.",
                "One fully opaque image per axes with other opaque artists; translucent or masked images with other artists stay refused until the translucency ordering engine request is resolved.",
            ),
        )
        for name, title in (
            ("image-overlays", "Opaque images with lines, markers and bars"),
            ("image-contours", "Images with contours and colorbars"),
        )
    ),
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Event ticks and coloured segments keep their positions, colours and widths during pan/zoom.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; no pixel-parity claim.",
                "eventplot ticks are solid opaque segments. Colour-mapped segments use Matplotlib's resolved RGBA per segment (no GSP colour scale), so they cannot take a colorbar; translucent or dashed segments stay refused.",
            ),
        )
        for name, title in (
            ("eventplot", "eventplot ticks"),
            ("multicolored-lines", "Colour-mapped line segments"),
        )
    ),
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Filled bins keep their edges, baselines and painter order with outlines and lines during pan/zoom; no gaps or overlaps between adjacent bins.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; no pixel-parity claim.",
                "Opaque unstroked fills only: one exact rectangle per bin (filled stairs) or an axis-aligned staircase polygon verified as a monotone band (stepfilled). Edges on fills, transparency, hatching and general polygons stay refused.",
            ),
        )
        for name, title in (
            ("filled-stairs", "Filled stairs"),
            ("stepfilled-histograms", "Stepfilled histograms"),
        )
    ),
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Hidden axes, missing ticks, single-axis grids and hidden spines stay as authored during pan/zoom.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; no pixel-parity claim. axis('off') panels use the whole panel natively.",
                "Empty tick records retain axis labels. Hiding an individual Cartesian axis keeps its visible spine.",
            ),
        )
        for name, title in (
            ("axis-visibility", "axis('off') and no-tick axes"),
            ("axis-grids-spines", "Single-axis grids and hidden spines"),
        )
    ),
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Spanning panels keep their cell unions and empty cells stay blank after resize and pan/zoom.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; no pixel-parity claim.",
                "Nonoverlapping spans only; insets, overlaps, twin/shared axes and constrained-layout positions that leave the source grid stay refused.",
            ),
        )
        for name, title in (
            ("subplot-mosaic", "subplot_mosaic spans"),
            ("gridspec-spans", "GridSpec spans and width ratios"),
        )
    ),
    *(
        Case(
            f"mpl-gallery-{name}",
            title,
            "Matplotlib gallery adaptations",
            "Native semantic conversion with ordinary Matplotlib as the reference; see the gallery scope notes.",
            (
                "All panels and labels remain legible after resize.",
                "Triangles and contour runs stay aligned with triplot edges during pan/zoom.",
            ),
            "examples/matplotlib_gallery.py",
            kind="native-lines",
            scenario=name,
            capture_size=(1000, 800),
            limitations=(
                "Independent axes with native theme, ticks and guide reserves; no pixel-parity claim.",
                "Flat triangles use Matplotlib's resolved RGBA (no colour scale); Gouraud shading, edges, translucency and tricontourf stay refused.",
            ),
        )
        for name, title in (
            ("tripcolor", "Flat tripcolor"),
            ("tricontour", "tricontour lines"),
        )
    ),
    Case(
        "measurements",
        "Measured signal",
        "Starting examples",
        "Measured samples over a reference line, with an explicit text annotation.",
        ("Samples and line share data coordinates.", "The annotation and axis values are legible."),
        "examples/launch_measurements.py",
    ),
    Case(
        "distribution",
        "Distribution and uncertainty",
        "Starting examples",
        "A histogram beside a mean curve and its filled uncertainty band.",
        ("Histogram bins match the fixed input sample.", "The line stays inside the filled band."),
        "examples/launch_distribution.py",
    ),
    Case(
        "scalar-image",
        "Scalar image and colorbar",
        "Starting examples",
        "A scalar field, linked colorbar and point overlays in the same data coordinates.",
        (
            "Overlays remain registered with the image.",
            "The colorbar shows the declared -1 to 1 range.",
        ),
        "examples/launch_scalar_image.py",
        scenario="scalar_image",
    ),
    Case(
        "linked-grid",
        "Mixed scientific figure",
        "Starting examples",
        "A 2×2 grid combines a line, scatter, histogram and a fitted 3D mesh.",
        (
            "All four panels contain the intended plot.",
            "The first two panels share programmatic x limits.",
        ),
        "examples/launch_linked_grid.py",
        scenario="linked_grid",
        limitations=("Linked limits do not synchronize native mouse navigation.",),
    ),
    Case(
        "geometry3d",
        "Mesh, spheres and vectors",
        "Starting examples",
        "A perspective scene with a mesh, two bounded spheres, vector glyphs and labels.",
        (
            "The fitted camera includes all geometry.",
            "Labels identify the intended objects.",
            "Explicit Lambert sphere lighting stays fixed in world coordinates during rotation.",
            "Matplotlib uses approximate element depth ordering during camera rotation.",
        ),
        "examples/launch_geometry3d.py",
        limitations=(
            "Matplotlib sorts mesh faces, spheres and whole vectors by representative depth. "
            "Intersections and overlapping depth ranges can still be incorrect; this is "
            "approximate painter ordering, not Datoviz's surface-depth buffer.",
        ),
    ),
    Case(
        "retained-points",
        "Update an existing point dataset",
        "Starting examples",
        "Points move and change color through the same retained session.",
        (
            "Before and after images differ.",
            "The update keeps the point count and native visual identity.",
        ),
        "examples/launch_retained_points.py",
        scenario="retained_points",
    ),
    Case(
        "points-markers",
        "Point and marker styles",
        "Focused cases",
        "Compare point sizes, marker shapes, colors and outlines.",
        ("Shapes are recognizable.", "Sizes and outlines remain useful at ordinary viewing scale."),
        "examples/review_live.py",
        kind="focus",
        scenario="points-markers",
    ),
    Case(
        "strokes",
        "Lines, caps and joins",
        "Focused cases",
        "Thick segments and polylines expose butt, round and square caps and different joins.",
        ("Endpoints and bends remain legible.", "No unintended gaps or long spikes appear."),
        "examples/review_live.py",
        kind="focus",
        scenario="strokes",
    ),
    Case(
        "primitives-pixels",
        "Pixels and primitives",
        "Focused cases",
        "Indexed triangles, lines and pixel-sized squares exercise bounded geometry.",
        ("Triangle and line placement agree with the inputs.", "Pixel sizes remain distinct."),
        "examples/review_live.py",
        kind="focus",
        scenario="primitives-pixels",
    ),
    Case(
        "textures",
        "Texture placement",
        "Focused cases",
        "Datoviz samples a four-color mesh texture. Matplotlib shows the source image as an explicit reference.",
        (
            "Both show red/green on top and blue/yellow below (UV v=0 is the bottom edge, "
            "image row 0 the top).",
            "Unsupported mesh sampling is reported rather than silently substituted.",
        ),
        "examples/review_live.py",
        kind="focus",
        scenario="textures",
        limitations=(
            "Matplotlib mesh texture sampling is unsupported; its image is a source reference.",
        ),
    ),
    Case(
        "transforms",
        "Data and screen transforms",
        "Focused cases",
        "A data-space shear and a normalized-screen scale/translation move separate meshes.",
        (
            "The two geometries occupy their intended locations.",
            "The annotation explains their coordinate spaces.",
        ),
        "examples/review_live.py",
        kind="focus",
        scenario="transforms",
    ),
    Case(
        "scientific-grid",
        "Scientific plotting grid",
        "Focused cases",
        "A filled band, positive/negative bars, histogram and vectors share a figure.",
        ("Negative bars extend below zero.", "Every panel is legible without overlap."),
        "examples/review_live.py",
        kind="focus",
        scenario="scientific-grid",
    ),
    Case(
        "flat-lambert",
        "Flat mesh lighting",
        "Focused cases",
        "A mesh with flat diffuse shading, generated face normals and ambient/directional light intent.",
        (
            "Face tones make geometry readable.",
            "The backend adaptations are acceptable for this alpha.",
        ),
        "examples/manual_live_compare.py",
        kind="gallery",
        scenario="flat-lambert",
        limitations=(
            "This adapter resolves flat-Lambert colors on the CPU; it is not native Datoviz lighting integration.",
        ),
    ),
    Case(
        "orthographic",
        "Orthographic 3D",
        "Focused cases",
        "Indexed primitive geometry and pixel-sized visuals through an orthographic camera.",
        (
            "Geometry remains visible without perspective foreshortening.",
            "Pixel footprints remain bounded.",
        ),
        "examples/manual_live_compare.py",
        kind="gallery",
        scenario="orthographic-3d",
    ),
    Case(
        "mesh-pick",
        "Bounded mesh-face picking",
        "Focused cases",
        "A sole visible triangle exercises the native single-mesh face query.",
        (
            "The focused native query returns the intended triangle.",
            "Unsupported and stale cases remain explicit in qualification logs.",
        ),
        "examples/review_live.py",
        kind="focus",
        scenario="mesh-pick",
        limitations=(
            "This does not establish frontmost picking across several visuals.",
            "Matplotlib shows an explicitly labelled analytic geometry reference only; "
            "it is not a native FACE query and implies no query parity.",
        ),
    ),
    Case(
        "mpl-native",
        "Matplotlib one-line native backend",
        "Motion and interaction",
        "An ordinary pyplot script with one native backend-selection call. Compare it with standard Matplotlib; this is the new user-facing entry point.",
        (
            "Datoviz remains responsive during fast dragging, zoom and resize.",
            "Titles, axes and data remain registered after resize and subsequent dragging.",
            "Run Both opens the two windows side by side; Stop Both closes both.",
        ),
        "examples/matplotlib_native.py",
        kind="native-pyplot",
        limitations=(
            "The Matplotlib window uses standard QtAgg: select its toolbar Pan/Zoom tools to interact.",
            "Native source limits stay authored until explicitly synchronized; native dragging does not invoke Matplotlib.",
            "This bounded scatter/image profile rejects unsupported plots without hybrid fallback; native theme and layout are adapted.",
        ),
    ),
    Case(
        "mpl-lines",
        "Matplotlib solid lines and gaps",
        "Motion and interaction",
        "An ordinary pyplot script with two solid curves and a gap in one curve.",
        (
            "Both curves, stroke widths and the gap remain correct during pan/zoom.",
            "Fast dragging and resize remain responsive without Matplotlib work.",
        ),
        "examples/matplotlib_lines.py",
        kind="native-lines",
        scenario="lines",
        limitations=(
            "Opaque lines only; dashes and embedded line markers are unsupported.",
            "Matplotlib uses its toolbar Pan/Zoom tools; Datoviz uses direct drag/wheel.",
        ),
    ),
    Case(
        "mpl-mixed",
        "Matplotlib lines and scatter",
        "Motion and interaction",
        "Two ordinary pyplot lines and samples share an axes and preserve painter order.",
        (
            "Samples cover the blue line and all data stays registered during navigation.",
            "Run Both and Stop Both work with independent side-by-side windows.",
        ),
        "examples/matplotlib_lines.py",
        kind="native-lines",
        scenario="mixed",
        limitations=(
            "Opaque line/scatter composition only; mixed images remain unsupported.",
            "Adding/removing artists or changing vertex counts/gap partitions requires recreating the figure.",
        ),
    ),
    Case(
        "mpl-dense",
        "Matplotlib dense-line opt-in",
        "Motion and interaction",
        "A 200,000-sample signal opts into ENVELOPE while the sparse reference remains STROKED.",
        (
            "The signal envelope and sparse reference remain registered during fast drag, zoom and resize.",
            "Reduction preserves the signal's visible extent; stroke details need not match Matplotlib.",
        ),
        "examples/matplotlib_dense.py",
        kind="native-pyplot",
        limitations=(
            "This explicit opt-in needs the RC4 path line-mode API; older runtimes reject it.",
            "ENVELOPE has no item picking. AUTO can retain STROKED on uncalibrated workloads.",
            "Dense means at least 100,000 samples and 100 samples per framebuffer pixel of panel width.",
        ),
    ),
    Case(
        "mpl-semantic",
        "Matplotlib semantic import",
        "Motion and interaction",
        "Compile a scatter/image figure once, release its Matplotlib source, then use an ordinary GSP session. This is the new native interaction path.",
        (
            "Datoviz dragging stays responsive during fast continuous input.",
            "Zoom, resize and post-resize dragging preserve panel registration.",
            "Both panels, titles and labels remain visible without overlap.",
        ),
        "examples/matplotlib_semantic.py",
        kind="semantic",
        limitations=(
            "Native theme, ticks and layout adapt the source; pixel parity is not promised.",
            "The Matplotlib column is GSP's reference adapter and intentionally uses Matplotlib while rendering.",
        ),
    ),
    Case(
        "camera-motion",
        "Camera orbit, pan and zoom",
        "Motion and interaction",
        "A scripted camera sequence changes a static mesh's view, then returns to its starting pose.",
        ("No unexpected clipping occurs.", "Camera motion and the reset are understandable."),
        "examples/gallery_04_camera_sequence.py",
        kind="motion",
        scenario="camera",
        video=True,
        limitations=(
            "The video shows programmatic snapshots. Open the native window to try live orbit, pan and zoom.",
        ),
    ),
    Case(
        "point-motion",
        "Retained point motion",
        "Motion and interaction",
        "A fixed-size point dataset moves and changes color without replacing its native visual.",
        (
            "Motion is visible throughout the clip.",
            "The session revision advances while visual identity stays fixed.",
        ),
        "examples/launch_retained_points.py",
        kind="motion",
        scenario="points",
        video=True,
    ),
    Case(
        "image-motion",
        "Image navigation and overlays",
        "Motion and interaction",
        "Programmatic pan and zoom change the image view while points remain registered and the color scale stays fixed.",
        ("Image and overlay positions agree.", "Colorbar values remain unchanged."),
        "examples/launch_scalar_image.py",
        kind="motion",
        scenario="image",
        video=True,
    ),
    Case(
        "mixed-motion",
        "Independent mixed-panel views",
        "Motion and interaction",
        "A scripted sequence changes 2D limits first and the 3D camera second.",
        (
            "Only the intended panel changes at each stage.",
            "The frame remains coherent across both projections.",
        ),
        "examples/gallery_mixed_panels.py",
        kind="motion",
        scenario="mixed",
        video=True,
        limitations=(
            "This clip uses programmatic changes. Raw native gesture routing has a separate automated check.",
        ),
    ),
    Case(
        "resize-motion",
        "Figure size and layout",
        "Motion and interaction",
        "The same mixed figure is rendered at small and large extents, fitted into a fixed video frame.",
        (
            "Both panels stay visible at each size.",
            "This demonstrates rerendered layout, not physical window-resize acceptance.",
        ),
        "examples/gallery_mixed_panels.py",
        kind="motion",
        scenario="resize",
        video=True,
        limitations=(
            "A caller-supplied fixed layout must be rerendered after resize or scale changes.",
        ),
    ),
    Case(
        "scope",
        "First-alpha scope",
        "Release decisions",
        "Read the capabilities and explicit exclusions before deciding whether the alpha is useful.",
        (
            "The six starting examples cover the intended first audience.",
            "Deferred features are acceptable for this launch.",
        ),
        "docs/first-release.md",
        kind="reading",
        backends=(),
    ),
    Case(
        "installation",
        "Installation and package evidence",
        "Release decisions",
        "Review producer-only and backend combinations, source-distribution installation and exact runtime provenance.",
        (
            "The documented installation route is clear.",
            "Candidate checks are separate from final artifact and index availability.",
        ),
        "docs/installation.md",
        kind="reading",
        backends=(),
    ),
    Case(
        "release-boundary",
        "Remaining release gates",
        "Release decisions",
        "Review physical-platform exclusions, experimental interaction and the coordinated final-release boundary.",
        (
            "No automated result is mistaken for a human acceptance.",
            "The remaining decisions have explicit owners and limits.",
        ),
        "docs/release-readiness.md",
        kind="reading",
        backends=(),
    ),
)
BY_ID = {case.id: case for case in CASES}


def get_case(identifier: str) -> Case:
    try:
        return BY_ID[identifier]
    except KeyError:
        raise ValueError(f"unknown review case: {identifier}") from None
