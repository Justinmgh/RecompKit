# Build 30 – dependency workspaces
- Schema 2 application workspace_targets (1–16 distinct named modules under modules/<name>),
  workspace_links (direct link targets), workspace_runtime (runtime-only frameworks).
- Stable topological sort with cycle, unknown, duplicate, self-edge and unreachable rejection.
- Static archive leaves, framework nodes with declared direct dependencies, app root.
  All generated frameworks embedded flat under Frameworks; dynamic nodes use @loader_path/..
  and app uses @executable_path/Frameworks. Only explicit direct edges linked.
- Temporary per-run artifacts and module diagnostics; app report carries module summaries,
  stage log and root-level metrics (not aggregated module cache metrics). Sources unchanged.
- Optional compatible prebuilt app frameworks staged automatically; no network downloads.
  No nested workspaces, static-to-static graph edges, framework resources, independent parallel
  compiler calls or workspace A/B benchmark. Single-product host exporter refuses workspace.
- Host CMake planner reads configured File API, requires explicit reviewed edges and outputs
  a graph draft. Not CMake execution or automatic full source conversion on iPad.
- Runtime lab: static C++ archive -> base framework -> engine framework -> app via dlopen.
  Expected ABI 30; result 12934. Linux equivalent and simulated Vulkan function path verified;
  real iPad build, signing and dynamic loader still require acceptance.
- Optional MoltenVK instance creation and physical-device enumeration; not device creation,
  command submission or rendering. Requires user-supplied compatible framework. Vulkan ABI
  references: https://docs.vulkan.org/refpages/latest/refpages/source/VkInstanceCreateInfo.html ,
  https://docs.vulkan.org/refpages/latest/refpages/source/vkEnumeratePhysicalDevices.html ,
  https://docs.vulkan.org/refpages/latest/refpages/source/VK_KHR_portability_enumeration.html .
- No GitHub writes, Actions or Copilot; no game code/assets.
