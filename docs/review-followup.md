# Review follow-up, December 8

Maintainer assessments remain the authority for human acceptance. The findings below record investigation outcomes; they do not replace saved verdicts or imply approval of another runtime.

| Report | Investigation outcome | Remaining acceptance |
| --- | --- | --- |
| Fast dragging in the retired hybrid controller/backend | The hybrid Matplotlib hot loop remained too slow and has been removed. | The semantic importer and one-line native backend passed real-input qualification and were approved by the maintainer on 2026-12-08. Historical hybrid issues remain archived; there is no hybrid fallback. |
| Missing Datoviz mesh-pick text | The example authored no native-visible title; only the Matplotlib reference added one. The example now authors its shared title through the public producer API. | Regenerate the paired candidate captures and recheck the visible title and actual sole-mesh native hit. |
| Matplotlib marker text escaping the plot | Not reproduced in the exact current candidate. Four live-session regressions cover dragging across all edges and resizing, while preserving the title. | Keep the maintainer note; recheck the precise observation if it recurs. No speculative rendering change was made. |
| Matplotlib mesh/sphere/vector depth | Approximate ordering is enabled and preserved during live orbit. Vectors in this example intersect sphere volumes, which representative-depth ordering cannot resolve. | This remains an explicit approximation limit. No per-pixel depth support is claimed. |
| Datoviz grids over opaque bars | Native transparent-pass scheduling overrides the grid's negative layer. Changing opacity would mask the defect. | Native grid-underlay composition and downstream pixel checks are required; see the engine request list. |

See [Datoviz RC4 requests](https://github.com/vispy/gsp/blob/main/docs/datoviz-rc4-requests.md) for the grid acceptance contract and [release readiness](release-readiness.md) for publication gates. Passing tests or updated screenshots do not close a recorded human issue automatically.
