// HowConnect Otomatik Sosyal Bağlantı İndeksleyici — Arka Plan Servisi (MV3)

const BATCH_SIZE = 50;
const MAX_PER_PLATFORM = 250;

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function sendLog(message) {
  chrome.runtime.sendMessage({ type: "SYNC_LOG", message }).catch(() => {});
}

async function getCookie(url, name) {
  try {
    const c = await chrome.cookies.get({ url, name });
    return c ? c.value : null;
  } catch {
    return null;
  }
}

async function checkAllSessions() {
  const [li, ig, xTok, fb] = await Promise.all([
    getCookie("https://www.linkedin.com", "li_at"),
    getCookie("https://www.instagram.com", "sessionid"),
    getCookie("https://x.com", "auth_token"),
    getCookie("https://www.facebook.com", "c_user"),
  ]);
  return {
    linkedin: Boolean(li),
    instagram: Boolean(ig),
    x: Boolean(xTok),
    facebook: Boolean(fb),
  };
}

async function postBatchToServer({ serverUrl, syncToken, platform, contacts, jobId, isFinalBatch, defaultRelationship }) {
  const resp = await fetch(`${serverUrl.replace(/\/+$/, "")}/api/v1/social-sync/ingest`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${syncToken}`,
    },
    body: JSON.stringify({
      platform,
      job_id: jobId || null,
      is_final_batch: isFinalBatch,
      default_relationship: defaultRelationship || "ACQUAINTANCE",
      consent_confirmed: true,
      contacts,
    }),
  });
  if (!resp.ok) {
    const errText = await resp.text().catch(() => resp.statusText);
    throw new Error(`Sunucu hatası (${resp.status}): ${errText.slice(0, 120)}`);
  }
  return resp.json();
}

async function sendContactsInBatches(serverUrl, syncToken, platform, contacts, defaultRelationship) {
  if (!contacts.length) {
    sendLog(`${platform.toUpperCase()}: Çekilecek yeni bağlantı bulunamadı.`);
    return;
  }
  let jobId = null;
  for (let i = 0; i < contacts.length; i += BATCH_SIZE) {
    const chunk = contacts.slice(i, i + BATCH_SIZE);
    const isFinal = i + BATCH_SIZE >= contacts.length;
    const res = await postBatchToServer({
      serverUrl,
      syncToken,
      platform,
      contacts: chunk,
      jobId,
      isFinalBatch: isFinal,
      defaultRelationship,
    });
    jobId = res.job_id;
    sendLog(
      `${platform.toUpperCase()}: ${Math.min(i + BATCH_SIZE, contacts.length)}/${contacts.length} kişi işlendi (${res.created_shadow_profiles} yeni, ${res.matched_existing_profiles} eşleşen).`
    );
  }
}

// ---------------------------------------------------------------------------
// 1) LINKEDIN — Kullanıcının mevcut oturumuyla Voyager API + DOM yedeği
// ---------------------------------------------------------------------------
async function syncLinkedIn(serverUrl, syncToken) {
  const liAt = await getCookie("https://www.linkedin.com", "li_at");
  const jsession = await getCookie("https://www.linkedin.com", "JSESSIONID");
  if (!liAt || !jsession) {
    sendLog("LINKEDIN: Tarayıcıda açık LinkedIn oturumu bulunamadı. Lütfen önce LinkedIn'e giriş yapın.");
    return;
  }

  const csrfToken = jsession.replace(/^"|"$/g, "");
  const contacts = [];
  const seen = new Set();

  sendLog("LINKEDIN: Bağlantılar oturumunuz üzerinden otomatik çekiliyor...");

  try {
    let start = 0;
    const count = 40;
    while (contacts.length < MAX_PER_PLATFORM) {
      const url =
        `https://www.linkedin.com/voyager/api/relationships/dash/connections` +
        `?decorationId=com.linkedin.voyager.dash.deco.web.mynetwork.ConnectionListWithProfile-16` +
        `&count=${count}&q=search&sortType=RECENTLY_ADDED&start=${start}`;

      const resp = await fetch(url, {
        credentials: "include",
        headers: {
          "csrf-token": csrfToken,
          "x-restli-protocol-version": "2.0.0",
          Accept: "application/vnd.linkedin.normalized+json+2.1",
        },
      });
      if (!resp.ok) break;
      const data = await resp.json();
      const included = data.included || [];
      let addedInPage = 0;

      for (const item of included) {
        if (!item.firstName && !item.lastName) continue;
        const fullName = `${item.firstName || ""} ${item.lastName || ""}`.trim();
        const pubId = item.publicIdentifier || "";
        const key = pubId || fullName.toLowerCase();
        if (!fullName || seen.has(key)) continue;
        seen.add(key);

        const headline = (item.headline || "").trim();
        let jobTitle = headline || null;
        let company = null;
        if (headline.includes(" at ")) {
          const parts = headline.split(" at ");
          jobTitle = parts[0].trim();
          company = parts.slice(1).join(" at ").trim();
        } else if (headline.includes(" @ ")) {
          const parts = headline.split(" @ ");
          jobTitle = parts[0].trim();
          company = parts.slice(1).join(" @ ").trim();
        }

        contacts.push({
          full_name: fullName,
          handle: pubId || null,
          profile_url: pubId ? `https://www.linkedin.com/in/${pubId}` : null,
          job_title: jobTitle ? jobTitle.slice(0, 150) : null,
          company: company ? company.slice(0, 150) : null,
          relationship_type: "COLLEAGUE",
        });
        addedInPage++;
        if (contacts.length >= MAX_PER_PLATFORM) break;
      }

      if (addedInPage === 0) break;
      start += count;
      await sleep(900);
    }
  } catch (err) {
    sendLog(`LINKEDIN API uyarısı: ${err.message}`);
  }

  // Voyager API boş dönerse DOM üzerinden otomatik oku
  if (contacts.length === 0) {
    sendLog("LINKEDIN: Sayfa görünümü üzerinden yedek tarama başlatılıyor...");
    const domContacts = await scrapeViaBackgroundTab(
      "https://www.linkedin.com/mynetwork/invite-connect/connections/",
      () => {
        const out = [];
        const seenLocal = new Set();
        document.querySelectorAll("a[href*='/in/']").forEach((a) => {
          const href = a.href.split("?")[0];
          const text = (a.innerText || "").trim().split("\n")[0];
          if (!text || text.length < 2 || seenLocal.has(href)) return;
          seenLocal.add(href);
          out.push({
            full_name: text,
            profile_url: href,
            handle: href.split("/in/")[1]?.replace(/\/$/, "") || null,
            relationship_type: "COLLEAGUE",
          });
        });
        return out;
      }
    );
    contacts.push(...domContacts);
  }

  await sendContactsInBatches(serverUrl, syncToken, "linkedin", contacts, "COLLEAGUE");
}

