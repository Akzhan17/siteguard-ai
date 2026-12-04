const select = id => document.getElementById(id);
const video = select("feed");
let mode = "off";
let replayLabel = "Prerecorded demo slideshow";
let stream;
let generation = 0, timer, pending, monitoring = false;
const active = new Set(), lastEvent = new Map();
const timeline = [];
function renderTimeline() {
  select("proposals").replaceChildren(...timeline.map(event => {
    const item = document.createElement("li");
    item.textContent = [event.at, tr(event.source), tr(event.label), event.count, tr("Pending Review")].join(" · ");
    return item;
  }));
}
function proposed(report) {
  for (const [label, present] of [["Potential PPE violations", report.summary.violations], ["Workers inside zone", report.zone_observations?.length]]) {
    if (!present) { active.delete(label); continue; }
    const now = Date.now();
    if (active.has(label) || now - (lastEvent.get(label) || 0) < seconds("cooldown", 30, 3600) * 1000) continue;
    active.add(label); lastEvent.set(label, now);
    timeline.unshift({at: report.created_at || new Date(now).toISOString(),
                      source: mode === "demo" ? replayLabel : "Camera", label, count: present});
    if (timeline.length > 50) timeline.pop();
    renderTimeline();
  }
}
function seconds(id, fallback, max) {
  return Math.min(max, Math.max(2, Number(select(id).value) || fallback));
}
async function tick(run) {
  if (!monitoring || run !== generation) return;
  const start = performance.now();
  await inspect(false);
  if (monitoring && run === generation) timer = setTimeout(() => tick(run), Math.max(0, seconds("interval", 2, 60)*1000 - (performance.now()-start)));
}
let dictionaries = {};
let language = localStorage.getItem("qorgan-locale") || "kk";
let state = "Camera offline";
let projectOptions = [];
let operationsPending = false;
let operationsCheckedAt = 0;
const tr = value => dictionaries[language]?.[value] || value;
function status(value) {
  state = value;
  select("state").textContent = tr(value);
}
function controls() {
  select("keep").disabled = mode !== "camera";
  select("project").disabled = mode !== "camera" || monitoring;
  select("monitor").disabled = mode === "off" || monitoring || !!pending;
  select("halt").disabled = !monitoring;
  select("inspect").disabled = mode === "off" || monitoring || !!pending;
  select("save").disabled = mode !== "camera" || monitoring || !!pending;
}
function translate() {
  document.documentElement.lang = language;
  document.querySelectorAll("[data-t]").forEach(el => { el.textContent = tr(el.dataset.t); });
  document.querySelectorAll("[data-alt]").forEach(el => { el.alt = tr(el.dataset.alt); });
  select("cameras").setAttribute("aria-label", tr("Camera"));
  status(state);
  renderTimeline();
  setProjects();
}
function stopFeed() {
  generation++; monitoring = false; clearTimeout(timer);
  active.clear(); lastEvent.clear();
  select("keep").checked = false;
  select("analysis").removeAttribute("src");
  select("capture").width = select("capture").height = 0;
  if (stream) stream.getTracks().forEach(track => track.stop());
  stream = undefined;
  video.pause();
  video.srcObject = null;
  video.removeAttribute("src");
  video.load();
  select("analysis").hidden = true;
  select("workers").textContent = select("violations").textContent = select("occupancy").textContent = "—";
  mode = "off";
  status("Camera offline");
  controls();
}
async function devices() {
  if (!navigator.mediaDevices) return;
  const selected = select("cameras").value;
  const all = await navigator.mediaDevices.enumerateDevices();
  const cameras = all.filter(device => device.kind === "videoinput");
  select("cameras").replaceChildren(...cameras.map((camera, index) =>
    new Option(camera.label || `${tr("Camera")} ${index + 1}`, camera.deviceId)));
  if (cameras.some(camera => camera.deviceId === selected)) select("cameras").value = selected;
}
async function inspect(persist) {
  if (!video.videoWidth || mode === "off" || pending) return;
  const run = generation, controller = new AbortController();
  pending = controller; controls();
  const capturedMode = mode;
  select("inspect").disabled = select("save").disabled = true;
  try {
    const canvas = select("capture");
    const scale = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight));
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg", .86));
    if (run !== generation || !blob) return;
    const query = new URLSearchParams({persist, locale:language, demo:capturedMode === "demo"});
    if (monitoring && capturedMode === "camera" && select("keep").checked) {
      const key = "qorgan-feed-" + (stream?.getVideoTracks()[0]?.getSettings().deviceId || "default");
      const feed = localStorage.getItem(key) || crypto.randomUUID();
      localStorage.setItem(key, feed); query.set("feed", feed); query.set("cooldown", Math.round(seconds("cooldown", 30, 3600)));
    }
    if (capturedMode === "camera" && select("project").value && (persist || query.has("feed"))) {
      query.set("project_id", select("project").value);
    }
    if (select("zone").value.trim()) query.set("zone", select("zone").value.trim());
    const response = await fetch(`/frame?${query}`, {
      signal:controller.signal, method:"POST", body:blob, headers:{"Content-Type":"image/jpeg", "X-Qorgan-Action":"frame"}
    });
    if (!response.ok) throw new Error();
    const result = await response.json();
    if (run !== generation) return;
    if (monitoring) proposed(result.report);
    select("analysis").src = "data:image/png;base64," + result.annotated_png;
    select("analysis").hidden = false;
    select("workers").textContent = result.report.summary.people;
    select("violations").textContent = result.report.summary.violations;
    select("occupancy").textContent = result.report.zone_observations?.length ?? "—";
    status(capturedMode === "demo" ? replayLabel : persist ? "Observation saved" : "Camera connected");
    if ((persist || query.has("feed")) && Date.now() - operationsCheckedAt >= 10000) operations();
  } catch {
    if (run === generation) status("The inference service is unavailable.");
  } finally {
    if (pending === controller) pending = undefined;
    controls();
  }
}
function setProjects() {
  const field = select("project");
  const selected = field.value;
  field.replaceChildren(new Option(tr("Unassigned"), ""),
    ...projectOptions.map(project => new Option(project.name, project.id)));
  if (projectOptions.some(project => project.id === selected)) field.value = selected;
}
async function operations() {
  if (operationsPending) return;
  operationsPending = true;
  const set = (container, lines) => select(container).replaceChildren(...lines.map(line => {
    const row = document.createElement("li");
    row.textContent = line;
    return row;
  }));
  try {
    const response = await fetch("/operations");
    if (!response.ok) throw new Error();
    const result = await response.json();
    projectOptions = result.projects || [];
    operationsCheckedAt = Date.now();
    setProjects();
    set("events", [...(result.live_events || []).map(item => [tr(item.review_status), tr(item.category), item.count, item.observed_at].join(" · ")), ...result.incidents.map(item => {
      const status = item.status === "Active" ? item.review_status || "Pending Review" : item.status;
      return `${tr(status)} · ${item.created_at} · ${item.workers_inside.length}`;
    })]);
    set("equipment", result.equipment.map(item => `${item.equipment_name || tr("Equipment")} · ${tr(item.maintenance_priority)} · ${item.assessment_date}`));
    set("alerts", result.notifications.map(item => `${tr(item.status)} · ${item.at}`));
  } catch {
    set("events", [tr("The inference service is unavailable.")]);
  } finally {
    operationsPending = false;
  }
}
select("locale").value = language;
select("locale").onchange = event => { language = event.target.value; localStorage.setItem("qorgan-locale", language); translate(); operations(); };
function replay(path, label) {
  stopFeed();
  timeline.length = 0;
  renderTimeline();
  replayLabel = label;
  video.loop = true;
  video.src = path;
  mode = "demo";
  video.play().catch(() => status("Video playback is unavailable."));
  status(label);
  controls();
}
select("demo").onclick = () => replay("/demo.mp4", "Prerecorded demo slideshow");
select("replay").onclick = () => replay("/construction-replay.mp4", "Prerecorded construction video");
select("start").onclick = async () => {
  stopFeed();
  timeline.length = 0;
  renderTimeline();
  const requestGeneration = generation;
  try {
    const device = select("cameras").value;
    const acquired = await navigator.mediaDevices.getUserMedia({audio:false, video:device ? {deviceId:{exact:device}} : true});
    if (requestGeneration !== generation) { acquired.getTracks().forEach(track => track.stop()); return; }
    stream = acquired; video.srcObject = stream;
    mode = "camera";
    await video.play();
    if (requestGeneration !== generation) return;
    status("Camera connected");
    await devices();
  } catch {
    if (requestGeneration !== generation) return;
    stopFeed();
    status("Camera access unavailable.");
  }
  controls();
};
select("monitor").onclick = () => { monitoring = true; controls(); tick(generation); };
select("halt").onclick = stopFeed;
select("stop").onclick = stopFeed;
select("inspect").onclick = () => inspect(false);
select("save").onclick = () => inspect(true);
select("refresh").onclick = operations;
addEventListener("pagehide", stopFeed);
fetch("/locales").then(response => response.json()).then(data => {
  dictionaries = data; translate(); controls(); operations(); return devices();
}).catch(() => {});
