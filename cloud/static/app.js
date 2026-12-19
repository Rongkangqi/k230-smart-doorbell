"use strict";
const $ = (id) => document.getElementById(id);
const icons = {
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
  removed: "物品移除",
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
  alerts = false,
  busy = false;
let ctx,
  ws,
  mic,
  stream,
  holding = false,
  listen = false,
  playAt = 0;
const main = document.querySelector("main");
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
  logged = on;
  main.hidden = !on;
  $("login").hidden = on;
  if (!on) {
    stopAudio();
    clearImage();
    document.querySelectorAll("dialog").forEach((d) => d.close());
    $("events").replaceChildren();
    signature = latest = "";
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
  canvas.strokeStyle = canvas.fillStyle = "#8ff9d3";
  canvas.font = "bold 14px sans-serif";
  canvas.lineWidth = 2;
  for (const det of device.stats?.detections || []) {
    const [x, y, w, h] = det.box;
    canvas.strokeRect(x, y, w, h);
    const label = { person: "行人", cat: "猫", dog: "狗", parcel: "包裹" }[
      det.label
    ];
    canvas.fillText(
      label + " " + Math.round(det.score * 100) + "%",
      Math.max(0, x),
      Math.max(18, y - 4),
    );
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
    row.className = "event";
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
      labels[e.kind] +
      (e.meta.visitor ? " · " + e.meta.visitor : "");
    const dt = document.createElement("small");
    dt.textContent = e.meta.clock_synced
      ? stamp(e.ts)
      : "未校时 · 收到于 " + stamp(e.received);
    name.append(dt);
    row.append(pic, name);
    row.onclick = () => review(e);
    return row;
  });
  if (!items.length) {
    const p = document.createElement("p");
    p.textContent = "暂无动态。按下门铃或点击「测试门铃」即可验证。";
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
$("filter").onchange = $("prev").onclick = () => {
  cursor = 0;
  latest = "";
  poll();
};
async function poll() {
  if (busy) return;
  busy = true;
  try {
    const res = await api(
      "state?before=" + cursor + "&kind=" + $("filter").value,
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
    $("floor").textContent =
      live && settings.armed
        ? device.stats?.parcel
          ? "门前有物品"
          : device.stats?.calibrated
            ? "地面监测中"
            : "等待地面静止"
        : "检测暂停";
    if (!live) {
      clearImage();
      stopAudio();
    }
    for (const id of ["listen", "talk", "save"]) $(id).disabled = !live;
    for (const id of ["armed", "muted", "privacy", "settings", "ring"])
      $(id).disabled = !online;
    for (const id of ["armed", "muted", "privacy"]) {
      $(id).classList.toggle("on", !!settings[id]);
      $(id).querySelector("b").textContent = online
        ? settings[id]
          ? "已开启"
          : "已关闭"
        : "未知";
    }
    const first = res.events[0];
    if (!cursor && !$("filter").value) {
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
    if (logged) $("connection").textContent = "网关断开";
  } finally {
    busy = false;
  }
}
$("notify").onclick = async () => {
  alerts = !alerts;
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
      await api("configure", { [id]: !device.settings[id] });
      device.settings[id] = !device.settings[id];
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
$("review").onclose = () => $("still").removeAttribute("src");
function review(e) {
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
  $("replay").onclick = () =>
    ($("still").src = "/api/replay/" + e.id + "?t=" + Date.now());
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
$("settings").onclick = () => {
  for (const id of ["threshold", "linger", "zone", "mask"])
    $(id).value = device.settings[id] ?? "";
  $("face").checked = device.settings.face;
  faceList(device.faces);
  $("prefs").showModal();
};
$("options").onsubmit = async (e) => {
  e.preventDefault();
  const rect = (id) =>
    $(id).value.trim() ? $(id).value.split(/[,，]/).map(Number) : null;
  try {
    await api("configure", {
      threshold: +$("threshold").value,
      linger: +$("linger").value,
      face: $("face").checked,
      zone: rect("zone"),
      mask: rect("mask"),
    });
    clearImage();
    toast("设置已保存，地面区域会重新校准");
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
poll();
setInterval(() => {
  if (logged) poll();
}, 1600);
refresh();
