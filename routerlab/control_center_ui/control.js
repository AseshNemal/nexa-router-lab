"use strict";

const byId = id => document.getElementById(id);
const views = ["overview", "devices", "wifi", "modem", "system"];
const data = {
  snapshot: null, samples: [], node: "router", client: null, sequence: null,
  polling: false, stale: false, wifiSignature: "", noticeTimer: null,
};
const windowMs = 120_000;
const dateFormat = new Intl.DateTimeFormat(undefined, {hour: "numeric", minute: "2-digit", second: "2-digit"});
const numberFormat = new Intl.NumberFormat(undefined, {maximumFractionDigits: 1});
const dialog = byId("confirm-dialog");

function element(tag, value, className) {
  const item = document.createElement(tag);
  if (value !== undefined) item.textContent = value;
  if (className) item.className = className;
  return item;
}
function put(id, value) {
  const text = value ?? "—";
  if (byId(id).textContent !== text) byId(id).textContent = text;
}
function tag(id, message, state = "") {
  put(id, message);
  byId(id).dataset.state = state;
}
function rows(id, values) {
  const list = typeof id === "string" ? byId(id) : id;
  list.replaceChildren(...values.map(([label, value]) => {
    const row = element("div");
    row.append(element("dt", label), element("dd", value ?? "Unavailable"));
    return row;
  }));
}
function link(label, href) {
  const item = element("a", label, "text-link");
  item.href = href;
  return item;
}
function formatRate(value) {
  if (!Number.isFinite(value) || value < 0) return "—";
  const bits = value * 8;
  if (bits >= 1e6) return `${numberFormat.format(bits / 1e6)} Mbps`;
  if (bits >= 1e3) return `${numberFormat.format(bits / 1e3)} kbps`;
  return `${numberFormat.format(bits)} bps`;
}
function formatSize(value) {
  if (!Number.isFinite(value) || value < 0) return "—";
  if (value >= 1e9) return `${numberFormat.format(value / 1e9)} GB`;
  if (value >= 1e6) return `${numberFormat.format(value / 1e6)} MB`;
  if (value >= 1e3) return `${numberFormat.format(value / 1e3)} KB`;
  return `${numberFormat.format(value)} B`;
}
function duration(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return null;
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}
function withUnit(value, unit) {
  if (!value) return null;
  return /^[+-]?\d+(?:\.\d+)?$/.test(value) ? `${value} ${unit}` : value;
}
function lteStatus(state) {
  const {code, mode} = state.connection;
  if (code === "901") return "Connected";
  if (mode?.toUpperCase() === "NO SERVICE") return "No service";
  if (code === "900") return "Connecting";
  if (code === "902") return "Disconnected";
  return mode || "Unavailable";
}
function simStatus(code) {
  if (code === "257") return "SIM detected";
  return code ? `Router status ${code}` : null;
}
function wifiCount(state) {
  if (state.clients !== null) return state.clients.length;
  return state.connection.wifiClients;
}
function showView(moveFocus = false) {
  const fragment = location.hash.slice(1);
  const view = views.includes(fragment) ? fragment : "overview";
  for (const name of views) {
    byId(`view-${name}`).hidden = name !== view;
    const a = document.querySelector(`[data-view="${name}"]`);
    if (name === view) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  if (moveFocus) byId("workspace").focus({preventScroll: true});
  if (view === "overview") requestAnimationFrame(drawChart);
}
window.addEventListener("hashchange", () => showView(true));

function showNotice(message, kind = "") {
  const box = byId("notice");
  box.dataset.state = kind;
  box.textContent = message;
  box.hidden = false;
  clearTimeout(data.noticeTimer);
  data.noticeTimer = setTimeout(() => { box.hidden = true; }, 16000);
}

function renderNode(state) {
  const detail = byId("node-detail");
  let description, action;
  if (data.node === "uplink") {
    const provider = state.connection.operator || "No serving operator reported";
    description = `${lteStatus(state)} · ${provider}`;
    action = link("SIM & modem", "#modem");
  } else if (data.node === "devices") {
    const count = wifiCount(state);
    description = count === null ? "The client count is unavailable." : `${count} connected ${count === 1 ? "device" : "devices"}`;
    action = link("Inspect devices", "#devices");
  } else {
    description = `${state.router.model || "Huawei"} · ${state.router.address} · ${state.router.firmware || "Firmware unavailable"}`;
    action = link("Router details", "#system");
  }
  const oldLink = detail.querySelector("a");
  if (oldLink?.getAttribute("href") === action.getAttribute("href")) detail.querySelector("p").textContent = description;
  else detail.replaceChildren(element("p", description), action);
}

document.querySelectorAll("[data-node]").forEach(button => button.addEventListener("click", () => {
  data.node = button.dataset.node;
  for (const choice of document.querySelectorAll("[data-node]")) {
    choice.setAttribute("aria-pressed", String(choice === button));
  }
  if (data.snapshot) renderNode(data.snapshot);
}));

function renderOverview(state) {
  const {router, connection, radio, traffic} = state;
  const lte = lteStatus(state);
  const count = wifiCount(state);
  put("overview-subtitle", router.model ? `Huawei ${router.model} · ${router.address}` : router.address);
  tag("map-link", `LTE · ${lte}`, connection.code === "901" ? "good" : "warn");
  put("node-uplink", lte);
  put("node-model", router.model || "Huawei router");
  put("node-router", state.authenticated ? "Admin API online" : "API unavailable");
  put("node-devices", count === null ? "Count unavailable" : `${count} connected`);
  byId("topology-uplink").dataset.active = String(connection.code === "901");
  byId("topology-local").dataset.active = String(connection.wifiEnabled === true);
  renderNode(state);
  put("signal-power", withUnit(radio.rsrp, "dBm"));
  put("signal-quality", withUnit(radio.rsrq, "dB"));
  put("signal-noise", withUnit(radio.sinr, "dB"));
  put("signal-band", radio.band);
  put("radio-subtitle", connection.operator || (lte === "No service" ? "No serving cell" : "Radio readings from Huawei"));
  put("down-rate", formatRate(traffic.down));
  put("up-rate", formatRate(traffic.up));
  tag("traffic-tag", traffic.down === null && traffic.up === null ? "Unavailable" : "WAN", traffic.down === null && traffic.up === null ? "warn" : "");
  put("traffic-total-down", `Received ${formatSize(traffic.received)}`);
  put("traffic-total-up", `Sent ${formatSize(traffic.sent)}`);
  put("overview-device-count", count === null ? "—" : String(count));
  if (state.sequence !== data.sequence) {
    data.sequence = state.sequence;
    const time = Date.parse(state.timestamp);
    data.samples = data.samples.filter(sample => sample.time >= time - windowMs - 5000);
    data.samples.push({time, down: traffic.down, up: traffic.up});
    drawChart();
  }
}

function drawChart() {
  const canvas = byId("traffic-chart");
  const {width, height} = canvas.getBoundingClientRect();
  if (!width || !height) return;
  const dpr = window.devicePixelRatio || 1;
  const pixels = [Math.round(width * dpr), Math.round(height * dpr)];
  if (canvas.width !== pixels[0] || canvas.height !== pixels[1]) {
    [canvas.width, canvas.height] = pixels;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  const right = width - 11, left = 51, top = 13, bottom = height - 23;
  const now = Date.now();
  const points = data.samples.filter(sample => sample.time >= now - windowMs);
  const rates = points.flatMap(sample => [sample.down, sample.up]).filter(Number.isFinite);
  byId("plot-empty").hidden = rates.length > 0;
  const max = Math.max(0, ...rates);
  const step = max ? Math.pow(10, Math.floor(Math.log10(max))) : 1;
  const ceiling = max ? Math.ceil(max / step) * step : 1;
  const horizontal = time => left + (time - now + windowMs) / windowMs * (right - left);
  ctx.font = "10px system-ui, sans-serif";
  ctx.fillStyle = "#a6b3cb";
  ctx.strokeStyle = "#344258";
  ctx.lineWidth = 1;
  for (let index = 0; index <= 4; index++) {
    const position = top + index * (bottom - top) / 4;
    ctx.beginPath();
    ctx.moveTo(left, position);
    ctx.lineTo(right, position);
    ctx.stroke();
    if (index === 0 && max > 0) ctx.fillText(formatRate(ceiling), 6, position + 3);
    if (index === 4) ctx.fillText("0 bps", 6, position + 3);
  }
  ctx.fillText("−2 min", left, height - 7);
  ctx.textAlign = "right";
  ctx.fillText("Now", right, height - 7);
  ctx.textAlign = "left";
  const strokeSeries = (name, color, dash) => {
    ctx.beginPath();
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.lineWidth = 2;
    ctx.setLineDash(dash);
    let previous = null;
    for (const sample of points) {
      if (!Number.isFinite(sample[name])) {
        previous = null;
        continue;
      }
      const x = horizontal(sample.time);
      const y = bottom - (bottom - top) * sample[name] / ceiling;
      if (previous === null || sample.time - previous > 8500) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
      previous = sample.time;
    }
    ctx.stroke();
    ctx.setLineDash([]);
    const last = points.at(-1);
    if (last && Number.isFinite(last[name])) {
      ctx.beginPath();
      ctx.arc(horizontal(last.time), bottom - (bottom - top) * last[name] / ceiling, 2.5, 0, 2 * Math.PI);
      ctx.fill();
    }
  };
  strokeSeries("down", "#a0b4ff", []);
  strokeSeries("up", "#68d8ce", [5, 4]);
}
new ResizeObserver(drawChart).observe(byId("traffic-chart"));

function clientName(client) {
  return client.name || (client.address ? `Device ${client.address}` : "Unnamed Wi-Fi device");
}
function clientRow(client, overview) {
  const item = element("li");
  const button = element("button", undefined, "device-row");
  button.type = "button";
  button.dataset.client = client.id;
  if (!overview) button.setAttribute("aria-pressed", String(client.id === data.client));
  const icon = element("span", "▣", "node-icon device-icon");
  icon.setAttribute("aria-hidden", "true");
  const label = element("span"), name = clientName(client);
  label.append(element("strong", name), element("small", client.name ? (client.address || "Wi-Fi client") : "Wi-Fi client"));
  const arrow = element("span", "›", "chevron");
  arrow.setAttribute("aria-hidden", "true");
  button.append(icon, label, arrow);
  button.addEventListener("click", () => {
    data.client = client.id;
    if (overview) location.hash = "devices";
    renderClientDetails(data.snapshot);
  });
  item.append(button);
  return item;
}
let clientSignature;
function renderClients(state) {
  const {clients} = state;
  if (clients && !clients.some(client => client.id === data.client)) data.client = clients[0]?.id ?? null;
  const signature = JSON.stringify(clients?.map(({id, name, address}) => ({id, name, address})) ?? null);
  if (clientSignature !== signature) {
    clientSignature = signature;
    for (const [id, overview] of [["overview-devices", true], ["all-devices", false]]) {
      const list = byId(id);
      const current = clients && (overview ? clients.slice(0, 4) : clients);
      list.replaceChildren(...(current?.length ? current.map(client => clientRow(client, overview)) : [
        element("li", clients === null ? "The router didn’t return a device list." : "No WLAN devices are listed.", "empty"),
      ]));
    }
  }
  const count = wifiCount(state);
  tag("devices-count", count === null ? "Count unavailable" : `${count} connected`);
  renderClientDetails(state);
}
function renderClientDetails(state) {
  if (!state) return;
  const chosen = state.clients?.find(client => client.id === data.client);
  const container = byId("device-detail");
  for (const button of byId("all-devices").querySelectorAll("button[data-client]")) {
    button.setAttribute("aria-pressed", String(button.dataset.client === data.client));
  }
  if (!chosen) {
    container.replaceChildren(element("h2", "Device details"), element("p", "Select a connected Wi-Fi device to see its details."));
    return;
  }
  const description = element("dl", undefined, "compact-list");
  rows(description, [
    ["IP address", chosen.address], ["MAC address", chosen.id === chosen.address ? null : chosen.id],
    ["Wi-Fi profile", chosen.ssid], ["Connected for", duration(chosen.seconds)],
  ]);
  container.replaceChildren(element("h2", clientName(chosen)), description);
}

function renderWifi(state) {
  const wifiOn = state.connection.wifiEnabled;
  tag("wifi-link", wifiOn === null ? "Radio unavailable" : wifiOn ? "Radio on" : "Radio off", wifiOn ? "good" : "");
  const profiles = byId("wifi-profiles");
  const signature = JSON.stringify(state.wifi?.map(({index, name, enabled, security, isolated}) => ({index, name, enabled, security, isolated})) ?? null);
  if (signature !== data.wifiSignature) {
    data.wifiSignature = signature;
    profiles.replaceChildren();
    if (!state.wifi?.length) profiles.append(element("p", "Wi-Fi profiles are unavailable.", "empty"));
    for (const profile of state.wifi || []) {
      const panel = element("section", undefined, "panel inner-panel profile-panel");
      const head = element("div", undefined, "profile-head");
      const title = profile.index === "0" ? "Primary Wi-Fi" : "Secondary Wi-Fi";
      const badge = element("span", profile.enabled === null ? "Unavailable" : profile.enabled ? "On" : "Off", "inline-tag");
      badge.dataset.state = profile.enabled ? "good" : "";
      head.append(element("h2", title), badge);
      const fields = element("dl", undefined, "compact-list");
      rows(fields, [["Security", profile.security], ["Client isolation", profile.isolated === null ? null : profile.isolated ? "On" : "Off"]]);
      const form = element("form");
      const label = element("label", `${title} name`);
      label.htmlFor = `network-name-${profile.index}`;
      const input = element("input");
      input.id = label.htmlFor;
      input.name = "ssid";
      input.required = true;
      input.maxLength = 32;
      input.pattern = "[A-Za-z0-9][A-Za-z0-9 ._\\-]{0,31}";
      input.title = "1–32 letters, numbers, spaces, dots, underscores or hyphens";
      input.autocomplete = "off";
      input.value = profile.name || "";
      const button = element("button", "Save name", "button");
      button.type = "submit";
      const controls = element("div", undefined, "field-row");
      controls.append(input, button);
      form.append(label, controls);
      form.addEventListener("submit", event => {
        event.preventDefault();
        const name = input.value.trim();
        if (name === profile.name) {
          showNotice("This Wi-Fi name is already saved.");
          return;
        }
        confirmAction("Save Wi-Fi name", `Save “${name}” for ${title.toLowerCase()}? The radio may restart and disconnect Wi-Fi clients briefly.`, "Save name",
          "wifi-name", {index: profile.index, name});
      });
      panel.append(head, element("p", profile.name || "Name unavailable", "profile-name"), fields, form);
      profiles.append(panel);
    }
  }
  for (const button of profiles.querySelectorAll("button[type='submit']")) button.disabled = !state.managementAvailable;
}

function renderDetails(state) {
  const {router, connection, radio, sim, checks} = state;
  rows("sim-values", [
    ["SIM", simStatus(sim.stateCode)],
    ["SIM home network", sim.homeNetwork === "41301" ? "Mobitel · 413-01" : sim.homeNetwork],
    ["Carrier lock", sim.locked === null ? null : sim.locked ? "Enabled" : "Disabled"],
    ["Network unlock attempts left", sim.unlockAttempts],
    ["SIM PIN attempts left", sim.pinAttempts],
  ]);
  rows("modem-values", [
    ["Connection", lteStatus(state)], ["Serving operator", connection.operator], ["Serving PLMN", connection.plmn],
    ["Band", radio.band], ["Cell ID", radio.cell_id], ["PCI", radio.pci],
    ["RSRP · signal strength", withUnit(radio.rsrp, "dBm")], ["RSRQ · signal quality", withUnit(radio.rsrq, "dB")],
    ["RSSI · received power", withUnit(radio.rssi, "dBm")], ["SINR · signal clarity", withUnit(radio.sinr, "dB")],
  ]);
  rows("system-values", [
    ["Model", router.model], ["Hardware", router.hardware], ["Firmware", router.firmware], ["Huawei WebUI", router.webUi],
    ["LAN address", router.address], ["WAN address", router.wanIp], ["WAN session", duration(state.traffic.sessionSeconds)],
  ]);
  byId("api-checks").replaceChildren(...checks.map(check => {
    const item = element("li");
    item.append(element("span", check.label), element("span", check.ok ? "Responding" : check.detail, check.ok ? "check-ok" : "check-error"));
    return item;
  }));
  const stockWifi = byId("stock-wifi"), stockSystem = byId("stock-system");
  stockWifi.hidden = stockSystem.hidden = !state.managementAvailable;
  if (state.managementAvailable) {
    stockWifi.href = `http://${router.address}/html/wlanbasicsettings.html`;
    stockSystem.href = `http://${router.address}/html/home.html`;
  } else {
    stockWifi.removeAttribute("href");
    stockSystem.removeAttribute("href");
  }
  byId("reboot").disabled = !state.managementAvailable;
}

function updateConnection(label, state, detail = "") {
  const pill = byId("management-status");
  pill.dataset.state = state;
  if (pill.lastElementChild.textContent !== label) pill.lastElementChild.textContent = label;
  const message = byId("network-context");
  if (message.textContent !== detail) message.textContent = detail;
  message.hidden = !detail;
}
async function refresh() {
  if (data.polling) return;
  data.polling = true;
  byId("refresh").disabled = true;
  try {
    const response = await fetch("/api/state", {cache: "no-store", signal: AbortSignal.timeout(14000)});
    if (!response.ok) throw new Error("Control Center API unavailable.");
    const snapshot = await response.json();
    data.snapshot = snapshot;
    data.stale = !snapshot.authenticated;
    const issues = {
      "wrong-gateway": ["Different gateway", `The device at ${snapshot.router.address} doesn’t identify as your Huawei. Rejoin the Huawei’s Wi-Fi to restore live readings.`],
      "unreachable": ["Huawei unreachable", "Connect this computer to the Huawei’s Wi-Fi. Readings will resume automatically."],
      "password-rejected": ["Sign-in rejected", "The Huawei rejected the admin password. Restart the Control Center with the current password."],
      "sign-in-unavailable": ["Sign-in unavailable", "The Huawei is reachable. Waiting for its admin session."],
    };
    const [label, detail] = issues[snapshot.connectionIssue] || ["Router unavailable", ""];
    if (snapshot.authenticated) updateConnection("Live router", "live");
    else updateConnection(label, "offline", detail);
    put("bar-address", snapshot.router.address);
    put("rail-model", snapshot.router.model || "Huawei B310s-925");
    put("sample-time", snapshot.authenticated ? `Updated ${dateFormat.format(new Date(snapshot.timestamp))}` : "No current router reading");
    renderOverview(snapshot);
    renderClients(snapshot);
    renderWifi(snapshot);
    renderDetails(snapshot);
  } catch {
    data.stale = true;
    updateConnection("Connection interrupted", "offline", "The Control Center can’t reach its local service.");
    put("sample-time", "Last readings · connection interrupted");
    byId("reboot").disabled = true;
    for (const button of byId("wifi-profiles").querySelectorAll("button[type='submit']")) button.disabled = true;
  } finally {
    data.polling = false;
    byId("refresh").disabled = false;
  }
}

function confirmAction(title, message, confirmLabel, action, payload) {
  if (data.stale || !data.snapshot?.managementAvailable) {
    showNotice("Refresh the live router connection before making changes.", "error");
    return;
  }
  put("confirm-title", title);
  put("confirm-copy", message);
  put("confirm-button", confirmLabel);
  dialog.returnValue = "cancel";
  dialog.addEventListener("close", () => {
    if (dialog.returnValue === "apply") sendAction(action, payload);
  }, {once: true});
  dialog.showModal();
}
async function sendAction(action, payload) {
  try {
    const response = await fetch(`/api/action/${action}`, {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-Nexa-Action": data.snapshot.actionToken},
      body: JSON.stringify(payload), signal: AbortSignal.timeout(13000),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    showNotice(result.message);
    await refresh();
  } catch (error) {
    showNotice(error.message || "The router could not confirm the change.", "error");
  }
}
byId("reboot").addEventListener("click", () => confirmAction("Restart the physical router?", "Wi-Fi and router management will be interrupted until the Huawei starts again.", "Restart router", "reboot", {confirm: "restart"}));
byId("refresh").addEventListener("click", refresh);
showView();
refresh();
setInterval(refresh, 2600);
