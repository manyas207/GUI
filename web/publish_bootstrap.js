/**
 * Boot the dashboard in published (static) mode for GitHub Pages viewers.
 */
(function () {
  if (!window.GF_PUBLISHED_MODE) return;

  const gf = window.GfFrame;
  if (!gf) return;

  gf.state.appMode = "published";
  gf.state.chatSeed = null;

  async function loadPublishedProject() {
    const root = window.GF_PUBLISH_ROOT || ".";
    const manifestRes = await fetch(`${root}/manifest.json`);
    if (!manifestRes.ok) throw new Error("Could not load published project.");
    const manifest = await manifestRes.json();

    let chatSeed = null;
    try {
      const seedRes = await fetch(`${root}/chat_seed.json`);
      if (seedRes.ok) chatSeed = await seedRes.json();
    } catch {
      /* optional */
    }

    gf.state.projectData = manifest;
    gf.state.projectId = manifest.id;
    gf.state.projectModelId = manifest.model_id || "lst";
    gf.state.chatSeed = chatSeed;
    gf.syncProjectCityList();
    gf.applyDashboardShell(gf.state.projectModelId);
    gf.updateModeChrome();
    gf.resetChat?.(manifest.id);
    return manifest;
  }

  document.addEventListener("DOMContentLoaded", () => {
    const run = async () => {
      try {
        await gf.ensureAdapterModels();
        await loadPublishedProject();
        gf.activate();
      } catch (error) {
        const el = document.getElementById("gfMapEmpty");
        if (el) {
          el.textContent = error.message || "Could not load published project.";
          el.classList.remove("hidden");
        }
      }
    };
    if (gf.activate) {
      run();
    } else {
      window.addEventListener("load", run);
    }
  });
})();
