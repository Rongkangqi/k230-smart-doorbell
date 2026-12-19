"use strict";
const $ = (id) => document.getElementById(id);
const icons = {
  chat: "M20 4H4v14h3v4l5-4h8ZM7 9h10M7 13h6",
  moon: "M21 14a9 9 0 0 1-11-11 9.2 9.2 0 1 0 11 11Z",
  filter: "M4 7h5m4 0h7M4 17h10m4 0h2M9 5h4v4H9Zm5 10h4v4h-4Z",
  box: "M3 7l9-5 9 5v10l-9 5-9-5ZM3 7l9 5 9-5M12 12v10M8 4.5l9 5v4",
  scan: "M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5M8 8h8v8H8Z",
  door: "M5 21V10a7 7 0 0 1 14 0v11H5ZM9 19v-8a3 3 0 1 1 6 0v8M13 15h.1",
  bell: "M4 17h16l-2-4V9a6 6 0 0 0-12 0v4l-2 4M10 20q2 3 4 0",
  gear: "M10 3h4l1 3 3-1 2 3-2 3 3 2-2 4-3-1-2 5h-4l-1-4-4 1-2-4 3-2-3-3 2-4 4 1Z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  eye: "M2 12Q12-3 22 12 12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  arrow: "M4 12h16m-7-7 7 7-7 7",
  exit: "M11 4H4v16h7M10 12h11l-5-5m5 5-5 5",
  expand: "M4 9V4h5m6 0h5v5M4 15v5h5m6 0h5v-5",
  sound: "M4 9v6h4l5 4V5L8 9ZM17 9q3 3 0 6m3-9q5 6 0 12",
  mic: "M9 6a3 3 0 0 1 6 0v6a3 3 0 1 1-6 0ZM5 11a7 7 0 0 0 14 0m-7 7v4",
  camera: "M3 7h5l2-3h4l2 3h5v13H3ZM16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0",
  shield: "M12 2 3 6q0 12 9 16 9-4 9-16ZM8 12l3 3 5-6",
  close: "M5 5l14 14M5 19 19 5",
  play: "M6 4v16l13-8Z",
};
document.querySelectorAll("[data-icon]").forEach((el) => {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS(svg.namespaceURI, "path");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  path.setAttribute("d", icons[el.dataset.icon]);
  svg.append(path);
  el.prepend(svg);
});
const labels = {
  pir: "红外感应",
  tamper: "防拆触发",
  button: "访客按铃",
  test: "门铃测试",
  person: "有人来访",
  known: "熟人到访",
  linger: "门前逗留",
  motion: "画面变动",
  pet: "宠物出现",
  left: "疑似包裹放下",
  parcel: "检测到包裹",
  removed: "物品已移除",
  waiting: "包裹尚未取走",
  dark: "持续低照或遮挡",
};
for (const [id, label] of Object.entries(labels))
  $("filter").add(new Option(label, id));
let logged = false,
  online = false,
  device = {},
  cursor = 0,
  latest = "",
  signature = "",
  frame = "",
  timer,
  alerts = localStorage.getItem("alerts") === "on",
  group = "",
  area = "zone",
  overlay = true,
  replies = {},
  sessionGeneration = 0,
  refreshPending = false,
  busy = false;
let ctx,
  ws,
  mic,
  stream,
  holding = false,
  listen = false,
  playAt = 0;
const main = document.querySelector("main");
const root = document.documentElement;
root.classList.toggle("dark", localStorage.getItem("theme") === "dark");
$("theme").onclick = () =>
  localStorage.setItem(
    "theme",
    root.classList.toggle("dark") ? "dark" : "light",
  );
