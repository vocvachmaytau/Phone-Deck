// Khỉ Ăn Chuối – đọc hạn mức từ claude.ai bằng phiên đăng nhập sẵn có của Chrome,
// hiện % còn lại trên icon, và gửi số liệu cho Claude Meter (http://127.0.0.1:8787).
const PUSH_URL = "http://127.0.0.1:8787/api/push";
let orgId = null;

async function getJSON(url) {
  const r = await fetch(url, { credentials: "include", headers: { "Accept": "application/json" } });
  if (!r.ok) throw new Error("HTTP " + r.status);
  return r.json();
}

function color(left) {
  return left >= 50 ? "#3E9B55" : left >= 20 ? "#C98F12" : "#D23B33";
}

async function tick() {
  try {
    if (!orgId) {
      const orgs = await getJSON("https://claude.ai/api/organizations");
      const pick = orgs.find(o => (o.capabilities || []).includes("chat")) || orgs[0];
      if (!pick) throw new Error("no org");
      orgId = pick.uuid;
    }
    let usage;
    try {
      usage = await getJSON("https://claude.ai/api/organizations/" + orgId + "/usage");
    } catch (e) {
      orgId = null;
      throw e;
    }
    const five = usage.five_hour ? Math.round(100 - usage.five_hour.utilization) : null;
    const week = usage.seven_day ? Math.round(100 - usage.seven_day.utilization) : null;
    if (five !== null) {
      chrome.action.setBadgeText({ text: five + "%" });
      chrome.action.setBadgeBackgroundColor({ color: color(five) });
    }
    chrome.action.setTitle({
      title: "Phiên 5 giờ còn " + (five ?? "?") + "% · Tuần còn " + (week ?? "?") + "%"
    });
    try {
      await fetch(PUSH_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(usage)
      });
    } catch (e) { /* Claude Meter chưa chạy – không sao */ }
  } catch (e) {
    chrome.action.setBadgeText({ text: "?" });
    chrome.action.setBadgeBackgroundColor({ color: "#777777" });
    chrome.action.setTitle({ title: "Claude Meter: hãy đăng nhập claude.ai trên Chrome này" });
  }
}

chrome.alarms.create("tick", { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener(tick);
chrome.runtime.onStartup.addListener(tick);
chrome.runtime.onInstalled.addListener(tick);
chrome.action.onClicked.addListener(() => {
  tick();
  chrome.tabs.create({ url: "http://127.0.0.1:8787/" });
});
tick();
