(function () {
  function fill(id, rows) {
    var root = document.getElementById(id);
    if (!root) {
      return;
    }
    root.textContent = "";
    rows.forEach(function (pair) {
      var wrap = document.createElement("div");
      var dt = document.createElement("dt");
      var dd = document.createElement("dd");
      dt.textContent = pair[0];
      dd.textContent = pair[1];
      wrap.appendChild(dt);
      wrap.appendChild(dd);
      root.appendChild(wrap);
    });
  }

  function setSource(label, isReal) {
    var el = document.getElementById("nexa-source");
    if (!el) {
      return;
    }
    el.textContent = label;
    el.className = "nexa-source " + (isReal ? "nexa-source-real" : "nexa-source-mock");
  }

  function readXml(path) {
    return fetch(path, { credentials: "same-origin" })
      .then(function (response) {
        return response.text();
      })
      .then(function (text) {
        var doc = new DOMParser().parseFromString(text, "application/xml");
        var map = {};
        Array.prototype.forEach.call(doc.documentElement.children || [], function (node) {
          map[node.tagName] = node.textContent;
        });
        return map;
      });
  }

  function signalLabel(value) {
    var n = Number(value);
    if (!isFinite(n)) {
      return "unknown";
    }
    return n + " / 5";
  }

  function renderMock() {
    setSource("Data source: MOCK local APIs", false);
    return Promise.all([
      readXml("/api/device/information"),
      readXml("/api/monitoring/converged-status"),
      readXml("/api/monitoring/status"),
      readXml("/api/wlan/basic-settings"),
      readXml("/api/pin/status"),
      readXml("/api/pin/simlock"),
      readXml("/api/net/current-plmn"),
      readXml("/api/dialup/mobile-dataswitch")
    ]).then(function (parts) {
      var device = parts[0];
      var converged = parts[1];
      var monitoring = parts[2];
      var wlan = parts[3];
      var pin = parts[4];
      var simlock = parts[5];
      var plmn = parts[6];
      var dialup = parts[7];

      fill("nexa-device", [
        ["Product", "Nexa Router Lab preview"],
        ["Device", device.DeviceName || "B310s-925"],
        ["Firmware", device.SoftwareVersion || "21.321.03.01.1226"],
        ["Hardware", device.HardwareVersion || "WL1B310CM"],
        ["Platform", "Balong Hi6921"],
        ["WebUI", device.WebUIVersion || "local-preview"],
        ["Source", "mock"],
        ["Deployable", "false"]
      ]);

      fill("nexa-link", [
        ["Connection", converged.ConnectionStatus || monitoring.ConnectionStatus || "n/a"],
        ["Signal", signalLabel(converged.SignalIcon || monitoring.SignalStrength)],
        ["Network type", monitoring.CurrentNetworkType || converged.CurrentNetworkTypeEx || "n/a"],
        ["Operator", plmn.FullName || plmn.ShortName || "n/a"],
        ["Source", "mock"]
      ]);

      fill("nexa-network", [
        ["Wi-Fi SSID", wlan.WifiSsid || wlan.SsId || "n/a"],
        ["Wi-Fi mode", wlan.WifiMode || "n/a"],
        ["Mobile data", dialup.dataswitch || dialup.DataSwitch || "n/a"],
        ["WAN IP", monitoring.WanIPAddress || converged.WanIPAddress || "n/a"],
        ["Source", "mock"]
      ]);

      fill("nexa-sim", [
        ["SIM state", pin.SimState || "n/a"],
        ["PIN state", pin.PinState || "n/a"],
        ["SIM lock", simlock.SimLockEnable === "1" ? "enabled" : "disabled"],
        ["Lock retries", simlock.SimLockRemainTimes || "n/a"],
        ["Source", "mock"]
      ]);

      fill("nexa-compat", [
        ["Offline sample", "B310s-925 / 21.321.03.01.1226 / WL1B310CM"],
        ["Live compare", "not attached"],
        ["Source", "mock"]
      ]);
    });
  }

  function renderReal(real) {
    setSource("Data source: REAL device diagnostics (read-only capture)", true);
    var locks = real.lock_flags || {};
    fill("nexa-device", [
      ["Product", "Live LAN diagnostics"],
      ["Device", real.device_name || "n/a"],
      ["Firmware", real.software_version || "n/a"],
      ["Hardware", real.hardware_version || "n/a"],
      ["WebUI / config", real.webui_version || "n/a"],
      ["Protocol", real.protocol || "n/a"],
      ["Authenticated", String(real.authenticated)],
      ["Source", "real_device"],
      ["Deployable", "false"]
    ]);
    fill("nexa-link", [
      ["Connection / RAT", real.connection || "n/a"],
      ["Signal level", real.signal_lvl != null ? String(real.signal_lvl) : "n/a"],
      ["Source", "real_device"]
    ]);
    fill("nexa-network", [
      ["Note", "Network details limited to read-only capture fields"],
      ["Source", "real_device"]
    ]);
    fill("nexa-sim", [
      ["SIM status", real.sim_status != null ? String(real.sim_status) : "n/a"],
      ["Device lock", locks.lock_device_flag != null ? String(locks.lock_device_flag) : "n/a"],
      ["PLMN lock", locks.lock_plmn_flag != null ? String(locks.lock_plmn_flag) : "n/a"],
      ["Operator list", locks.lock_operator_list || "n/a"],
      ["Source", "real_device"]
    ]);
    fill("nexa-compat", [
      ["Offline sample", "B310s-925 / 21.321.03.01.1226 / WL1B310CM"],
      ["Compatible", String(real.compatible_with_offline_sample)],
      ["Verdict", real.verdict || "n/a"],
      ["Source", "real_device"]
    ]);
  }

  fetch("/api/nexa/diagnostics", { credentials: "same-origin" })
    .then(function (response) {
      return response.json();
    })
    .then(function (real) {
      if (real && real.real) {
        renderReal(real);
        return null;
      }
      return renderMock();
    })
    .catch(function () {
      return renderMock();
    })
    .catch(function () {
      setSource("Data source: unavailable", false);
      fill("nexa-device", [["Error", "Dashboard APIs unavailable"]]);
    });
})();