$("notify").classList.toggle("active", alerts);
$("voice").checked = localStorage.getItem("voice") === "on";
$("reveal").onclick = () => {
  const input = $("password");
  input.type = input.type === "text" ? "password" : "text";
  $("reveal").setAttribute(
    "aria-label",
    input.type === "text" ? "隐藏密码" : "显示密码",
  );
};
$("overlay").onclick = () => {
  overlay = !overlay;
  $("overlay").setAttribute("aria-pressed", overlay);
  draw();
};
const canvas = $("boxes").getContext("2d");
const stamp = (ts) =>
  new Date(ts * 1000).toLocaleString("zh-CN", { hour12: false });
const fail = (err) => toast(err.message || "操作失败");
function toast(text) {
  const box = $("toast");
  (document.querySelector("dialog[open]") || document.body).append(box);
  box.textContent = text;
  box.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => (box.hidden = true), 3400);
}
function session(on) {
  sessionGeneration++;
  logged = on;
  main.hidden = !on;
  $("login").hidden = on;
  if (!on) {
    stopAudio();
    clearImage();
    document.querySelectorAll("dialog").forEach((d) => d.close());
    $("events").replaceChildren();
    signature = latest = "";
    $("choices").replaceChildren();
    $("editor").getContext("2d").clearRect(0, 0, 640, 360);
    $("faces").replaceChildren();
    $("password").type = "password";
    $("detail").textContent = $("name").value = "";
    online = false;
    device = {};
  }
}
async function api(path, data) {
  const res = await fetch(
    "/api/" + path,
    data === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        },
  );
  if (res.status === 401) session(false);
  if (!res.ok)
    throw Error(
      {
        401: "请检查访问密码或重新登录",
        403: "访问来源不匹配",
        409: "请检查设置，登记时请一人靠近镜头",
        429: "尝试过多，请稍后再试",
        503: "门铃离线",
      }[res.status] || "请求未成功",
    );
  return res.json();
}
$("signin").onsubmit = async (e) => {
  e.preventDefault();
  try {
    await api("login", { password: $("password").value });
    $("password").value = "";
    session(true);
    await poll();
  } catch (err) {
    fail(err);
  }
};
$("exit").onclick = () => api("logout", {}).finally(() => session(false));
function clearImage() {
  if (frame) URL.revokeObjectURL(frame);
  frame = "";
  $("live").hidden = true;
  $("live").removeAttribute("src");
  canvas.clearRect(0, 0, 640, 360);
}
function draw() {
  canvas.clearRect(0, 0, 640, 360);
  if (!overlay) return;
  canvas.font = "bold 14px sans-serif";
  canvas.lineWidth = 2;
  for (const det of device.stats?.detections || []) {
    const [x, y, w, h] = det.box;
    const color = det.label === "parcel" ? "#ffd38a" : "#8ff9d3";
    canvas.strokeStyle = color;
    canvas.strokeRect(x, y, w, h);
    const label = { person: "行人", cat: "猫", dog: "狗", parcel: "包裹" }[
      det.label
    ];
    const txt = label + " " + Math.round(det.score * 100) + "%";
    const a = Math.min(
        Math.max(0, x),
        640 - canvas.measureText(txt).width - 12,
      ),
      b = Math.max(0, y - 23);
    canvas.fillStyle = color;
    canvas.fillRect(a, b, canvas.measureText(txt).width + 12, 23);
    canvas.fillStyle = "#0c2321";
    canvas.fillText(txt, a + 6, b + 16);
  }
}
async function refresh() {
  if (
    logged &&
    online &&
    !device.settings?.privacy &&
    !document.hidden &&
    !$("review").open
  ) {
    try {
      const r = await fetch("/api/live", { signal: AbortSignal.timeout(4000) });
      if (r.status !== 200) throw Error();
      const next = URL.createObjectURL(await r.blob());
      if (!logged || device.settings?.privacy) {
        URL.revokeObjectURL(next);
      } else {
        if (frame) URL.revokeObjectURL(frame);
        frame = next;
        $("live").src = frame;
        $("live").hidden = false;
        draw();
        if ($("prefs").open) paintEditor();
      }
    } catch {
      clearImage();
    }
  }
  setTimeout(refresh, logged ? 95 : 600);
}
function eventList(items) {
  const key = items.map((e) => e.id + e.pin + e.ready).join();
  if (key === signature && $("events").childElementCount) return;
  signature = key;
  const nodes = items.map((e) => {
    const row = document.createElement("button");
    row.className = ["parcel", "waiting", "removed"].includes(e.kind)
      ? "event package"
      : "event";
    const pic = document.createElement(e.photo ? "img" : "span");
    if (e.photo) {
      pic.src = "/api/photo/" + e.id;
      pic.alt = "";
      pic.loading = "lazy";
    } else {
      pic.className = "placeholder";
      pic.textContent = "无画面";
    }
    const name = document.createElement("span");
    name.textContent =
      (e.pin ? "★ " : "") +
      (labels[e.kind] || "门前动态") +
      (e.meta.visitor ? " · " + e.meta.visitor : "");
    const dt = document.createElement("small");
    const date = new Date((e.meta.clock_synced ? e.ts : e.received) * 1000);
    const sameDay = date.toDateString() === new Date().toDateString();
    dt.textContent =
      (e.meta.clock_synced ? "" : "接收于 ") +
      (sameDay ? "今天" : date.toLocaleDateString("zh-CN")) +
      "  " +
      date.toLocaleTimeString("zh-CN", { hour12: false }) +
      (e.ready ? "" : " · 保存中");
    name.append(dt);
    row.append(pic, name);
    row.onclick = () => review(e);
    return row;
  });
  if (!items.length) {
    const p = document.createElement("p");
    p.textContent =
      group || $("day").value || $("filter").value
        ? "没有符合条件的动态"
        : "暂无动态，可点击「测试门铃」体验录制。";
    nodes.push(p);
  }
  $("events").replaceChildren(...nodes);
  $("prev").disabled = !cursor;
  $("next").disabled = items.length < 40;
  $("next").onclick = () => {
    cursor = items.at(-1).seq;
    poll();
  };
}
function resetPage() {
  cursor = 0;
  signature = null;
  $("events").replaceChildren();
  $("events").scrollTop = 0;
  poll();
}
function selectGroup(next) {
  group = next;
  $("filter").value = "";
  for (const b of document.querySelectorAll("[data-group]"))
    b.setAttribute("aria-pressed", b.dataset.group === group);
  resetPage();
}
for (const b of document.querySelectorAll("[data-group]"))
  b.onclick = () => selectGroup(b.dataset.group);