// ---------------------------------------------------------------------------
// 2) INSTAGRAM — Kullanıcının mevcut oturumuyla Web Friendships API
// ---------------------------------------------------------------------------
async function syncInstagram(serverUrl, syncToken) {
  const dsUserId = await getCookie("https://www.instagram.com", "ds_user_id");
  const csrfToken = await getCookie("https://www.instagram.com", "csrftoken");
  if (!dsUserId || !csrfToken) {
    sendLog("INSTAGRAM: Tarayıcıda açık Instagram oturumu bulunamadı. Lütfen önce Instagram'a giriş yapın.");
    return;
  }

  sendLog("INSTAGRAM: Takip edilen kişiler oturumunuz üzerinden otomatik çekiliyor...");
  const contacts = [];
  const seen = new Set();
  let nextMaxId = "";

  try {
    while (contacts.length < MAX_PER_PLATFORM) {
      const qs = nextMaxId ? `?count=50&max_id=${encodeURIComponent(nextMaxId)}` : "?count=50";
      const resp = await fetch(`https://www.instagram.com/api/v1/friendships/${dsUserId}/following/${qs}`, {
        credentials: "include",
        headers: {
          "x-ig-app-id": "936619743392459",
          "x-csrftoken": csrfToken,
          Accept: "*/*",
        },
      });
      if (!resp.ok) {
        sendLog(`INSTAGRAM: İstek yanıtı HTTP ${resp.status}`);
        break;
      }
      const data = await resp.json();
      const users = data.users || [];
      if (!users.length) break;

      for (const u of users) {
        const username = (u.username || "").trim();
        if (!username || seen.has(username)) continue;
        seen.add(username);
        contacts.push({
          full_name: (u.full_name || "").trim() || username,
          handle: username,
          profile_url: `https://www.instagram.com/${username}/`,
          relationship_type: "FRIEND",
        });
        if (contacts.length >= MAX_PER_PLATFORM) break;
      }

      nextMaxId = data.next_max_id || "";
      if (!nextMaxId) break;
      await sleep(1200);
    }
  } catch (err) {
    sendLog(`INSTAGRAM hatası: ${err.message}`);
  }

  await sendContactsInBatches(serverUrl, syncToken, "instagram", contacts, "FRIEND");
}

