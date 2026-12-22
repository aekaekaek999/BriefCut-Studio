let PRESETS = [];
let ACTIVE_PRESET_ID = "peace-por";

// Tab Navigation
document.querySelectorAll(".nav-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

// Load Presets
async function loadPresets() {
  const res = await fetch("/api/presets");
  const data = await res.json();
  PRESETS = data.presets || [];
  renderPresets();
}

function renderPresets() {
  const strip = document.getElementById("pipeline-presets");
  strip.innerHTML = PRESETS.map(
    (p) => `
    <button class="preset-chip ${p.id === ACTIVE_PRESET_ID ? "active" : ""}" data-id="${p.id}">
      ${p.name}
    </button>`
  ).join("");

  strip.querySelectorAll(".preset-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      ACTIVE_PRESET_ID = chip.dataset.id;
      renderPresets();
    });
  });

  const list = document.getElementById("presets-list");
  list.innerHTML = PRESETS.map((p) => {
    const sn = p.style_notes || {};
    const colors = [sn.normal_color, sn.highlight_color, sn.highlight_color_2, sn.stroke_color].filter(Boolean);
    return `
      <div class="preset-card">
        <div class="preset-card-head">
          <div class="preset-card-title">${p.name}</div>
          <span class="pill-state">${p.badge || `${p.width}×${p.height}`}</span>
        </div>
        <div class="preset-card-meta">
          <div>Resolution: <b>${p.width}×${p.height}</b> @ ${p.fps}fps</div>
          <div>Trim Silence: <b>${p.trim_silence ? "ON" : "OFF"}</b> (${p.silence_db} dB)</div>
          <div>SRT Max Chars: <b>${p.srt_rules?.max_chars || 22}</b> | Omit ครับ: <b>${p.srt_rules?.omit_khrap ? "Yes" : "No"}</b></div>
        </div>
        <div class="swatch-row">
          ${colors.map((c) => `<div class="swatch" style="background:${c}" title="${c}"></div>`).join("")}
        </div>
      </div>
    `;
  }).join("");
}

// Run Auto Pipeline
document.getElementById("btn-run-pipeline").addEventListener("click", async () => {
  const projectDir = document.getElementById("inp-project-dir").value.trim();
  const driveUrl = document.getElementById("inp-drive-url").value.trim();
  const briefPdf = document.getElementById("inp-brief-pdf").value.trim();
  const orientation = document.getElementById("inp-orientation").value;
  const runSrt = document.getElementById("chk-srt").checked;
  const runBg = document.getElementById("chk-bg").checked;
  const keepAudio = document.getElementById("chk-keep-audio").checked;

  if (!projectDir) {
    alert("กรุณาระบุโฟลเดอร์งานปลายทาง (Project Folder Path)");
    return;
  }

  const btn = document.getElementById("btn-run-pipeline");
  const badge = document.getElementById("job-badge");
  const consoleEl = document.getElementById("pipeline-console");
  const resultBox = document.getElementById("pipeline-result");

  btn.disabled = true;
  resultBox.classList.add("hidden");
  badge.className = "pill-state running";
  badge.textContent = "Running...";
  consoleEl.innerHTML = `<div class="log-muted">Starting job...</div>`;

  const res = await fetch("/api/run-pipeline", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      project_dir: projectDir,
      preset_id: ACTIVE_PRESET_ID,
      brief_pdf_path: briefPdf,
      drive_brief_url: driveUrl,
      orientation: orientation,
      run_whisper_srt: runSrt,
      run_bg_remove: runBg,
      keep_footage_audio: keepAudio,
    }),
  });
  const { job_id } = await res.json();

  const poll = setInterval(async () => {
    const jr = await fetch(`/api/jobs/${job_id}`);
    const job = await jr.json();
    consoleEl.innerHTML = job.logs
      .map((l) => `<div class="${l.startsWith("ERROR") ? "log-err" : "log-ok"}">${l}</div>`)
      .join("");
    consoleEl.scrollTop = consoleEl.scrollHeight;

    if (job.status === "done" || job.status === "error") {
      clearInterval(poll);
      btn.disabled = false;
      badge.className = `pill-state ${job.status}`;
      badge.textContent = job.status === "done" ? "Completed" : "Error";
      if (job.status === "done" && job.result) {
        resultBox.classList.remove("hidden");
        window.__LAST_RESULT__ = job.result;
        document.getElementById("result-meta").innerHTML = `
          <div><b>XML:</b> ${job.result.xml_path}</div>
          <div><b>SRT:</b> ${job.result.srt_path || "-"}</div>
          <div><b>Duration:</b> ${job.result.duration_seconds}s (${job.result.scenes_count} scenes, ${job.result.visuals_count} visuals)</div>
          <button class="btn-primary mt-12" onclick="sendToPremiere()">🎬 ส่งเข้า Premiere Pro ทันที (Import XML + SRT)</button>
        `;
        // Auto-import straight into Premiere Pro Timeline when running inside CEP Panel!
        if (window.parent && window.parent !== window) {
          sendToPremiere();
        }
      }
    }
  }, 800);
});