$("parcelPanel").onclick = () => {
  $("day").value = "";
  selectGroup("deliveries");
  if (innerWidth < 881) document.querySelector("aside").scrollIntoView();
};
$("filter").onchange = $("day").onchange = $("prev").onclick = resetPage;
$("refine").onclick = () => {
  const pane = document.querySelector(".filters");
  pane.hidden = !pane.hidden;
  $("refine").setAttribute("aria-expanded", !pane.hidden);
};
$("reset").onclick = () => {
  $("day").value = "";
  $("filter").value = "";
  resetPage();
};
function query() {
  const q = new URLSearchParams({
    before: cursor,
    kind: $("filter").value,
    group,
  });
  if ($("day").value) {
    const day = new Date($("day").value + "T00:00:00");
    q.set("since", day.getTime() / 1000);
    q.set("until", day.setDate(day.getDate() + 1) / 1000);
  }
  return "state?" + q;
}
async function poll() {
  if (busy) {
    refreshPending = true;
    return;
  }
  busy = true;
  try {
    const currentSession = sessionGeneration;
    const requested = query();
    const res = await api(requested);
    if (requested !== query() || currentSession !== sessionGeneration) return;
    const day = res.summary?.day || {};
    $("summary").textContent =
      "近 24 小时　按铃 " +
      (day.button || 0) +
      " 次　包裹 " +
      (day.parcel || 0) +
      " 次";
    $("refine").classList.toggle(
      "active",
      !!($("day").value || $("filter").value),
    );
    if (!logged) session(true);
    online = res.online;
    device = res.device;
    const settings = device.settings || {};
    const live = online && !settings.privacy && device.camera !== false;
    $("connection").textContent = online ? "在线" : "离线";
    $("connection").className = online ? "online" : "";
    $("message").textContent = !online
      ? "等待门铃重新连接"
      : settings.privacy
        ? "隐私模式已开启"
        : "等待摄像头恢复";
    $("flag").textContent = live ? "实时" : "待机";
    $("flag").className = live ? "online" : "";
    $("rate").textContent = live
      ? (device.stats?.fps || 0) + " FPS  /  640 × 360"
      : "";
    $("storage").textContent = online
      ? "本地可用 " +
        (device.free_mb / 1024).toFixed(1) +
        " GB · 按键 " +
        ({ fault: "异常", held: "按住", starting: "启动中" }[device.button] ||
          "就绪")
      : "最后连接 " + (res.last ? stamp(res.last) : "—");
    const stats = device.stats || {};
    replies = res.replies || {};
    $("reply").disabled = !live || !Object.keys(replies).length;
    const active = live && settings.armed && settings.parcel_enabled;
    const present = active && stats.parcel;
    const count =
      stats.detections?.filter((v) => v.label === "parcel").length || 0;
    $("version").textContent = "K230  ·  " + (device.version || "离线");
    $("floor").textContent = !online
      ? "包裹监测离线"
      : !active
        ? "包裹监测暂停"
        : stats.model === "fault"
          ? "包裹模型异常"
          : stats.dark
            ? "光线不足，暂停判定"
            : present
              ? "有包裹待取"
              : count
                ? "正在确认包裹"
                : "包裹监测中";
    $("model").textContent = !active
      ? "查看已保存的包裹动态"
      : stats.model === "fault"
        ? "请检查板端模型文件"
        : present
          ? "已放置 " +
            Math.floor(stats.parcel_seconds / 60) +
            " 分钟 · " +
            (count ? "画面中 " + count + " 件" : "等待复核")
          : stats.parcel_ms != null
            ? (stats.model === "custom" ? "自定义模型" : "K230 专用模型") +
              " · " +
              stats.parcel_ms +
              " ms"
            : "等待模型就绪";
    $("parcelPanel").classList.toggle("waiting", !!present);
    $("quality").textContent = !online
      ? ""
      : device.quiet_active
        ? "免打扰时段"
        : stats.dark
          ? "环境较暗"
          : device.recording
            ? "正在保存录像"
            : device.clock_synced
              ? stats.enhanced
                ? "低照提亮中"
                : "已校时"
              : "等待校时";
    if (!live) {
      clearImage();
      stopAudio();
    }
    for (const id of ["listen", "talk", "save"]) $(id).disabled = !live;
    for (const id of ["armed", "muted", "privacy", "settings", "ring"])
      $(id).disabled = !online;
    for (const id of ["armed", "muted", "privacy"]) {
      $(id).classList.toggle("on", !!settings[id]);
      $(id).setAttribute("aria-pressed", !!settings[id]);
      $(id).querySelector("b").textContent = online
        ? settings[id]
          ? "已开启"
          : "已关闭"
        : "未知";
    }
    const first = res.summary?.latest;
    {
      if (first && latest && first.id !== latest && alerts) {
        toast(labels[first.kind]);
        if (window.Notification?.permission === "granted")
          try {
            new Notification("门前 · " + labels[first.kind]);
          } catch {}
      }
      latest = first?.id || "empty";
    }
    eventList(res.events);
  } catch {
    online = false;
    clearImage();
    if (logged) {
      $("connection").textContent = "网关断开";
      $("connection").className = "";
      stopAudio();
    }
  } finally {
    busy = false;
    if (refreshPending) {
      refreshPending = false;
      setTimeout(poll, 60);
    }
  }
}
$("notify").onclick = async () => {
  alerts = !alerts;
  localStorage.setItem("alerts", alerts ? "on" : "off");
  $("notify").classList.toggle("active", alerts);
  if (alerts && window.Notification?.permission === "default")
    await Notification.requestPermission();
  toast(alerts ? "已开启当前页面提醒，保持本页运行" : "已关闭页面提醒");
};
$("ring").onclick = async () => {
  try {
    toast((await api("ring", {})) ? "测试按铃成功" : "请等待两秒再试");
    poll();
  } catch (err) {
    fail(err);
  }
};
for (const id of ["armed", "muted", "privacy"])
  $(id).onclick = async () => {
    try {
      const next = !device.settings[id];
      $(id).disabled = true;
      await api("configure", { [id]: next });
      device.settings[id] = next;
      $(id).classList.toggle("on", next);
      $(id).querySelector("b").textContent = next ? "已开启" : "已关闭";
      setTimeout(poll, 850);
      if (id === "privacy") {
        clearImage();
        stopAudio();
      }
      toast("已更新");
    } catch (err) {
      fail(err);
    }
  };