// ---------------------------------------------------------------------------
// 3) X (TWITTER) & FACEBOOK — Arka plan sekmesinde nazik DOM okuma
// ---------------------------------------------------------------------------
async function scrapeViaBackgroundTab(url, extractorFn) {
  let tab = null;
  try {
    tab = await chrome.tabs.create({ url, active: false });
    await new Promise((resolve) => {
      const listener = (tabId, info) => {
        if (tabId === tab.id && info.status === "complete") {
          chrome.tabs.onUpdated.removeListener(listener);
          resolve();
        }
      };
      chrome.tabs.onUpdated.addListener(listener);
      setTimeout(() => {
        chrome.tabs.onUpdated.removeListener(listener);
        resolve();
      }, 15000);
    });

    await sleep(3500);

    // 3 kademeli nazik kaydırma ile dinamik listeyi yükle
    await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: async () => {
        for (let i = 0; i < 4; i++) {
          window.scrollTo(0, document.body.scrollHeight);
          await new Promise((r) => setTimeout(r, 1200));
        }
      },
    });

    const results = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: extractorFn,
    });
    return (results && results[0] && results[0].result) || [];
  } catch (err) {
    sendLog(`Sekme tarama hatası (${url}): ${err.message}`);
    return [];
  } finally {
    if (tab && tab.id) {
      chrome.tabs.remove(tab.id).catch(() => {});
    }
  }
}

async function syncX(serverUrl, syncToken) {
  const authTok = await getCookie("https://x.com", "auth_token");
  if (!authTok) {
    sendLog("X: Tarayıcıda açık X (Twitter) oturumu bulunamadı.");
    return;
  }
  sendLog("X: Takip listeniz oturumunuz üzerinden otomatik okunuyor...");
  const contacts = await scrapeViaBackgroundTab("https://x.com/following", () => {
    const out = [];
    const seen = new Set();
    document.querySelectorAll('[data-testid="UserCell"]').forEach((cell) => {
      const links = Array.from(cell.querySelectorAll('a[href^="/"]'));
      const profileLink = links.find((a) => /^\/[A-Za-z0-9_]+$/.test(a.getAttribute("href") || ""));
      if (!profileLink) return;
      const handle = (profileLink.getAttribute("href") || "").replace(/^\//, "");
      if (!handle || seen.has(handle)) return;
      seen.add(handle);
      const nameSpan = cell.querySelector('a[href="/' + handle + '"] span');
      const fullName = (nameSpan?.textContent || handle).trim();
      out.push({
        full_name: fullName,
        handle,
        profile_url: `https://x.com/${handle}`,
        relationship_type: "FOLLOWER",
      });
    });
    return out;
  });
  await sendContactsInBatches(serverUrl, syncToken, "x", contacts.slice(0, MAX_PER_PLATFORM), "FOLLOWER");
}

async function syncFacebook(serverUrl, syncToken) {
  const cUser = await getCookie("https://www.facebook.com", "c_user");
  if (!cUser) {
    sendLog("FACEBOOK: Tarayıcıda açık Facebook oturumu bulunamadı.");
    return;
  }
  sendLog("FACEBOOK: Arkadaş listeniz oturumunuz üzerinden otomatik okunuyor...");
  const contacts = await scrapeViaBackgroundTab("https://www.facebook.com/me/friends", () => {
    const out = [];
    const seen = new Set();
    document.querySelectorAll('a[role="link"]').forEach((a) => {
      const href = a.href || "";
      const text = (a.innerText || "").trim();
      if (!text || text.length < 3 || text.includes("\n") || seen.has(text)) return;
      if (
        !href.includes("facebook.com/") ||
        href.includes("/friends") ||
        href.includes("/groups") ||
        href.includes("/watch") ||
        href.includes("/marketplace")
      ) {
        return;
      }
      seen.add(text);
      out.push({
        full_name: text,
        profile_url: href.split("?")[0],
        handle: href.split("facebook.com/")[1]?.split("?")[0]?.replace(/\/$/, "") || text,
        relationship_type: "FRIEND",
      });
    });
    return out;
  });
  await sendContactsInBatches(serverUrl, syncToken, "facebook", contacts.slice(0, MAX_PER_PLATFORM), "FRIEND");
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type === "CHECK_SESSIONS") {
    checkAllSessions().then((sessions) => sendResponse({ sessions }));
    return true;
  }

  if (msg.type === "START_SYNC") {
    (async () => {
      const { platforms, serverUrl, syncToken } = msg;
      for (const plat of platforms) {
        try {
          if (plat === "linkedin") await syncLinkedIn(serverUrl, syncToken);
          else if (plat === "instagram") await syncInstagram(serverUrl, syncToken);
          else if (plat === "x") await syncX(serverUrl, syncToken);
          else if (plat === "facebook") await syncFacebook(serverUrl, syncToken);
        } catch (err) {
          sendLog(`${plat.toUpperCase()} hatası: ${err.message}`);
        }
      }
      chrome.runtime.sendMessage({ type: "SYNC_DONE" }).catch(() => {});
    })();
    sendResponse({ started: true });
    return true;
  }
});
