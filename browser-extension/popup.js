const PLATFORM_LOGIN_URLS = {
  linkedin: "https://www.linkedin.com/login",
  instagram: "https://www.instagram.com/accounts/login/",
  x: "https://x.com/i/flow/login",
  facebook: "https://www.facebook.com/login",
};

const userLabel = document.getElementById("userLabel");
const statusBadge = document.getElementById("statusBadge");
const consentCheck = document.getElementById("consentCheck");
const syncBtn = document.getElementById("syncBtn");
const logBox = document.getElementById("logBox");
const toggleConfig = document.getElementById("toggleConfig");
const configBox = document.getElementById("configBox");
const serverUrlInput = document.getElementById("serverUrlInput");
const syncTokenInput = document.getElementById("syncTokenInput");
const saveConfigBtn = document.getElementById("saveConfigBtn");

let currentConfig = {
  serverUrl: "",
  syncToken: "",
  userName: "",
};

function appendLog(msg) {
  const ts = new Date().toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  logBox.textContent = `[${ts}] ${msg}\n` + logBox.textContent;
}

function updateButtonState() {
  const checked = Array.from(document.querySelectorAll(".plat-check")).some((el) => el.checked);
  const ready = consentCheck.checked && checked && Boolean(currentConfig.serverUrl) && Boolean(currentConfig.syncToken);
  syncBtn.disabled = !ready;
}

async function loadConfig() {
  const pre = window.HOWCONNECT_PRECONFIG || {};
  const stored = await chrome.storage.local.get(["serverUrl", "syncToken", "userName"]);
  currentConfig = {
    serverUrl: stored.serverUrl || pre.serverUrl || "",
    syncToken: stored.syncToken || pre.syncToken || "",
    userName: stored.userName || pre.userName || "",
  };
  serverUrlInput.value = currentConfig.serverUrl;
  syncTokenInput.value = currentConfig.syncToken;
  if (currentConfig.userName) {
    userLabel.textContent = `Bağlı Üye: ${currentConfig.userName}`;
  } else if (currentConfig.syncToken) {
    userLabel.textContent = "Sync Anahtarı Bağlı";
  } else {
    userLabel.textContent = "Sync Anahtarı Eksik — Ayarlardan Girin";
  }
  updateButtonState();
}

async function checkSessions() {
  chrome.runtime.sendMessage({ type: "CHECK_SESSIONS" }, (res) => {
    if (!res || !res.sessions) return;
    for (const [plat, loggedIn] of Object.entries(res.sessions)) {
      const el = document.getElementById(`state-${plat}`);
      if (!el) continue;
      if (loggedIn) {
        el.className = "badge badge-ok";
        el.textContent = "Oturum Açık";
      } else {
        el.className = "badge badge-off";
        el.innerHTML = `<a class="login-link" href="${PLATFORM_LOGIN_URLS[plat]}" target="_blank">Giriş Yap</a>`;
      }
    }
  });
}

toggleConfig.addEventListener("click", () => {
  configBox.classList.toggle("open");
});

saveConfigBtn.addEventListener("click", async () => {
  currentConfig.serverUrl = serverUrlInput.value.trim().replace(/\/+$/, "");
  currentConfig.syncToken = syncTokenInput.value.trim();
  await chrome.storage.local.set({
    serverUrl: currentConfig.serverUrl,
    syncToken: currentConfig.syncToken,
  });
  appendLog("Sunucu ve eşleştirme anahtarı kaydedildi.");
  updateButtonState();
});

consentCheck.addEventListener("change", updateButtonState);
document.querySelectorAll(".plat-check").forEach((el) => {
  el.addEventListener("change", updateButtonState);
});

syncBtn.addEventListener("click", () => {
  const platforms = Array.from(document.querySelectorAll(".plat-check"))
    .filter((el) => el.checked)
    .map((el) => el.value);

  if (platforms.length === 0) return;

  syncBtn.disabled = true;
  statusBadge.textContent = "Çalışıyor...";
  appendLog(`Otomatik indeksleme başlatılıyor: ${platforms.join(", ").toUpperCase()}`);

  chrome.runtime.sendMessage({
    type: "START_SYNC",
    platforms,
    serverUrl: currentConfig.serverUrl,
    syncToken: currentConfig.syncToken,
  });
});

chrome.runtime.onMessage.addListener((msg) => {
  if (msg.type === "SYNC_LOG") {
    appendLog(msg.message);
  }
  if (msg.type === "SYNC_DONE") {
    statusBadge.textContent = "Tamamlandı";
    updateButtonState();
    appendLog("Tüm seçili hesapların otomatik indekslemesi tamamlandı.");
  }
});

loadConfig().then(checkSessions);