$("fullscreen").onclick = () =>
  document.fullscreenElement
    ? document.exitFullscreen()
    : document.querySelector(".camera").requestFullscreen().catch(fail);
$("save").onclick = () => {
  if (frame) {
    const a = document.createElement("a");
    a.href = frame;
    a.download = "door-" + Date.now() + ".jpg";
    a.click();
  }
};
for (const b of document.querySelectorAll("[data-close]"))
  b.onclick = () => b.closest("dialog").close();
$("reply").onclick = () => {
  stopAudio();
  $("choices").replaceChildren(
    ...Object.entries(replies).map(([id, text]) => {
      const b = document.createElement("button");
      b.textContent = text;
      b.onclick = async () => {
        for (const el of $("choices").children) el.disabled = true;
        b.textContent = "正在播放…";
        try {
          await api("reply", { id });
          $("phrases").close();
          toast("回复已发送");
        } catch {
          $("phrases").close();
          toast("播放失败，请检查设备状态、对讲占用和网关中文语音包");
        }
      };
      return b;
    }),
  );
  $("phrases").showModal();
};
const player = $("player");
let playback;
function stopReview() {
  playback?.abort();
  playback = null;
  player.pause();
  if (player.src.startsWith("blob:")) URL.revokeObjectURL(player.src);
  player.removeAttribute("src");
  player.hidden = true;
  player.load();
}
$("review").onclose = () => {
  stopReview();
  $("still").removeAttribute("src");
};
function review(e) {
  stopAudio();
  $("tags").replaceChildren(
    ...(e.meta.detections || []).map((det) => {
      const tag = document.createElement("span");
      tag.textContent =
        ({ person: "访客", parcel: "包裹", cat: "猫", dog: "狗" }[det.label] ||
          det.label) +
        " " +
        Math.round(det.score * 100) +
        "%";
      return tag;
    }),
  );
  $("title").textContent = labels[e.kind];
  $("detail").textContent =
    (e.meta.clock_synced
      ? stamp(e.ts)
      : "未校时，收到于 " + stamp(e.received)) +
    (e.meta.visitor ? " · " + e.meta.visitor : "") +
    (!e.ready ? " · 录像生成中，请稍后重新打开" : "");
  $("still").hidden = !e.photo;
  if (e.photo) $("still").src = "/api/photo/" + e.id;
  $("replay").disabled = !e.ready || !e.photo;
  $("replay").textContent = "回放";
  $("replay").onclick = async () => {
    stopReview();
    const fallback = () => {
      $("still").hidden = false;
      $("still").src = "/api/replay/" + e.id + "?t=" + Date.now();
    };
    if (!device.mp4 || !player.canPlayType("video/mp4")) return fallback();
    $("replay").disabled = true;
    $("replay").textContent = "准备中";
    const ctrl = new AbortController();
    playback = ctrl;
    try {
      const r = await fetch("/api/video/" + e.id, { signal: ctrl.signal });
      if (!r.ok) throw Error();
      const data = await r.blob();
      if (ctrl.signal.aborted) return;
      player.src = URL.createObjectURL(data);
      player.hidden = false;
      $("still").hidden = true;
      await player.play();
    } catch {
      if (!ctrl.signal.aborted) {
        stopReview();
        fallback();
      }
    } finally {
      if (!ctrl.signal.aborted || !playback) {
        $("replay").disabled = false;
        $("replay").textContent = "回放";
      }
    }
  };
  $("download").hidden = !e.ready || !e.photo;
  $("download").href = "/api/clip/" + e.id;
  $("download").download = e.id + ".zip";
  $("video").hidden = !e.ready || !e.photo || !device.mp4;
  $("video").href = "/api/video/" + e.id;
  $("video").download = e.id + ".mp4";
  $("pin").textContent = e.pin ? "取消收藏" : "收藏";
  $("pin").onclick = () =>
    api("pin", { id: e.id })
      .then(() => {
        $("review").close();
        poll();
      })
      .catch(fail);
  $("delete").onclick = () => {
    if (confirm("删除此事件及录像？门铃离线时将在重连后同步删除。"))
      api("delete", { id: e.id })
        .then(() => {
          $("review").close();
          poll();
        })
        .catch(fail);
  };
  $("review").showModal();
}
function faceList(names) {
  $("faces").replaceChildren(
    ...names.map((name) => {
      const row = document.createElement("div");
      row.className = "row";
      row.textContent = name;
      const button = document.createElement("button");
      button.textContent = "删除特征";
      button.onclick = () => {
        if (confirm("删除 " + name + " 的特征？"))
          api("forget", { name })
            .then(() => faceList(names.filter((n) => n !== name)))
            .catch(fail);
      };
      row.append(button);
      return row;
    }),
  );
}
const editor = $("editor"),
  brush = editor.getContext("2d");