// Batch Remove BG
["lum", "sat", "feather"].forEach((k) => {
  const rng = document.getElementById(`rng-${k}`);
  const val = document.getElementById(`val-${k}`);
  rng.addEventListener("input", () => (val.textContent = rng.value));
});

document.getElementById("btn-run-bg").addEventListener("click", async () => {
  const paths = document
    .getElementById("inp-bg-files")
    .value.split("\n")
    .map((s) => s.trim().replace(/^"|"$/g, ""))
    .filter(Boolean);
  if (!paths.length) return alert("กรุณาวาง Path ไฟล์ภาพอย่างน้อย 1 ไฟล์");

  const con = document.getElementById("bg-console");
  con.innerHTML = `<div class="log-muted">Processing ${paths.length} image(s)...</div>`;

  const res = await fetch("/api/remove-bg", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      file_paths: paths,
      lum_thresh: Number(document.getElementById("rng-lum").value),
      sat_thresh: Number(document.getElementById("rng-sat").value),
      feather: Number(document.getElementById("rng-feather").value),
    }),
  });
  const data = await res.json();
  con.innerHTML = data.results
    .map((r) =>
      r.error
        ? `<div class="log-err">✖ ${r.input}: ${r.error}</div>`
        : `<div class="log-ok">✔ ${r.output} (${r.width}×${r.height}, removed ${r.removed_percent}% bg)</div>`
    )
    .join("");
});

// Save New Preset
document.getElementById("btn-save-preset").addEventListener("click", async () => {
  const id = document.getElementById("new-p-id").value.trim();
  const name = document.getElementById("new-p-name").value.trim();
  const [w, h, fps] = document.getElementById("new-p-res").value.split("x").map(Number);
  if (!id || !name) return alert("กรุณากรอก Preset ID และชื่อ Preset");

  await fetch("/api/presets", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      id,
      name,
      client: name,
      badge: `${w}×${h}`,
      width: w,
      height: h,
      fps,
      outro_seconds: 3.0,
      trim_silence: true,
      silence_db: -35,
      auto_remove_bg: false,
      srt_rules: { single_line: true, max_chars: 22, omit_khrap: true, space_before_mai_yamok: true, capitalize_english: true },
      style_notes: { font: "Anuphan-Bold", normal_color: "#FFFFFF", highlight_color: "#6C7BFF", stroke_color: "#000000" },
      folders: ["00_Brief", "01_Voice_Over", "02_Footage", "03_Subtitles", "04_Music_SFX", "05_Premiere_Project", "06_Export"],
    }),
  });
  document.getElementById("new-p-id").value = "";
  document.getElementById("new-p-name").value = "";
  await function sendToPremiere() {
  const r = window.__LAST_RESULT__;
  if (!r) return;
  if (window.parent && window.parent !== window) {
    window.parent.postMessage({ type: "BRIEFCUT_IMPORT", xmlPath: r.xml_path, srtPath: r.srt_path }, "*");
  } else {
    alert("เปิด BriefCut Studio ผ่านแผงใน Premiere Pro (Window > Extensions > BriefCut Studio) เพื่อส่งเข้าโปรเจกต์อัตโนมัติได้เลยครับ\n\nXML: " + r.xml_path);
  }
}

