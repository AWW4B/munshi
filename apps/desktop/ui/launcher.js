// Munshi Desktop's first page. A shop owner has nothing to choose or type here: the app opens the Munshi login and signup straight
// away. Where the service lives is built into the app (BUILD_CLOUD_URL in src-tauri/src/main.rs), and the screens that follow are the
// same ones the phone uses. A developer points the app at a source folder with scripts/dev-desktop.ps1, not here.
const { invoke } = window.__TAURI__.core;

const $ = (id) => document.getElementById(id);

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// The shop server needs a few seconds to start, and the app asks for it the moment it opens, so the first answers are "still starting".
// Ask again for up to a minute before saying anything is wrong, and then say what actually went wrong, not a guess.
async function openMunshi() {
  $("state").textContent = "Opening Munshi…";
  $("detail").textContent = "";
  $("retry-box").hidden = true;
  let last = null;
  for (let attempt = 0; attempt < 30; attempt++) {
    try {
      await invoke("open_shop", { page: null });
      return;
    } catch (error) {
      last = error;
      console.error(error);
      await pause(2000);
    }
  }
  $("state").textContent = "Munshi could not open.";
  $("detail").textContent = String(last?.message || last || "It did not start.");
  $("retry-box").hidden = false;
}

$("retry").addEventListener("click", openMunshi);
openMunshi();