let origin = null,
  previousRect = "";
function rect(id) {
  const s = $(id).value.trim();
  return s ? s.split(/[,，]/).map(Number) : null;
}
function paintEditor() {
  brush.fillStyle = "#172924";
  brush.fillRect(0, 0, 640, 360);
  if (
    frame &&
    $("live").complete &&
    $("live").naturalWidth &&
    !device.settings?.privacy
  )
    brush.drawImage($("live"), 0, 0, 640, 360);
  for (const id of ["zone", "mask"]) {
    const r = rect(id);
    if (!r || r.length !== 4 || !r.every(Number.isFinite)) continue;
    const [x, y, w, h] = r.map((v, i) => v * (i % 2 ? 360 : 640));
    brush.fillStyle = id === "mask" ? "#111918eb" : "#3effba28";
    brush.fillRect(x, y, w, h);
    brush.lineWidth = id === area ? 3 : 1;
    brush.strokeStyle = id === "mask" ? "#ffb584" : "#6effc7";
    brush.strokeRect(x, y, w, h);
    brush.fillStyle = brush.strokeStyle;
    brush.font = "bold 16px sans-serif";
    brush.fillText(
      id === "mask" ? "隐私遮挡" : "包裹检测",
      Math.min(x + 6, 560),
      Math.min(y + 22, 352),
    );
  }
}
function setArea(id) {
  area = id;
  for (const b of document.querySelectorAll("[data-area]"))
    b.setAttribute("aria-pressed", b.dataset.area === area);
  $("clearZone").textContent = id === "zone" ? "恢复默认" : "取消遮挡";
  $("help").textContent =
    id === "zone"
      ? "拖动画框，让包裹底边中心落在绿色区域内。"
      : "拖动画框，保存后遮挡区将从识别和录像中移除。";
  paintEditor();
}
for (const b of document.querySelectorAll("[data-area]"))
  b.onclick = () => setArea(b.dataset.area);