function setUpdateBtnState(hasUpdate) {
  const btn = document.getElementById("btn-auto-update");
  btn.textContent = "อัปเดต";
  if (hasUpdate) {
    btn.style.background = "linear-gradient(135deg, #16a34a, #22c55e)";
    btn.style.boxShadow = "0 6px 18px rgba(34, 197, 94, 0.35)";
  } else {
    btn.style.background = "linear-gradient(135deg, #dc2626, #ef4444)";
    btn.style.boxShadow = "0 6px 18px rgba(239, 68, 68, 0.25)";
  }
}

async function checkUpdateStatus() {
  try {
    const r = await fetch("/api/check-update");
    const d = await r.json();
    setUpdateBtnState(Boolean(d.has_update));
  } catch (_) {
    setUpdateBtnState(false);
  }
}

document.getElementById("btn-auto-update").addEventListener("click", async () => {
  const cfgRes = await fetch("/api/config");
  const cfg = await cfgRes.json();
  let repo = cfg.github_repo || "";
  if (!repo) {
    repo = prompt("ใส่ลิงก์หรือชื่อ GitHub Repo (เช่น username/BriefCut-Studio):");
    if (!repo) return;
  }
  const btn = document.getElementById("btn-auto-update");
  btn.disabled = true;
  btn.textContent = "กำลังอัปเดต...";
  try {
    const res = await fetch("/api/update", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ github_repo: repo, branch: cfg.branch || "main" }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Update failed");
    setUpdateBtnState(false); // Red = already updated!
    alert("✅ " + data.message);
  } catch (e) {
    alert("❌ อัปเดตไม่สำเร็จ: " + e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "อัปเดต";
  }
});

checkUpdateStatus();
loadPresets();
});

function sendToPremiere() {
  const r = window.__LAST_RESULT__;
  if (!r) return;
  if (window.parent && window.parent !== window) {
    window.parent.postMessage({ type: "BRIEFCUT_IMPORT", xmlPath: r.xml_path, srtPath: r.srt_path }, "*");
  } else {
    alert("เปิด BriefCut Studio ผ่านแผงใน Premiere Pro (Window > Extensions > BriefCut Studio) เพื่อส่งเข้าโปรเจกต์อัตโนมัติได้เลยครับ\n\nXML: " + r.xml_path);
  }
}

function setUpdateBtnState(hasUpdate) {
  const btn = document.getElementById("btn-auto-update");
  btn.textContent = "อัปเดต";
  if (hasUpdate) {
    btn.style.background = "linear-gradient(135deg, #16a34a, #22c55e)";
    btn.style.boxShadow = "0 6px 18px rgba(34, 197, 94, 0.35)";
  } else {
    btn.style.background = "linear-gradient(135deg, #dc2626, #ef4444)";
    btn.style.boxShadow = "0 6px 18px rgba(239, 68, 68, 0.25)";
  }
}

async function checkUpdateStatus() {
  try {
    const r = await fetch("/api/check-update");
    const d = await r.json();
    setUpdateBtnState(Boolean(d.has_update));
  } catch (_) {
    setUpdateBtnState(false);
  }
}

document.getElementById("btn-auto-update").addEventListener("click", async () => {
  const cfgRes = await fetch("/api/config");
  const cfg = await cfgRes.json();
  let repo = cfg.github_repo || "";
  if (!repo) {
    repo = prompt("ใส่ลิงก์หรือชื่อ GitHub Repo (เช่น username/BriefCut-Studio):");
    if (!repo) return;
  }
  const btn = document.getElementById("btn-auto-update");
  btn.disabled = true;
  btn.textContent = "กำลังอัปเดต...";
  try {
    const res = await fetch("/api/update", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ github_repo: repo, branch: cfg.branch || "main" }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Update failed");
    setUpdateBtnState(false); // Red = already updated!
    alert("✅ " + data.message);
  } catch (e) {
    alert("❌ อัปเดตไม่สำเร็จ: " + e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = "อัปเดต";
  }
});

checkUpdateStatus();
loadPresets();