$("clearZone").onclick = () => {
  $(area).value = area === "zone" ? "0.08,0.55,0.84,0.43" : "";
  paintEditor();
};
$("zone").oninput = $("mask").oninput = paintEditor;
function point(e) {
  const r = editor.getBoundingClientRect();
  return [(e.clientX - r.x) / r.width, (e.clientY - r.y) / r.height].map((v) =>
    Math.round(1000 * Math.max(0, Math.min(1, v))),
  );
}
editor.onpointerdown = (e) => {
  if (!e.isPrimary) return;
  editor.setPointerCapture(e.pointerId);
  origin = point(e);
  previousRect = $(area).value;
};
editor.onpointermove = (e) => {
  if (!origin || !e.isPrimary) return;
  const [x, y] = point(e),
    [a, b] = origin;
  $(area).value = [
    Math.min(x, a),
    Math.min(y, b),
    Math.abs(x - a),
    Math.abs(y - b),
  ]
    .map((v) => v / 1000)
    .join(",");
  paintEditor();
};
editor.onpointerup = editor.onpointercancel = (e) => {
  if (!e.isPrimary || !origin) return;
  editor.onpointermove(e);
  if (e.type === "pointercancel" || Math.min(...rect(area).slice(2)) < 0.05) {
    $(area).value = previousRect;
    toast("请拖动选取至少占宽高 5% 的范围");
  }
  origin = null;
  paintEditor();
};
const hhmm = (n) =>
  [Math.floor(n / 60), n % 60].map((v) => String(v).padStart(2, "0")).join(":");
const mins = (id) => {
  const [h, m] = $(id).value.split(":").map(Number);
  return h * 60 + m;
};
const fields = ["threshold", "linger", "parcel_threshold", "volume", "remind"];
const checks = ["face", "quiet", "parcel_enabled", "enhance"];
$("volume").oninput = () => {
  $("volumeText").textContent = $("volume").value + "%";
};
$("settings").onclick = () => {
  if (device.version !== "0.2.0") return toast("请先升级门铃设备端");
  const s = device.settings;
  for (const id of [...fields, "zone", "mask"]) $(id).value = s[id] ?? "";
  for (const id of checks) $(id).checked = !!s[id];
  for (const id of ["quiet_start", "quiet_end"]) $(id).value = hhmm(s[id]);
  $("tz").textContent =
    "按本机时区保存 · " +
    Intl.DateTimeFormat().resolvedOptions().timeZone +
    "。时段内仍记录按铃。";
  $("volume").oninput();
  faceList(device.faces);
  setArea("zone");
  $("prefs").showModal();
};
$("options").onsubmit = async (e) => {
  e.preventDefault();
  const obj = {
    zone: rect("zone"),
    mask: rect("mask"),
    quiet_start: mins("quiet_start"),
    quiet_end: mins("quiet_end"),
    utc_offset: -new Date().getTimezoneOffset(),
  };
  for (const id of fields) obj[id] = +$(id).value;
  for (const id of checks) obj[id] = $(id).checked;
  for (const box of [obj.zone, obj.mask]) {
    if (
      box &&
      (box.length !== 4 ||
        box.some((v) => !Number.isFinite(v) || v < 0) ||
        box[2] < 0.05 ||
        box[3] < 0.05 ||
        box[0] + box[2] > 1.000001 ||
        box[1] + box[3] > 1.000001)
    )
      return toast("区域超出画面或范围太小");
  }
  if (obj.quiet && obj.quiet_start === obj.quiet_end)
    return toast("请设置不同的起止时间");
  try {
    await api("configure", obj);
    localStorage.setItem("voice", $("voice").checked ? "on" : "off");
    clearImage();
    $("prefs").close();
    toast("设置已保存");
    setTimeout(poll, 850);
  } catch (err) {
    fail(err);
  }
};
$("enroll").onclick = async () => {
  const name = $("name").value.trim();
  if (!name || !confirm("确认已取得本人同意，登记或更新 " + name + " 的特征？"))
    return;
  try {
    await api("enroll", { name });
    faceList([...new Set([...device.faces, name])]);
    $("name").value = "";
    toast("登记成功");
  } catch (err) {
    fail(err);
  }
};
function stopAudio() {
  holding = listen = false;
  stream?.getTracks().forEach((t) => t.stop());
  stream = null;
  mic?.disconnect();
  mic = null;
  if (ws) {
    ws.onclose = null;
    ws.close();
    ws = null;
  }
  if (ctx) {
    ctx.close();
    ctx = null;
  }
  playAt = 0;
  $("listen").classList.remove("active");
  $("talk").classList.remove("active");
}
async function connectAudio() {
  if (ws) return;
  ctx = new AudioContext({ sampleRate: 16000 });
  ws = new WebSocket("wss://" + location.host + "/api/audio");
  ws.binaryType = "arraybuffer";
  ws.onclose = () => {
    stopAudio();
    toast("音频连接已结束");
  };
  ws.onmessage = ({ data }) => {
    if (!listen || holding) return;
    const samples = Float32Array.from(new Int16Array(data), (s) => s / 32768);
    const buffer = ctx.createBuffer(1, samples.length, 16000);
    buffer.copyToChannel(samples, 0);
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(ctx.destination);
    if (playAt > ctx.currentTime + 0.5) return;
    playAt = Math.max(playAt, ctx.currentTime + 0.03);
    source.start(playAt);
    playAt += buffer.duration;
  };
  await ctx.resume();
}
$("listen").onclick = async () => {
  try {
    if (listen) return stopAudio();
    listen = true;
    $("listen").classList.add("active");
    await connectAudio();
  } catch (err) {
    stopAudio();
    fail(err);
  }
};
async function begin() {
  if (holding) return;
  holding = true;
  $("talk").classList.add("active");
  try {
    await connectAudio();
    const capture = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true },
    });
    if (!holding) {
      capture.getTracks().forEach((t) => t.stop());
      return;
    }
    stream = capture;
    await ctx.audioWorklet.addModule("/mic.js");
    if (!holding) return;
    mic = new AudioWorkletNode(ctx, "packets");
    mic.port.onmessage = ({ data }) => {
      if (!holding || ws?.readyState !== 1 || ws.bufferedAmount > 8192) return;
      if ($("voice").checked) {
        const raw = new Int16Array(data),
          shifted = new Int16Array(raw.length);
        for (let i = 0; i < raw.length; i++)
          shifted[i] = raw[Math.floor(i * 0.78)];
        data = shifted.buffer;
      }
      ws.send(data);
    };
    ctx.createMediaStreamSource(stream).connect(mic);
    mic.connect(ctx.destination);
  } catch {
    stopAudio();
    toast("需允许麦克风权限并通过受信任的 HTTPS 访问");
  }
}
function end() {
  if (!holding) return;
  holding = false;
  stream?.getTracks().forEach((t) => t.stop());
  mic?.disconnect();
  $("talk").classList.remove("active");
  if (!listen) stopAudio();
}
$("talk").onpointerdown = (e) => {
  $("talk").setPointerCapture(e.pointerId);
  begin();
};
$("talk").onpointerup =
  $("talk").onpointercancel =
  $("talk").onlostpointercapture =
    end;
$("talk").oncontextmenu = (e) => e.preventDefault();
$("talk").onkeydown = (e) => {
  if (e.code === "Space") {
    e.preventDefault();
    begin();
  }
};
$("talk").onkeyup = end;
window.addEventListener("blur", end);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) stopAudio();
});
function tick() {
  const now = new Date();
  $("date").textContent = now.toLocaleDateString("zh-CN", {
    month: "long",
    day: "numeric",
    weekday: "long",
  });
  $("clock").textContent = now.toLocaleTimeString("zh-CN", { hour12: false });
}
tick();
setInterval(tick, 1000);
api("session")
  .then((valid) => {
    if (valid && !logged) poll();
  })
  .catch(() => {});
setInterval(() => {
  if (logged) poll();
}, 1600);
refresh();
