# -*- coding: utf-8 -*-
"""
多卡运营商流量面板 - 本地 HTTP 服务 + Edge 应用窗口模式（无 WebView2/pythonnet 桥接，永不卡 UI）
- 后台独立线程跑 asyncio + Playwright；
- 前端通过标准 fetch 请求 /api/* 与后台通信（带超时与防重入）；
- 支持不限数量的卡、四大运营商（电信已实测；移动/联通/广电实验性接入）、自定义分类、排序、拖拽自由排列；
- 双击桌面快捷方式打开无地址栏的独立应用窗口；关闭窗口闲置 75 秒后后台自动退出（零残留）。
"""
import ctypes
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs, quote

from engine import (
    BASE_DIR, DATA_DIR, BrowserEngine, load_config, save_config, load_state, save_state,
    log, EDGE_EXE, next_card_id, snapshot_path, SORT_MODES, GROUP_MODES,
)
from providers import get_provider, list_providers, provider_ids
from diagnostics import (
    APP_VERSION, BUNDLE_DIR, DIAG_DIR, export_bundle, collect_env_info,
)
from history import (
    get_card_trend, init_db as history_init_db, DB_PATH as HISTORY_DB_PATH,
    export_history_csv, export_history_json,
)

PORT_FILE = DATA_DIR / "server_port.txt"
MUTEX_NAME = "Local\\DualSIMDashboard_HTTPServer_Mutex"
PREFERRED_PORT = 18921

HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>多卡流量面板</title>
<style>
  * { box-sizing: border-box; user-select: none; }
  body {
    margin: 0; padding: 16px 20px 12px;
    background: radial-gradient(circle at 50% -10%, #2a2214 0%, #111110 55%, #0b0b0a 100%);
    color: #f3ead7; font-family: "Microsoft YaHei UI", "Microsoft YaHei", sans-serif;
    min-height: 100vh;
  }
  .topbar { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 10px; flex-wrap: wrap; }
  .brand { font-size: 18px; font-weight: 700; letter-spacing: 1px; color: #f5d486; display: flex; align-items: center; gap: 9px; }
  .brand .dot { width: 9px; height: 9px; border-radius: 50%; background: #e9b949; box-shadow: 0 0 10px #e9b949aa; }
  .brand-sub { font-size: 11px; color: #9b8c6c; font-weight: 400; letter-spacing: 0; }
  .top-actions { display: flex; gap: 8px; flex-wrap: wrap; }
  button {
    cursor: pointer; border: 1px solid #6b5327; background: rgba(233, 185, 73, 0.1);
    color: #f4d58d; border-radius: 7px; padding: 6px 12px; font-size: 12.5px;
    font-family: inherit; transition: all .16s ease; white-space: nowrap;
  }
  button:hover { background: rgba(233, 185, 73, 0.22); border-color: #e9b949; color: #fff2cc; }
  button.primary { background: linear-gradient(135deg, #d4a537, #f0c868); color: #1a1406; border-color: #f0c868; font-weight: 700; }
  button.primary:hover { filter: brightness(1.06); }
  button:disabled { opacity: .45; cursor: not-allowed; }
  #btnRefreshAll.running:disabled { opacity: .9; cursor: progress; }
  button.mini { padding: 3px 8px; font-size: 11px; border-radius: 5px; }
  button.danger { border-color: rgba(235, 110, 90, .45); color: #f29b88; background: rgba(235, 110, 90, .08); }
  button.danger:hover { background: rgba(235, 110, 90, .2); border-color: #f29b88; color: #ffd9d0; }
  button.confirm-login { border-color: #8be0a1; color: #b9f3c7; background: rgba(90, 190, 110, .14); }
  button.active { background: linear-gradient(135deg, #d4a537, #f0c868); color: #1a1406; border-color: #f0c868; font-weight: 700; }

  .toolbar {
    display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
    margin-bottom: 12px; padding: 8px 10px; border-radius: 10px;
    background: rgba(233, 185, 73, 0.05); border: 1px solid rgba(233, 185, 73, 0.14);
  }
  .seg { display: inline-flex; gap: 0; }
  .seg button { border-radius: 0; margin-left: -1px; }
  .seg button:first-child { border-radius: 7px 0 0 7px; margin-left: 0; }
  .seg button:last-child { border-radius: 0 7px 7px 0; }
  .toolbar-label { font-size: 12px; color: #c9b88e; }
  select, input {
    background: #17140f; color: #f3ead7; border: 1px solid #6b5327; border-radius: 7px;
    padding: 5px 8px; font-size: 12.5px; font-family: inherit; outline: none; user-select: text;
  }
  select:focus, input:focus { border-color: #e9b949; }
  #sortSelect { min-width: 170px; }
  .toolbar-hint { font-size: 11px; color: #9b8c6c; margin-left: auto; }

  .group { margin-bottom: 14px; }
  .group-head { display: flex; align-items: center; justify-content: space-between; margin: 4px 2px 8px; gap: 8px; }
  .group-title { display: flex; align-items: center; gap: 7px; font-size: 13.5px; font-weight: 700; color: #e9ca82; letter-spacing: .5px; }
  .group-title .group-count { font-size: 10.5px; font-weight: 400; color: #a89873; background: rgba(233,185,73,.1); border-radius: 9px; padding: 1px 7px; }
  .group-actions { display: flex; gap: 5px; }
  .cards {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(330px, 1fr)); gap: 14px;
    min-height: 58px; border-radius: 12px; padding: 2px; transition: background .12s;
  }
  .cards.drop-target { outline: 1px dashed #e9b949; outline-offset: 3px; background: rgba(233, 185, 73, 0.05); }
  .empty-slot {
    grid-column: 1 / -1; padding: 16px; text-align: center; font-size: 12px; color: #8d8060;
    border: 1px dashed rgba(233, 185, 73, .25); border-radius: 10px;
  }
  .empty-all { padding: 50px 20px; text-align: center; color: #b5a782; font-size: 14px; }
  .onboard {
    max-width: 760px; margin: 26px auto 10px; padding: 26px 24px 22px; text-align: center;
    background: linear-gradient(160deg, rgba(36,30,20,.88), rgba(18,17,15,.96));
    border: 1px solid rgba(233,185,73,.28); border-radius: 16px; box-shadow: 0 14px 40px rgba(0,0,0,.32);
  }
  .onboard h2 { margin: 0 0 8px; font-size: 19px; color: #f5d486; letter-spacing: .5px; }
  .onboard-sub { font-size: 12.5px; color: #c9b88e; line-height: 1.7; }
  .onboard-steps { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin: 20px 0 18px; text-align: left; }
  .onboard-step { position: relative; padding: 12px 12px 12px 44px; border-radius: 10px; background: rgba(233,185,73,.06); border: 1px solid rgba(233,185,73,.16); min-height: 76px; }
  .onboard-step .n {
    position: absolute; left: 12px; top: 12px; width: 22px; height: 22px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center; font-size: 12px; font-weight: 700;
    background: linear-gradient(135deg, #d4a537, #f0c868); color: #1a1406;
  }
  .onboard-step b { display: block; font-size: 13px; color: #f2d183; margin-bottom: 4px; }
  .onboard-step div { font-size: 11.5px; color: #bfb08d; line-height: 1.55; }
  .onboard-foot { margin-top: 10px; font-size: 11px; color: #9b8c6c; }

  .card {
    background: linear-gradient(160deg, rgba(36, 30, 20, .92), rgba(20, 19, 17, .96));
    border: 1px solid rgba(218, 174, 73, .32); border-radius: 14px;
    padding: 14px 15px 12px; position: relative; box-shadow: 0 8px 26px rgba(0,0,0,.35);
    transition: border-color .2s, opacity .15s;
  }
  .card.busy { border-color: #e9b949; }
  .card.dragging { opacity: .35; border-style: dashed; border-color: #e9b949; }
  .card-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 6px; margin-bottom: 6px; }
  .title-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; min-width: 0; }
  .badge { font-size: 10.5px; font-weight: 700; padding: 1.5px 6px; border-radius: 5px; border: 1px solid rgba(255,255,255,.18); }
  .badge.telecom_gd { background: rgba(75,139,245,.18); color: #9cc0ff; border-color: rgba(75,139,245,.5); }
  .badge.mobile { background: rgba(34,197,94,.15); color: #8fe6ad; border-color: rgba(34,197,94,.45); }
  .badge.unicom { background: rgba(239,68,68,.15); color: #ff9d9d; border-color: rgba(239,68,68,.45); }
  .badge.broadnet { background: rgba(245,158,11,.16); color: #ffd28a; border-color: rgba(245,158,11,.45); }
  .exp-tag { font-size: 10px; color: #ffd28a; background: rgba(245,158,11,.12); border: 1px solid rgba(245,158,11,.35); border-radius: 4px; padding: 0 4px; }
  .label { font-size: 15px; font-weight: 700; color: #f2d183; }
  .num { font-size: 11.5px; color: #b5a782; font-family: Consolas, monospace; letter-spacing: .5px; }
  .status-pill { font-size: 10.5px; padding: 2px 7px; border-radius: 10px; background: rgba(90,190,110,.16); color: #8be0a1; border: 1px solid rgba(90,190,110,.25); white-space: nowrap; }
  .status-pill.warn { background: rgba(235,110,90,.15); color: #f29b88; border-color: rgba(235,110,90,.3); }
  .status-pill.muted { background: rgba(180,165,130,.12); color: #c8b891; border-color: rgba(180,165,130,.2); }
  .status-pill.exp { background: rgba(245,158,11,.14); color: #ffd28a; border-color: rgba(245,158,11,.35); }
  .status-pill.running { background: rgba(233,185,73,.16); color: #f4cf6d; border-color: rgba(233,185,73,.42); font-variant-numeric: tabular-nums; }
  .stale-pill { font-size: 10px; padding: 1.5px 6px; border-radius: 10px; background: rgba(245,158,11,.14); color: #ffd28a; border: 1px solid rgba(245,158,11,.4); white-space: nowrap; }
  .elapsed-text { font-size: 12px; color: #f4cf6d; font-family: Consolas, "Microsoft YaHei UI", monospace; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .sub-label { font-size: 11px; color: #b5a782; margin-top: 4px; display: flex; align-items: center; gap: 5px; }
  .hero { display: flex; align-items: baseline; gap: 6px; margin: 2px 0 4px; }
  .hero .val { font-size: 42px; font-weight: 800; color: #f7d67d; font-family: "Segoe UI", Consolas, sans-serif; letter-spacing: -1px; line-height: 1.12; text-shadow: 0 0 22px rgba(247,214,125,.2); }
  .hero .unit { font-size: 17px; color: #d6b35c; font-weight: 600; }
  .meta { font-size: 11.5px; color: #cfc2a4; line-height: 1.65; margin-top: 3px; min-height: 58px; }
  .meta b { color: #f1d691; font-weight: 600; }
  .bar-wrap { height: 6px; background: rgba(255,255,255,.07); border-radius: 4px; overflow: hidden; margin: 8px 0 6px; }
  .bar { height: 100%; background: linear-gradient(90deg, #b8892b, #f4cf6d); border-radius: 4px; transition: width .4s ease; }
  .actions { display: flex; gap: 6px; margin-top: 8px; align-items: center; justify-content: space-between; flex-wrap: wrap; }
  .actions .grp { display: flex; gap: 6px; flex-wrap: wrap; }
  .stale-note { font-size: 10.5px; color: #c9a25a; }
  .err { font-size: 11px; color: #f08c78; margin-top: 4px; min-height: 15px; line-height: 1.3; word-break: break-all; }
  .bottom {
    margin-top: 11px; padding: 9px 12px; border-radius: 9px;
    background: rgba(233, 185, 73, 0.07); border: 1px solid rgba(233, 185, 73, 0.16);
    font-size: 12px; color: #e3cf9c; line-height: 1.45; min-height: 38px;
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
  }
  .foot { margin-top: 8px; font-size: 10.5px; color: #7e745c; display: flex; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
  .conn-warn { color: #f29b88; font-size: 11px; margin-left: 8px; }

  .modal-mask { display: none; position: fixed; inset: 0; background: rgba(0,0,0,.62); align-items: center; justify-content: center; z-index: 99; }
  .modal-mask.show { display: flex; }
  .modal {
    width: min(560px, 90vw); max-height: 86vh; overflow-y: auto; background: #1b1812;
    border: 1px solid #b78d38; border-radius: 12px; padding: 16px 18px;
    box-shadow: 0 16px 50px rgba(0,0,0,.6);
  }
  .modal h3 { margin: 0 0 10px; color: #f4cf6d; font-size: 15px; display: flex; justify-content: space-between; align-items: center; gap: 10px; }
  table { width: 100%; border-collapse: collapse; font-size: 12px; }
  th, td { text-align: left; padding: 6px 6px; border-bottom: 1px solid rgba(255,255,255,.07); color: #e8ddc4; }
  th { color: #d5b66c; font-weight: 600; background: rgba(233,185,73,.06); }
  .tag { font-size: 10px; padding: 1px 5px; border-radius: 4px; margin-right: 4px; }
  .tag.g { background: rgba(110,190,255,.14); color: #9bd1ff; }
  .tag.d { background: rgba(200,160,255,.14); color: #d0b3ff; }
  .tag.zero { background: rgba(150,150,150,.12); color: #999; }

  .form { display: flex; flex-direction: column; gap: 10px; }
  .form label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #c9b88e; }
  .form input, .form select { width: 100%; padding: 7px 9px; font-size: 13px; }
  .form-tip { font-size: 11.5px; color: #9b8c6c; line-height: 1.5; min-height: 17px; }
  .form-tip.err-tip { color: #f29b88; }
  .form-actions { display: flex; gap: 8px; align-items: center; margin-top: 4px; }
  .form-actions .spacer { flex: 1; }

  /* 第四迭代：用量趋势 / 可撑天数看板 */
  .modal.wide { width: min(880px, 94vw); }
  .trend-tabs { display: flex; gap: 6px; align-items: center; margin-bottom: 10px; flex-wrap: wrap; }
  .trend-now { font-size: 11px; padding: 2px 8px; border-radius: 10px; border: 1px solid transparent; white-space: nowrap; }
  .lv-ok { color: #8be0a1; }
  .lv-warn { color: #ffd28a; }
  .lv-danger { color: #ff9d9d; }
  .lv-na { color: #c8b891; }
  .trend-now.lv-ok { background: rgba(90,190,110,.14); border-color: rgba(90,190,110,.3); }
  .trend-now.lv-warn { background: rgba(245,158,11,.14); border-color: rgba(245,158,11,.35); }
  .trend-now.lv-danger { background: rgba(239,68,68,.16); border-color: rgba(239,68,68,.4); }
  .trend-now.lv-na { background: rgba(180,165,130,.12); border-color: rgba(180,165,130,.2); }
  .trend-stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 10px; }
  .ts-box { background: rgba(233,185,73,.06); border: 1px solid rgba(233,185,73,.16); border-radius: 9px; padding: 8px 10px; }
  .ts-k { font-size: 10.5px; color: #9b8c6c; margin-bottom: 4px; }
  .ts-v { font-size: 17px; font-weight: 700; color: #f4cf6d; line-height: 1.3; }
  .ts-v span { font-size: 11px; color: #c9b88e; font-weight: 400; }
  .ts-v.lv-ok { color: #8be0a1; }
  .ts-v.lv-warn { color: #ffd28a; }
  .ts-v.lv-danger { color: #ff9d9d; }
  .ts-v.lv-na { color: #c8b891; }
  .trend-chart { background: rgba(0,0,0,.2); border: 1px solid rgba(233,185,73,.14); border-radius: 9px; padding: 6px 4px 2px; }
  .trend-empty { padding: 16px; text-align: center; font-size: 12px; color: #9b8c6c; background: rgba(0,0,0,.18); border: 1px dashed rgba(233,185,73,.25); border-radius: 9px; line-height: 1.6; }
  .trend-note { font-size: 11px; color: #9b8c6c; line-height: 1.6; margin-top: 8px; }
</style>
</head>
<body>
<div class="topbar">
  <div class="brand"><span class="dot"></span>多卡流量面板 <span class="brand-sub">免登静默查询</span><span id="connWarn" class="conn-warn"></span></div>
  <div class="top-actions">
    <button id="btnRefreshAll" class="primary" onclick="doAction('refresh', 'all')">一键刷新全部</button>
    <button onclick="openAdd()">＋ 添加卡</button>
    <button id="btnExportDiag" onclick="openDiagExport()" title="导出脱敏诊断包（默认不含页面截图），出问题发给开发者即可定位">导出诊断包</button>
    <button onclick="quitPanel()">退出</button>
  </div>
</div>

<div class="toolbar">
  <div class="seg" id="groupModeSeg">
    <button data-mode="custom" onclick="setGroupMode('custom')" title="按你自建的分类展示，可拖动卡片跨分类移动">自定义分类</button>
    <button data-mode="carrier" onclick="setGroupMode('carrier')" title="按运营商自动分组（电信/移动/联通/广电）">按运营商</button>
    <button data-mode="none" onclick="setGroupMode('none')" title="全部卡片放在一起">不分类</button>
  </div>
  <span class="toolbar-label">排序</span>
  <select id="sortSelect" onchange="onSortChange()" title="自由排列模式下可拖动卡片改变位置">
    <option value="manual">自由排列（拖动卡片）</option>
    <option value="flow_desc">通用流量剩余 高→低</option>
    <option value="flow_asc">通用流量剩余 低→高</option>
    <option value="balance_desc">话费余额 高→低</option>
    <option value="balance_asc">话费余额 低→高</option>
    <option value="voice_desc">剩余通话 多→少</option>
    <option value="voice_asc">剩余通话 少→多</option>
    <option value="updated_desc">最近更新 新→旧</option>
  </select>
  <button id="btnAddGroup" class="mini" onclick="addGroup()">＋ 新建分类</button>
  <button id="btnBoard" class="mini" onclick="openBoard()" title="查看各卡近 7 天日均消耗、预计可撑天数与趋势图">用量看板</button>
  <button id="btnNotify" class="mini" onclick="toggleLowNotify()" title="开启后，面板打开期间通用流量 ≤5GB 或 ≤1GB 时弹出系统提醒（每张卡每档每天最多一次）">🔔 低余量提醒：关</button>
  <div class="toolbar-hint" id="barHint"></div>
</div>

<div id="groupsRoot"></div>

<div class="bottom">
  <div id="msgText" style="flex:1"><span id="msgNotice">正在加载状态…</span></div>
  <div id="elapsedText" class="elapsed-text" style="display:none"></div>
</div>
<div class="foot">
  <span>主数字 = 国内通用流量剩余（不含定向、不含过期包）</span>
  <span>出问题请点「导出诊断包」（已脱敏，默认不含页面截图），把 zip 发给开发者即可定位</span>
  <span>直接关窗口即可，闲置 1 分钟后台自动退出</span>
</div>

<div class="modal-mask" id="modalMask" onclick="if(event.target===this)closeModal()">
  <div class="modal">
    <h3><span id="modalTitle">标题</span><button onclick="closeModal()">关闭</button></h3>
    <div id="modalBody"></div>
  </div>
</div>

<script>
let stateCache = { cards: {}, busy: {}, busy_since: {}, batch: null, notice: "", ui: {group_mode: "custom", sort_mode: "manual", groups: []}, providers: [] };
let lastStateJson = "";
let inFlight = false;
let dragCid = null;
let dragFromGroup = null;
let dragSnapshot = "";
let modalCtx = {};

function setNotice(text) {
  const el = document.getElementById("msgNotice");
  if (el) el.textContent = text;
  else {
    const m = document.getElementById("msgText");
    if (m) m.textContent = text;
  }
}
function fmtElapsed(sec) {
  sec = Math.max(0, Math.floor(Number(sec) || 0));
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  const p = (n) => String(n).padStart(2, "0");
  return h > 0 ? `${p(h)}:${p(m)}:${p(s)}` : `${p(m)}:${p(s)}`;
}
function busySinceSec(cid) {
  const v = (stateCache.busy_since || {})[cid];
  return Number(v) || 0;
}
function tickTimers() {
  const now = Date.now() / 1000;
  const busy = stateCache.busy || {};
  const busyCids = Object.keys(busy).filter(cid => busy[cid]);
  const batch = stateCache.batch;
  const btn = document.getElementById("btnRefreshAll");
  const elapsedEl = document.getElementById("elapsedText");
  const refreshing = busyCids.some(cid => busy[cid] === "refresh");
  const batchActive = !!(batch && Number(batch.total || 0) > 0);

  if (btn) {
    if (batchActive) {
      const done = Number(batch.done || 0), total = Number(batch.total || 0);
      const cur = Math.min(total || (done + 1), done + 1);
      btn.classList.add("running");
      btn.disabled = true;
      btn.textContent = `刷新中 ${cur}/${total} · ${fmtElapsed(now - Number(batch.started_at || now))}`;
    } else if (refreshing) {
      const times = busyCids.filter(cid => busy[cid] === "refresh").map(cid => busySinceSec(cid) || now);
      btn.classList.add("running");
      btn.disabled = true;
      btn.textContent = `刷新中 · ${fmtElapsed(now - Math.min(...times))}`;
    } else {
      btn.classList.remove("running");
      btn.disabled = busyCids.length > 0 || Object.keys(stateCache.cards || {}).length === 0;
      btn.textContent = "一键刷新全部";
    }
  }

  if (elapsedEl) {
    if (batchActive) {
      const done = Number(batch.done || 0), total = Number(batch.total || 0);
      const cur = Math.min(total || (done + 1), done + 1);
      elapsedEl.textContent = `第 ${cur}/${total} 张 · 已用时 ${fmtElapsed(now - Number(batch.started_at || now))}`;
      elapsedEl.style.display = "";
    } else if (refreshing) {
      const times = busyCids.filter(cid => busy[cid] === "refresh").map(cid => busySinceSec(cid) || now);
      elapsedEl.textContent = `查询中 · 已用时 ${fmtElapsed(now - Math.min(...times))}`;
      elapsedEl.style.display = "";
    } else if (busyCids.some(cid => busy[cid] === "login")) {
      const times = busyCids.filter(cid => busy[cid] === "login").map(cid => busySinceSec(cid) || now);
      elapsedEl.textContent = `登录中 · 已用时 ${fmtElapsed(now - Math.min(...times))}`;
      elapsedEl.style.display = "";
    } else {
      elapsedEl.textContent = "";
      elapsedEl.style.display = "none";
    }
  }

  document.querySelectorAll("[data-elapsed-since]").forEach(el => {
    const since = Number(el.dataset.elapsedSince);
    if (!isNaN(since) && since > 0) el.textContent = fmtElapsed(now - since);
  });
}
setInterval(tickTimers, 250);

function esc(s) {
  return String(s === null || s === undefined ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
function fmtGb(v) { return (v === null || v === undefined) ? "--" : Number(v).toFixed(2); }
function fmtNum2(v) { return (v === null || v === undefined) ? "--" : Number(v).toFixed(2); }
function providerOf(id) {
  const list = stateCache.providers || [];
  return list.find(p => p.id === id) || {id: id, name: id, short: id || "未知", color: "#9ca3af", experimental: false, login_tip: "", hall_url: ""};
}
function cardOf(cid) { return stateCache.cards[cid] || {}; }

/* ---------------- 排序 ---------------- */
function numOrNull(v) { return (v === null || v === undefined || v === "" || isNaN(Number(v))) ? null : Number(v); }
function sortCids(cids, mode) {
  const arr = [...cids];
  mode = mode || stateCache.ui.sort_mode || "manual";
  if (mode === "manual") {
    return arr.sort((a, b) => (cardOf(a).order || 0) - (cardOf(b).order || 0));
  }
  const parts = mode.split("_");
  const field = parts[0], dir = parts[1];
  const val = (cid) => {
    const c = cardOf(cid);
    if (field === "flow") return numOrNull(c.flow_gb);
    if (field === "balance") return numOrNull(c.balance);
    if (field === "voice") return numOrNull(c.voice_min);
    if (field === "updated") return c.updated_at || null;
    return null;
  };
  return arr.sort((a, b) => {
    const av = val(a), bv = val(b);
    if (av === null && bv === null) return (cardOf(a).order || 0) - (cardOf(b).order || 0);
    if (av === null) return 1;
    if (bv === null) return -1;
    if (field === "updated") return String(bv).localeCompare(String(av));
    return dir === "asc" ? av - bv : bv - av;
  });
}

/* ---------------- 分组 ---------------- */
function buildGroups() {
  const mode = stateCache.ui.group_mode || "custom";
  const all = Object.values(stateCache.cards || {});
  if (mode === "none") {
    return [{ name: "", title: "", cards: all.map(c => c.id) }];
  }
  if (mode === "carrier") {
    const out = [];
    for (const p of (stateCache.providers || [])) {
      const cids = all.filter(c => c.carrier === p.id).map(c => c.id);
      if (cids.length) out.push({ name: "carrier:" + p.id, title: p.name, cards: cids });
    }
    return out;
  }
  const groups = (stateCache.ui.groups || []).map(g => ({ name: g, title: g, cards: [] }));
  const map = new Map(groups.map(g => [g.name, g]));
  const uncat = { name: "未分类", title: "未分类", cards: [], uncat: true };
  for (const c of all) {
    if (c.group && map.has(c.group)) map.get(c.group).cards.push(c.id);
    else uncat.cards.push(c.id);
  }
  return [...groups, uncat];
}

function layoutSnapshot() {
  return [...document.querySelectorAll(".group .cards")].map(g => g.dataset.group + "||" + [...g.querySelectorAll(".card")].map(e => e.dataset.cid).join(",")).join(";");
}

/* ---------------- 渲染 ---------------- */
function render() {
  if (dragCid) return;
  const ui = stateCache.ui || {};
  const sel = document.getElementById("sortSelect");
  if (document.activeElement !== sel) sel.value = ui.sort_mode || "manual";
  document.querySelectorAll("#groupModeSeg button").forEach(b => b.classList.toggle("active", b.dataset.mode === (ui.group_mode || "custom")));
  document.getElementById("btnAddGroup").style.display = (ui.group_mode === "custom" || !ui.group_mode) ? "" : "none";
  const mode = ui.group_mode || "custom";
  document.getElementById("barHint").textContent = (mode === "carrier") ? "同运营商内可拖动排序" : "拖动卡片可调整顺序/分类";
  setNotice(stateCache.notice || "就绪");

  const root = document.getElementById("groupsRoot");
  root.innerHTML = "";
  const total = Object.keys(stateCache.cards || {}).length;
  if (!total) {
    root.innerHTML = `
      <div class="onboard">
        <h2>三步开始使用多卡流量面板</h2>
        <div class="onboard-sub">所有数据只保存在本机。首次在弹出窗口完成运营商官网登录后，以后点刷新即可静默获取余量，无需再输验证码。</div>
        <div class="onboard-steps">
          <div class="onboard-step"><span class="n">1</span><b>添加卡片</b><div>选择运营商，填写备注名和 11 位手机号</div></div>
          <div class="onboard-step"><span class="n">2</span><b>登录一次</b><div>在弹出窗口完成运营商官网登录，会话保存在本机</div></div>
          <div class="onboard-step"><span class="n">3</span><b>随时刷新</b><div>一键刷新全部卡片，自动记录历史趋势与可撑天数</div></div>
        </div>
        <button class="primary" onclick="openAdd()">＋ 添加第一张卡</button>
        <div class="onboard-foot">添加后会引导你直接打开登录窗口</div>
      </div>`;
    document.getElementById("btnRefreshAll").disabled = true;
    tickTimers();
    updateNotifyBtn();
    return;
  }
  for (const g of buildGroups()) {
    const sec = document.createElement("section");
    sec.className = "group";
    sec.dataset.group = g.name;
    if (mode !== "none") {
      const head = document.createElement("div");
      head.className = "group-head";
      let actions = "";
      if (mode === "custom" && !g.uncat) {
        actions = `<button class="mini" data-act="rename" data-name="${esc(g.name)}" onclick="onGroupBtn(this)">重命名</button>` +
                  `<button class="mini danger" data-act="delete" data-name="${esc(g.name)}" onclick="onGroupBtn(this)">删除分类</button>`;
      }
      head.innerHTML = `<div class="group-title"><span>${esc(g.title)}</span><span class="group-count">${g.cards.length}</span></div><div class="group-actions">${actions}</div>`;
      sec.appendChild(head);
    }
    const grid = document.createElement("div");
    grid.className = "cards";
    grid.dataset.group = g.name;
    const ordered = sortCids(g.cards, ui.sort_mode);
    if (!ordered.length) {
      const slot = document.createElement("div");
      slot.className = "empty-slot";
      slot.textContent = mode === "custom" ? "可以把卡片拖到这里" : "暂无卡片";
      grid.appendChild(slot);
    }
    for (const cid of ordered) grid.appendChild(buildCardEl(cid));
    attachGridDnd(grid);
    sec.appendChild(grid);
    root.appendChild(sec);
  }
  const anyBusy = Object.values(stateCache.busy || {}).some(Boolean);
  document.getElementById("btnRefreshAll").disabled = anyBusy;
  tickTimers();
  updateNotifyBtn();
}

function buildCardEl(cid) {
  const c = cardOf(cid);
  const busy = (stateCache.busy || {})[cid];
  const busySince = busy ? busySinceSec(cid) : 0;
  const p = providerOf(c.carrier);
  const hasFlow = c.flow_gb !== null && c.flow_gb !== undefined;
  const st = c.status || "未绑定";
  let pillClass = "muted";
  if (st === "正常") pillClass = "";
  else if (st === "待核对") pillClass = "exp";
  else if (st !== "未绑定" && st !== "查询中") pillClass = "warn";
  const ratio = (hasFlow && c.total_gb > 0) ? Math.min(100, Math.max(0, c.flow_gb / c.total_gb * 100)) : 0;
  const dirLine = (c.dir_flow_gb !== undefined && c.dir_flow_gb !== null)
    ? `定向流量剩 <b>${fmtGb(c.dir_flow_gb)} GB</b>（共 ${fmtGb(c.dir_total_gb)} GB）` : `定向流量 <b>--</b>`;
  const voiceTxt = (c.voice_min !== undefined && c.voice_min !== null) ? `${c.voice_min} 分钟` : "--";
  const balTxt = (c.balance !== undefined && c.balance !== null) ? `${fmtNum2(c.balance)} 元` : "--";
  const isStale = !busy && (c.stale === true || (!!c.error && hasFlow));
  const expTag = p.experimental ? `<span class="exp-tag" title="该运营商解析规则尚未用真实账号校准，数字请点「明细」或对照官方网厅核对">实验性</span>` : "";
  let errHtml = "";
  if (c.error && !busy) errHtml = `<div class="err">${esc(c.error)}</div>`;
  else if (c.error && busy && hasFlow) errHtml = `<div class="err" style="color:#c9a25a">${esc(c.error)}</div>`;
  const confirmBtn = (busy === "login") ? `<button class="confirm-login" onclick="confirmLogin('${cid}')" title="已在弹窗中登录完成？点这里立即保存会话">完成登录</button>` : "";
  const staleNote = isStale
    ? `⚠ 上次成功更新于 ${esc((c.updated_at || '').slice(5, 16) || '未知')}，当前显示旧数据，可能已过期`
    : (c.updated_at ? '更新于 ' + esc(c.updated_at.slice(5, 16)) : '尚未抓取到余量数据');

  const div = document.createElement("div");
  div.className = "card" + (busy ? " busy" : "");
  div.dataset.cid = cid;
  div.dataset.group = (stateCache.ui.group_mode === "carrier") ? ("carrier:" + c.carrier) : (c.group || "未分类");
  div.draggable = true;
  div.innerHTML = `
    <div class="card-head">
      <div class="title-row"><span class="badge ${esc(p.id)}">${esc(p.short)}</span><span class="label">${esc(c.label || ('卡' + cid))}</span><span class="num">${esc(c.number || '')}</span></div>
      <div style="display:flex;align-items:center;gap:4px;flex-wrap:wrap;justify-content:flex-end">
        ${isStale ? '<span class="stale-pill" title="本次查询失败，当前显示的是上一次成功获取的数据">旧数据</span>' : ''}
        <span class="status-pill ${busy ? 'running' : pillClass}">${busy === 'login' ? '登录中' : (busy === 'refresh' ? '查询中' : esc(st))}${busy && busySince ? ` <span data-elapsed-since="${busySince}">${fmtElapsed(Date.now() / 1000 - busySince)}</span>` : ''}</span>
      </div>
    </div>
    <div class="sub-label">国内通用流量剩余 ${expTag}</div>
    <div class="hero"><span class="val">${fmtGb(c.flow_gb)}</span><span class="unit">GB</span></div>
    <div class="bar-wrap"><div class="bar" style="width:${ratio}%"></div></div>
    <div class="meta">
      <div>通用总量 <b>${fmtGb(c.total_gb)} GB</b>${hasFlow ? ` · 已用 <b>${fmtGb(c.used_gb)} GB</b>` : ''}</div>
      <div>${dirLine}</div>
      <div>剩余通话 <b>${voiceTxt}</b> · 话费余额 <b>${balTxt}</b></div>
    </div>
    <div class="actions">
      <div class="grp">
        <button class="primary" onclick="doAction('refresh', '${cid}')" ${busy ? 'disabled' : ''} title="${c.error ? '重新查询这张卡，成功后会覆盖旧数据标记' : '静默查询运营商最新余量'}">${busy ? '处理中…' : (c.error ? '重试查询' : '刷新')}</button>
        <button onclick="doAction('login', '${cid}')" ${busy ? 'disabled' : ''}>登录 / 重登</button>
        ${confirmBtn}
      </div>
      <div class="grp">
        <button onclick="openTrend('${cid}')" title="查看历史用量趋势与预计可撑天数">趋势</button>
        <button onclick="showDetail('${cid}')" ${hasFlow ? '' : 'disabled'}>明细</button>
        <button onclick="openEdit('${cid}')" title="编辑信息 / 移动分类 / 删除卡片">编辑</button>
      </div>
    </div>
    <div class="stale-note" style="margin-top:5px${isStale ? ';color:#ffb86b' : ''}">${staleNote}</div>
    ${errHtml}
  `;
  div.addEventListener("dragstart", onCardDragStart);
  div.addEventListener("dragend", onCardDragEnd);
  return div;
}

/* ---------------- 拖拽排序 ---------------- */
function onCardDragStart(e) {
  const el = e.currentTarget;
  dragCid = el.dataset.cid;
  const grid = el.closest(".cards");
  dragFromGroup = grid ? grid.dataset.group : "";
  dragSnapshot = layoutSnapshot();
  el.classList.add("dragging");
  try {
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", dragCid);
  } catch (err) {}
}

function attachGridDnd(grid) {
  grid.addEventListener("dragover", (e) => {
    if (!dragCid) return;
    const mode = stateCache.ui.group_mode || "custom";
    if (mode === "carrier" && grid.dataset.group !== dragFromGroup) return;
    e.preventDefault();
    try { e.dataTransfer.dropEffect = "move"; } catch (err) {}
    document.querySelectorAll(".cards.drop-target").forEach(x => { if (x !== grid) x.classList.remove("drop-target"); });
    grid.classList.add("drop-target");
    const draggingEl = document.querySelector('.card[data-cid="' + dragCid + '"]');
    if (!draggingEl) return;
    const target = e.target.closest ? e.target.closest(".card") : null;
    if (target && target !== draggingEl && grid.contains(target)) {
      const rect = target.getBoundingClientRect();
      const before = e.clientX < rect.left + rect.width / 2;
      grid.querySelectorAll(".empty-slot").forEach(x => x.remove());
      const ref = before ? target : target.nextSibling;
      if (ref !== draggingEl && ref !== draggingEl.nextSibling) grid.insertBefore(draggingEl, ref);
    } else {
      grid.querySelectorAll(".empty-slot").forEach(x => x.remove());
      if (draggingEl.parentElement !== grid || grid.lastElementChild !== draggingEl) grid.appendChild(draggingEl);
    }
  });
  grid.addEventListener("dragleave", (e) => {
    if (!grid.contains(e.relatedTarget)) grid.classList.remove("drop-target");
  });
  grid.addEventListener("drop", (e) => {
    e.preventDefault();
    grid.classList.remove("drop-target");
  });
}

async function onCardDragEnd(e) {
  if (!dragCid) return;
  const el = e.currentTarget;
  el.classList.remove("dragging");
  document.querySelectorAll(".cards.drop-target").forEach(x => x.classList.remove("drop-target"));
  const after = layoutSnapshot();
  const moved = after !== dragSnapshot;
  dragCid = null; dragFromGroup = null; dragSnapshot = "";
  if (!moved) { render(); return; }
  await persistLayout();
}

async function persistLayout() {
  const mode = stateCache.ui.group_mode || "custom";
  const groupsPayload = [];
  let idx = 0;
  for (const grid of [...document.querySelectorAll(".group .cards")]) {
    let gname = grid.dataset.group || "";
    if (mode === "custom" && gname === "未分类") gname = "";
    if (mode === "carrier") gname = "";
    const cids = [...grid.querySelectorAll(".card")].map(el => el.dataset.cid);
    groupsPayload.push({ name: gname, cids: cids });
    for (const cid of cids) {
      idx += 1;
      if (stateCache.cards[cid]) {
        stateCache.cards[cid].order = idx * 10;
        if (mode === "custom") stateCache.cards[cid].group = gname;
      }
    }
  }
  stateCache.ui.sort_mode = "manual";
  lastStateJson = "";
  try { await apiPost("/api/order", { groups: groupsPayload, group_mode: mode }); } catch (err) {}
  poll();
}

/* ---------------- 通用请求 / 轮询 ---------------- */
async function apiPost(path, body) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), 8000);
  try {
    const r = await fetch(path, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body || {}),
      signal: ctrl.signal
    });
    return await r.json();
  } finally {
    clearTimeout(t);
  }
}
async function apiGet(path) {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), 8000);
  try {
    const r = await fetch(path, {cache: "no-store", signal: ctrl.signal});
    return await r.json();
  } finally {
    clearTimeout(t);
  }
}

async function poll() {
  if (inFlight) return;
  inFlight = true;
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), 5000);
  try {
    const r = await fetch("/api/state?_=" + Date.now(), {cache: "no-store", signal: ctrl.signal});
    const st = await r.json();
    const s = JSON.stringify(st);
    document.getElementById("connWarn").textContent = "";
    if (s !== lastStateJson) {
      lastStateJson = s;
      stateCache = st;
      render();
      maybeNotifyLow();
    }
  } catch (e) {
    if (!dragCid) document.getElementById("connWarn").textContent = "（后台连接中断）";
  } finally {
    clearTimeout(t);
    inFlight = false;
  }
}
setInterval(poll, 1500);
poll();

/* ---------------- 动作 ---------------- */
async function doAction(type, cid) {
  setNotice(type === "login" ? "正在打开登录窗口…" : "已提交后台查询请求…");
  try {
    const res = await apiPost("/api/" + type, {cid: cid});
    if (res && res.ok === false && res.msg) setNotice(res.msg);
    if (res && res.ok !== false && type === "refresh") {
      const now = Date.now() / 1000;
      if (cid === "all") {
        stateCache.batch = stateCache.batch || {started_at: now, total: Object.keys(stateCache.cards || {}).length || 1, done: 0, kind: "all"};
      } else {
        stateCache.busy = stateCache.busy || {};
        stateCache.busy_since = stateCache.busy_since || {};
        stateCache.busy[cid] = "refresh";
        stateCache.busy_since[cid] = now;
      }
      tickTimers();
    }
  } catch (e) {}
  poll();
}
async function confirmLogin(cid) {
  try { await apiPost("/api/login_confirm", {cid: cid}); } catch (e) {}
  poll();
}
async function setGroupMode(mode) {
  stateCache.ui.group_mode = mode;
  lastStateJson = "";
  render();
  try { await apiPost("/api/ui", {group_mode: mode}); } catch (e) {}
  poll();
}
async function onSortChange() {
  const val = document.getElementById("sortSelect").value;
  stateCache.ui.sort_mode = val;
  lastStateJson = "";
  render();
  try { await apiPost("/api/ui", {sort_mode: val}); } catch (e) {}
  poll();
}
async function quitPanel() {
  try { await apiPost("/api/quit", {}); } catch (e) {}
  document.body.innerHTML = "<div style='padding:80px 30px;text-align:center;color:#f4cf6d;font-size:18px'>后台服务已退出，可直接关闭本窗口</div>";
}
function updateNotifyBtn() {
  const btn = document.getElementById("btnNotify");
  if (!btn) return;
  const supported = ("Notification" in window);
  const on = supported && localStorage.getItem("dsd_low_notify_enabled") === "1" && Notification.permission === "granted";
  btn.textContent = on ? "🔔 低余量提醒：开" : "🔔 低余量提醒：关";
  btn.classList.toggle("active", on);
  btn.title = supported ? "开启后，面板打开期间通用流量 ≤5GB 或 ≤1GB 时弹出系统提醒（每张卡每档每天最多一次）" : "当前环境不支持系统通知";
}
async function toggleLowNotify() {
  if (!("Notification" in window)) {
    setNotice("当前浏览器环境不支持系统通知，暂时无法开启低余量提醒。");
    return;
  }
  let saved = "0";
  try { saved = localStorage.getItem("dsd_low_notify_enabled") || "0"; } catch (e) {}
  if (saved === "1" && Notification.permission === "granted") {
    try { localStorage.setItem("dsd_low_notify_enabled", "0"); } catch (e) {}
    updateNotifyBtn();
    setNotice("已关闭低余量提醒。");
    return;
  }
  let perm = Notification.permission;
  if (perm !== "granted") {
    try { perm = await Notification.requestPermission(); } catch (e) { perm = "denied"; }
  }
  if (perm !== "granted") {
    setNotice("未授予系统通知权限，低余量提醒未开启。可在 Edge 的网站权限里允许通知后重试。");
    updateNotifyBtn();
    return;
  }
  try { localStorage.setItem("dsd_low_notify_enabled", "1"); } catch (e) {}
  updateNotifyBtn();
  setNotice("已开启低余量提醒：面板打开期间，通用流量 ≤5GB 提醒一次，≤1GB 紧急提醒（每张卡每档每天最多一次）。");
  maybeNotifyLow();
}
function maybeNotifyLow() {
  if (!("Notification" in window) || Notification.permission !== "granted") return;
  let enabled = "0";
  try { enabled = localStorage.getItem("dsd_low_notify_enabled") || "0"; } catch (e) {}
  if (enabled !== "1") return;
  const now = new Date();
  const day = now.getFullYear() + "-" + String(now.getMonth() + 1).padStart(2, "0") + "-" + String(now.getDate()).padStart(2, "0");
  let sent = {};
  try { sent = JSON.parse(localStorage.getItem("dsd_low_notified") || "{}") || {}; } catch (e) { sent = {}; }
  let changed = false;
  for (const c of Object.values(stateCache.cards || {})) {
    const flow = c.flow_gb;
    if (flow === null || flow === undefined || isNaN(Number(flow))) continue;
    const f = Number(flow);
    let level = "", body = "";
    if (f <= 1) { level = "danger"; body = `通用流量只剩 ${f.toFixed(2)} GB，已接近用完！`; }
    else if (f <= 5) { level = "warn"; body = `通用流量还剩 ${f.toFixed(2)} GB，注意节省使用。`; }
    if (!level) continue;
    const key = day + "|" + c.id + "|" + level;
    if (sent[key]) continue;
    try {
      new Notification("多卡流量面板 · " + (c.label || ("卡" + c.id)), {body: body, tag: key});
      sent[key] = Date.now();
      changed = true;
    } catch (e) {}
  }
  if (changed) {
    const cutoff = Date.now() - 8 * 86400e3;
    for (const k of Object.keys(sent)) { if (Number(sent[k]) < cutoff) delete sent[k]; }
    try { localStorage.setItem("dsd_low_notified", JSON.stringify(sent)); } catch (e) {}
  }
}
function downloadHistory(fmt) {
  const a = document.createElement("a");
  a.href = "/api/history/export?format=" + encodeURIComponent(fmt);
  a.download = "";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setNotice("已开始下载全部历史样本（" + String(fmt).toUpperCase() + "）。");
}
function openDiagExport() {
  const html = `<div class="form">
    <div class="form-tip" style="min-height:0">诊断包用于把问题反馈给开发者，包含脱敏运行日志、配置与状态、抓包样本和失败诊断 JSON；<b>不包含</b>登录会话快照与浏览器资料。</div>
    <label style="flex-direction:row;align-items:flex-start;gap:8px;cursor:pointer">
      <input type="checkbox" id="diagIncludeShots" style="width:auto;margin-top:3px">
      <span>同时包含失败页面截图（可选）<br>
        <span style="font-size:11px;color:#ffd28a;line-height:1.5">⚠ 截图来自运营商官网页面，可能露出手机号、姓名、余额等账户信息。默认不打包，确认需要排查页面问题再勾选。</span>
      </span>
    </label>
    <div class="form-actions">
      <button class="primary" id="btnDiagGo" onclick="exportDiagnostics()">生成并下载诊断包</button>
      <button onclick="closeModal()">取消</button>
    </div>
  </div>`;
  openModal("导出诊断包", html);
}
async function exportDiagnostics() {
  const chk = document.getElementById("diagIncludeShots");
  const includeShots = !!(chk && chk.checked);
  const btn = document.getElementById("btnDiagGo");
  if (btn) { btn.disabled = true; btn.textContent = "正在打包…"; }
  setNotice(includeShots ? "正在打包诊断包（包含页面截图）…" : "正在打包诊断包（已自动排除页面截图）…");
  try {
    const res = await apiPost("/api/export_diagnostics", {include_screenshots: includeShots});
    if (!res || !res.ok) {
      setNotice((res && res.msg) || "导出诊断包失败");
      if (btn) { btn.disabled = false; btn.textContent = "生成并下载诊断包"; }
      return;
    }
    closeModal();
    setNotice("诊断包已生成：" + res.path + (includeShots ? "（含页面截图）" : "（已排除页面截图）") + "（已自动开始下载）");
    try {
      const a = document.createElement("a");
      a.href = "/api/diagnostics/download?name=" + encodeURIComponent(res.name);
      a.download = res.name;
      document.body.appendChild(a);
      a.click();
      a.remove();
    } catch (e) {}
  } catch (e) {
    setNotice("导出诊断包失败：" + e);
    if (btn) { btn.disabled = false; btn.textContent = "生成并下载诊断包"; }
  }
}

/* ---------------- 用量趋势 / 可撑天数看板（第四迭代） ---------------- */
function levelInfo(level) {
  if (level === "danger") return {cls: "lv-danger", text: "⚠ 即将用完"};
  if (level === "warn") return {cls: "lv-warn", text: "⚠ 余量偏低"};
  if (level === "ok") return {cls: "lv-ok", text: "充足"};
  return {cls: "lv-na", text: "数据不足"};
}
function fmtDays(v) {
  if (v === null || v === undefined || isNaN(Number(v))) return "—";
  if (Number(v) >= 100) return "> 100 天";
  return Number(v).toFixed(1) + " 天";
}
function trendChart(points) {
  const W = 560, H = 200, pl = 46, pr = 14, pt = 22, pb = 26;
  const pts = points.map(p => ({ t: new Date(String(p[0]).replace(" ", "T")).getTime(), f: Number(p[1]) }))
    .filter(p => !isNaN(p.t) && !isNaN(p.f));
  if (!pts.length) return "";
  let minX = Math.min(...pts.map(p => p.t)), maxX = Math.max(...pts.map(p => p.t));
  if (maxX === minX) { minX -= 3600e3; maxX += 3600e3; }
  let minY = Math.min(...pts.map(p => p.f)), maxY = Math.max(...pts.map(p => p.f));
  if (maxY - minY < 1) { maxY += 1; minY = Math.max(0, minY - 1); }
  const padY = (maxY - minY) * 0.12;
  minY = Math.max(0, minY - padY); maxY += padY;
  const X = t => pl + (t - minX) / (maxX - minX) * (W - pl - pr);
  const Y = f => pt + (1 - (f - minY) / (maxY - minY)) * (H - pt - pb);
  let g = "";
  for (let i = 0; i <= 4; i++) {
    const v = minY + (maxY - minY) * i / 4, y = Y(v);
    g += `<line x1="${pl}" y1="${y.toFixed(1)}" x2="${W - pr}" y2="${y.toFixed(1)}" stroke="rgba(244,207,109,.10)" stroke-width="1"/>`;
    g += `<text x="${pl - 6}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" fill="#9b8c6c" font-size="10">${v.toFixed(1)}</text>`;
  }
  for (let i = 0; i <= 3; i++) {
    const t = minX + (maxX - minX) * i / 3, x = X(t), d = new Date(t);
    const p2 = n => String(n).padStart(2, "0");
    const lab = p2(d.getMonth() + 1) + "-" + p2(d.getDate());
    const lab2 = lab + " " + p2(d.getHours()) + ":" + p2(d.getMinutes());
    let anchor = i === 0 ? "start" : (i === 3 ? "end" : "middle");
    if (maxX - minX > 20 * 86400e3) anchor = i === 0 ? "start" : (i === 3 ? "end" : "middle");
    g += `<text x="${x.toFixed(1)}" y="${H - 8}" text-anchor="${anchor}" fill="#9b8c6c" font-size="10">${(maxX - minX) <= 2 * 86400e3 ? lab2 : lab}</text>`;
  }
  const line = pts.map(p => `${X(p.t).toFixed(1)},${Y(p.f).toFixed(1)}`).join(" ");
  const area = `${X(pts[0].t).toFixed(1)},${Y(minY).toFixed(1)} ` + line + ` ${X(pts[pts.length - 1].t).toFixed(1)},${Y(minY).toFixed(1)}`;
  let dots = "";
  if (pts.length <= 120) dots = pts.map(p => `<circle cx="${X(p.t).toFixed(1)}" cy="${Y(p.f).toFixed(1)}" r="2.6" fill="#1b1812" stroke="#f4cf6d" stroke-width="1.5"/>`).join("");
  const last = pts[pts.length - 1];
  const lx = W - pr;
  const ly = pt - 10;
  return `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block;user-select:none">
    <defs><linearGradient id="trendFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="rgba(244,207,109,.30)"/><stop offset="100%" stop-color="rgba(244,207,109,.02)"/></linearGradient></defs>
    ${g}
    <polygon points="${area}" fill="url(#trendFill)"/>
    <polyline points="${line}" fill="none" stroke="#f4cf6d" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>
    ${dots}
    <text x="${lx}" y="${ly}" text-anchor="end" fill="#f7d67d" font-size="11" font-weight="700">最新 ${last.f.toFixed(2)} GB</text>
    <text x="${pl}" y="${pt - 10}" fill="#9b8c6c" font-size="9.5">通用流量剩余 (GB)</text>
  </svg>`;
}

async function openTrend(cid, days) {
  days = days || 7;
  modalCtx = {trendCid: cid, trendDays: days};
  openModal("用量趋势", `<div style="padding:18px;color:#c9b88e;font-size:12.5px">正在读取历史记录…</div>`, false);
  let d;
  try {
    d = await apiGet(`/api/trends?cid=${encodeURIComponent(cid)}&days=${days}`);
  } catch (e) {
    document.getElementById("modalBody").innerHTML = `<div style="padding:14px;color:#f29b88">读取失败：${esc(e)}</div>`;
    return;
  }
  modalCtx = {trendCid: cid, trendDays: days};
  if (!d || !d.ok) {
    document.getElementById("modalBody").innerHTML = `<div style="padding:14px;color:#f29b88">${esc((d && d.msg) || "读取失败")}</div>`;
    return;
  }
  const c = cardOf(cid);
  document.getElementById("modalTitle").textContent = `${c.label || ('卡' + cid)} · 用量趋势`;
  const li = levelInfo(d.level);
  const pts = d.points || [];
  let html = `<div class="trend-tabs">` +
    [7, 30, 90].map(n => `<button class="mini ${n === days ? 'active' : ''}" onclick="openTrend('${esc(cid)}', ${n})">近 ${n} 天</button>`).join("") +
    `<span class="trend-now ${li.cls}" style="margin-left:auto">${li.text}</span></div>`;
  html += `<div class="trend-stats">
    <div class="ts-box"><div class="ts-k">当前通用剩余</div><div class="ts-v">${fmtGb(d.current_flow_gb)}<span> GB</span></div></div>
    <div class="ts-box"><div class="ts-k">近 ${days} 天日均消耗</div><div class="ts-v">${(d.daily_avg_gb === null || d.daily_avg_gb === undefined) ? '—' : Number(d.daily_avg_gb).toFixed(2)}<span> GB/天</span></div></div>
    <div class="ts-box"><div class="ts-k">预计可撑</div><div class="ts-v ${li.cls}">${fmtDays(d.days_left)}</div></div>
    <div class="ts-box"><div class="ts-k">预计用完日期</div><div class="ts-v">${esc(d.runout_date || '—')}</div></div>
  </div>`;
  if (pts.length >= 2) html += `<div class="trend-chart">${trendChart(pts)}</div>`;
  else html += `<div class="trend-empty">历史样本还不够画趋势图（当前已记录 ${pts.length} 条有效样本）。每次「刷新」成功后会自动记一条，之后可以看到曲线。</div>`;
  html += `<div class="trend-note">${esc(d.note || '')}${d.samples_n ? `（窗口内样本 ${d.samples_n} 条 / 跨度 ${Number(d.span_days || 0).toFixed(1)} 天）` : ''}<br>口径：只累计通用流量剩余的下降量，充值/套餐重置造成的上升忽略；每次成功刷新自动入库一条，2 分钟内相同数据自动去重；历史保留 180 天。</div>`;
  if (pts.length) {
    html += `<table style="margin-top:8px"><tr><th>时间</th><th>通用剩余 (GB)</th><th>较上次</th></tr>`;
    const recent = pts.slice(-8).reverse();
    for (let i = 0; i < recent.length; i++) {
      const p = recent[i];
      const idx = pts.length - 1 - i;
      let diff = "—";
      if (idx > 0) {
        const v = Number(p[1]) - Number(pts[idx - 1][1]);
        diff = (v > 0 ? "+" : "") + v.toFixed(2);
      }
      html += `<tr><td>${esc(String(p[0]).slice(5, 16))}</td><td><b>${Number(p[1]).toFixed(2)}</b></td><td>${diff}</td></tr>`;
    }
    html += `</table>`;
  }
  document.getElementById("modalBody").innerHTML = html;
}

async function openBoard(days) {
  days = days || 7;
  modalCtx = {boardDays: days};
  openModal("用量看板 · 可撑天数", `<div style="padding:18px;color:#c9b88e;font-size:12.5px">正在汇总各卡历史记录…</div>`, true);
  let d;
  try {
    d = await apiGet(`/api/trends?days=${days}`);
  } catch (e) {
    document.getElementById("modalBody").innerHTML = `<div style="padding:14px;color:#f29b88">读取失败：${esc(e)}</div>`;
    return;
  }
  modalCtx = {boardDays: days};
  if (!d || !d.ok) {
    document.getElementById("modalBody").innerHTML = `<div style="padding:14px;color:#f29b88">${esc((d && d.msg) || "读取失败")}</div>`;
    return;
  }
  let html = `<div class="trend-tabs">` +
    [7, 30, 90].map(n => `<button class="mini ${n === days ? 'active' : ''}" onclick="openBoard(${n})">近 ${n} 天</button>`).join("") +
    `<button class="mini" onclick="downloadHistory('csv')" title="导出全部历史样本为 CSV（可用 Excel 打开）">导出 CSV</button>` +
    `<button class="mini" onclick="downloadHistory('json')" title="导出全部历史样本为 JSON 备份">导出 JSON</button>` +
    `<span style="margin-left:auto;font-size:11px;color:#9b8c6c">生成于 ${esc(d.generated_at || '')}</span></div>`;
  const rows = d.cards || [];
  if (!rows.length) {
    html += `<div class="trend-empty">还没有卡片。先点右上角「＋ 添加卡」，登录成功后刷新几次就会开始记录历史。</div>`;
  } else {
    html += `<table><tr><th>卡片</th><th>当前通用剩余</th><th>近 ${days} 天日均</th><th>预计可撑</th><th>预计用完</th><th>提示</th></tr>`;
    for (const r of rows) {
      const p = providerOf(r.carrier);
      const li = levelInfo(r.level);
      html += `<tr>
        <td><span class="badge ${esc(p.id)}" style="font-size:9.5px">${esc(p.short)}</span> ${esc(r.label)}${p.experimental ? ' <span class="exp-tag">实验性</span>' : ''}</td>
        <td><b>${fmtGb(r.flow_gb)}</b> GB</td>
        <td>${(r.daily_avg_gb === null || r.daily_avg_gb === undefined) ? '—' : Number(r.daily_avg_gb).toFixed(2) + ' GB/天'}</td>
        <td class="${li.cls}"><b>${fmtDays(r.days_left)}</b></td>
        <td>${esc(r.runout_date || '—')}</td>
        <td><span class="trend-now ${li.cls}" style="margin:0">${li.text}</span> <button class="mini" style="margin-left:4px" onclick="openTrend('${esc(r.cid)}', ${days})">趋势</button></td>
      </tr>`;
    }
    html += `</table>`;
  }
  html += `<div class="trend-note">可撑天数 = 当前通用剩余 ÷ 近 ${days} 天日均消耗；近 ${days} 天数据不足（少于 2 次刷新、跨度不足 6 小时或没有观察到下降）时显示「—」。每次刷新成功自动记录，平时多刷新几次估算会更准。</div>`;
  document.getElementById("modalBody").innerHTML = html;
}

/* ---------------- 弹窗 ---------------- */
function openModal(title, html, wide) {
  const m = document.querySelector(".modal");
  if (m) m.classList.toggle("wide", !!wide);
  document.getElementById("modalTitle").textContent = title;
  document.getElementById("modalBody").innerHTML = html;
  document.getElementById("modalMask").classList.add("show");
}
function closeModal() {
  document.getElementById("modalMask").classList.remove("show");
  const m = document.querySelector(".modal");
  if (m) m.classList.remove("wide");
  modalCtx = {};
}

function groupDatalistHtml() {
  return `<datalist id="groupList">${(stateCache.ui.groups || []).map(g => `<option value="${esc(g)}"></option>`).join("")}</datalist>`;
}
function carrierOptionsHtml(selectedId) {
  return (stateCache.providers || []).map(p =>
    `<option value="${esc(p.id)}" ${p.id === selectedId ? "selected" : ""}>${esc(p.name)}${p.experimental ? "（实验性适配）" : ""}</option>`
  ).join("");
}

function showDetail(cid) {
  const c = cardOf(cid);
  const p = providerOf(c.carrier);
  document.getElementById("modalTitle").textContent = `${c.label || ('卡' + cid)}（${c.number || ''}）· ${p.name}`;
  const pkgs = c.packages || [];
  let html = "";
  if (p.experimental) {
    html += `<div style="margin-bottom:8px;font-size:11.5px;color:#ffd28a;line-height:1.5">⚠️ ${esc(p.name)} 目前为实验性适配：登录入口/会话免登已接入，余量字段尚未用真实账号校准，数字请以官方网厅为准。</div>`;
  }
  html += `<div style="font-size:12px;color:#cfc2a4;margin-bottom:8px">通用流量剩余 <b style="color:#f1d691">${fmtGb(c.flow_gb)} GB</b> · 通用总量 ${fmtGb(c.total_gb)} GB · 剩余通话 ${(c.voice_min === null || c.voice_min === undefined) ? '--' : c.voice_min + ' 分钟'} · 话费余额 ${(c.balance === null || c.balance === undefined) ? '--' : fmtNum2(c.balance) + ' 元'}</div>`;
  if (pkgs.length) {
    html += `<table><tr><th>类型</th><th>流量包名称</th><th>剩余 / 总量</th><th>到期时间</th></tr>`;
    const sorted = [...pkgs].sort((a, b) => (b.remain_gb > 0) - (a.remain_gb > 0) || a.is_dir - b.is_dir);
    for (const k of sorted) {
      const tag = k.remain_gb === 0 ? '<span class="tag zero">已用完</span>' : (k.is_dir ? '<span class="tag d">定向</span>' : '<span class="tag g">通用</span>');
      html += `<tr><td>${tag}</td><td>${esc(k.name)}</td><td><b>${k.remain_gb}</b> / ${k.total_gb} GB</td><td>${esc(k.expire || '--')}</td></tr>`;
    }
    html += `</table>`;
  } else {
    html += `<div style="font-size:12px;color:#9b8c6c">该卡暂无流量包明细数据${p.experimental ? '（实验性适配待校准）' : ''}。</div>`;
  }
  html += `<div style="margin-top:10px;font-size:12px;color:#c9b88e">已自动剔除已过期失效的流量包。定向流量仅限指定 App 使用，不会混入上方“通用流量剩余”。</div>`;
  openModal(document.getElementById("modalTitle").textContent, html);
}

function openAdd() {
  const providers = stateCache.providers || [];
  const defCarrier = providers.length ? providers[0].id : "telecom_gd";
  const tip = providers.length ? (providers[0].login_tip || "") : "";
  const html = `
    <div class="form">
      <label>运营商<select id="f_carrier" onchange="onAddCarrierChange()">${carrierOptionsHtml(defCarrier)}</select></label>
      <label>备注名<input id="f_label" maxlength="30" placeholder="如：常用卡 / 热点卡 / 家人卡"></label>
      <label>手机号<input id="f_number" maxlength="11" inputmode="numeric" placeholder="11 位手机号"></label>
      <label>所属分类<input id="f_group" list="groupList" maxlength="20" placeholder="留空 = 未分类，也可输入新分类名">${groupDatalistHtml()}</label>
      <div class="form-tip" id="f_tip">${esc(tip)}</div>
      <div class="form-actions">
        <button class="primary" onclick="submitAdd()">添加</button>
        <button onclick="closeModal()">取消</button>
      </div>
    </div>`;
  openModal("添加卡", html);
  document.getElementById("f_label").focus();
}
function onAddCarrierChange() {
  const p = providerOf(document.getElementById("f_carrier").value);
  const tipEl = document.getElementById("f_tip");
  tipEl.className = "form-tip";
  tipEl.textContent = (p.login_tip || "") + (p.experimental ? "（该运营商为实验性适配，绑定后数字需核对）" : "");
}
async function submitAdd() {
  const tipEl = document.getElementById("f_tip");
  const number = (document.getElementById("f_number").value || "").replace(/\D/g, "");
  const label = (document.getElementById("f_label").value || "").trim();
  const carrier = document.getElementById("f_carrier").value;
  const group = (document.getElementById("f_group").value || "").trim();
  if (!/^1[3-9]\d{9}$/.test(number)) {
    tipEl.className = "form-tip err-tip"; tipEl.textContent = "请输入正确的 11 位手机号。"; return;
  }
  try {
    const res = await apiPost("/api/card/add", {label: label, number: number, carrier: carrier, group: group});
    if (!res.ok) { tipEl.className = "form-tip err-tip"; tipEl.textContent = res.msg || "添加失败"; return; }
    const cid = res.cid || "";
    closeModal();
    lastStateJson = "";
    poll();
    if (cid) {
      const p = providerOf(carrier);
      const showLabel = label || ("卡" + cid);
      openModal("卡片已添加 · 下一步登录", `
        <div class="form">
          <div class="form-tip" style="min-height:0">卡片「${esc(showLabel)}」已创建。现在只需完成一次运营商官网登录，登录态会保存在本机，以后刷新自动复用、不用再验证码。</div>
          <div class="form-tip" style="min-height:0;color:#ffd28a">${esc(p.login_tip || "在弹出的 Edge 窗口按官网提示登录，登录后停留在余量页面片刻，面板会自动抓取并保存会话。")}${p.experimental ? "（该运营商为实验性适配，绑定后数字请以官方网厅为准）" : ""}</div>
          <div class="form-actions">
            <button class="primary" onclick="startFirstLogin('${cid}')">立即登录绑定</button>
            <button onclick="closeModal();poll()">稍后再登录</button>
          </div>
        </div>`);
      setNotice("卡片已添加，下一步：在弹出的窗口完成运营商官网登录。");
    } else {
      setNotice("已添加卡片，请点卡片上的「登录 / 重登」完成首次绑定。");
    }
  } catch (e) { tipEl.className = "form-tip err-tip"; tipEl.textContent = "请求失败，请重试。"; }
}
function startFirstLogin(cid) {
  closeModal();
  doAction("login", cid);
}

function openEdit(cid) {
  const c = cardOf(cid);
  const html = `
    <div class="form">
      <label>运营商<select id="e_carrier">${carrierOptionsHtml(c.carrier)}</select></label>
      <label>备注名<input id="e_label" maxlength="30" value="${esc(c.label || '')}"></label>
      <label>手机号<input id="e_number" maxlength="11" inputmode="numeric" value="${esc(c.number || '')}"></label>
      <label>所属分类<input id="e_group" list="groupList" maxlength="20" value="${esc(c.group || '')}" placeholder="留空 = 未分类">${groupDatalistHtml()}</label>
      <div class="form-tip" id="e_tip">修改运营商或手机号后，需要重新点「登录 / 重登」绑定。</div>
      <div class="form-actions">
        <button class="primary" onclick="submitEdit('${cid}')">保存修改</button>
        <button onclick="closeModal()">取消</button>
        <span class="spacer"></span>
        <button class="danger" id="btnDeleteCard" onclick="askDeleteCard('${cid}')">删除卡片</button>
      </div>
    </div>`;
  openModal("编辑卡片", html);
  modalCtx.deleteArmed = false;
}
async function submitEdit(cid) {
  const tipEl = document.getElementById("e_tip");
  const number = (document.getElementById("e_number").value || "").replace(/\D/g, "");
  const label = (document.getElementById("e_label").value || "").trim();
  const carrier = document.getElementById("e_carrier").value;
  const group = (document.getElementById("e_group").value || "").trim();
  if (!/^1[3-9]\d{9}$/.test(number)) {
    tipEl.className = "form-tip err-tip"; tipEl.textContent = "请输入正确的 11 位手机号。"; return;
  }
  try {
    const res = await apiPost("/api/card/update", {cid: cid, label: label, number: number, carrier: carrier, group: group});
    if (!res.ok) { tipEl.className = "form-tip err-tip"; tipEl.textContent = res.msg || "保存失败"; return; }
    closeModal();
    lastStateJson = "";
    if (res.msg) setNotice(res.msg);
    poll();
  } catch (e) { tipEl.className = "form-tip err-tip"; tipEl.textContent = "请求失败，请重试。"; }
}
async function askDeleteCard(cid) {
  const btn = document.getElementById("btnDeleteCard");
  if (!modalCtx.deleteArmed) {
    modalCtx.deleteArmed = true;
    btn.textContent = "再点一次确认删除";
    return;
  }
  btn.disabled = true;
  try {
    const res = await apiPost("/api/card/delete", {cid: cid, delete_profile: true});
    if (!res.ok) { document.getElementById("e_tip").textContent = res.msg || "删除失败"; btn.disabled = false; return; }
    closeModal();
    lastStateJson = "";
    setNotice("卡片已删除，本地会话快照与浏览器配置已清理。");
    poll();
  } catch (e) { btn.disabled = false; }
}

/* ---------------- 分类管理 ---------------- */
function onGroupBtn(btn) {
  const act = btn.dataset.act, name = btn.dataset.name;
  if (act === "rename") renameGroup(name);
  else if (act === "delete") deleteGroup(name);
}
function addGroup() {
  const html = `
    <div class="form">
      <label>新分类名称<input id="g_name" maxlength="20" placeholder="如：常用 / 备用 / 家人 / 工作"></label>
      <div class="form-tip" id="g_tip">分类用于「自定义分类」展示方式，可在卡片「编辑」里给卡片指定分类，也可直接把卡片拖进分类。</div>
      <div class="form-actions"><button class="primary" onclick="submitGroup('create')">创建</button><button onclick="closeModal()">取消</button></div>
    </div>`;
  openModal("新建分类", html);
  document.getElementById("g_name").focus();
}
function renameGroup(name) {
  const html = `
    <div class="form">
      <label>把「${esc(name)}」重命名为<input id="g_name" maxlength="20" value="${esc(name)}"></label>
      <div class="form-tip" id="g_tip"></div>
      <div class="form-actions"><button class="primary" onclick="submitGroup('rename', '${esc(name)}')">保存</button><button onclick="closeModal()">取消</button></div>
    </div>`;
  openModal("重命名分类", html);
  document.getElementById("g_name").focus();
}
function deleteGroup(name) {
  const html = `
    <div class="form">
      <div class="form-tip" style="color:#e3cf9c">确定删除分类「${esc(name)}」吗？该分类下的卡片不会被删除，会移到「未分类」。</div>
      <div class="form-actions"><button class="danger" onclick="submitGroup('delete', '${esc(name)}')">确认删除分类</button><button onclick="closeModal()">取消</button></div>
    </div>`;
  openModal("删除分类", html);
}
async function submitGroup(action, name) {
  const input = document.getElementById("g_name");
  const newName = input ? input.value.trim() : "";
  const tipEl = document.getElementById("g_tip");
  if (action !== "delete" && !newName) { tipEl.className = "form-tip err-tip"; tipEl.textContent = "请输入分类名称。"; return; }
  try {
    const body = action === "rename" ? {action: action, name: name, new_name: newName} : (action === "delete" ? {action: action, name: name} : {action: action, name: newName});
    const res = await apiPost("/api/groups", body);
    if (!res.ok) { if (tipEl) { tipEl.className = "form-tip err-tip"; tipEl.textContent = res.msg || "操作失败"; } return; }
    closeModal();
    lastStateJson = "";
    poll();
  } catch (e) { if (tipEl) { tipEl.className = "form-tip err-tip"; tipEl.textContent = "请求失败，请重试。"; } }
}
</script>
</body>
</html>
"""


NUMBER_RE = re.compile(r"^1[3-9]\d{9}$")


def _clean_number(raw) -> str:
    return re.sub(r"\D", "", str(raw or ""))


class AppServer:
    def __init__(self):
        self.engine = BrowserEngine()
        self.last_seen = time.time()
        self.start_time = time.time()
        self.httpd = None
        self.port = None
        self._st_lock = threading.Lock()
        self._cfg_lock = threading.Lock()
        try:
            history_init_db()   # 【第四迭代】确保 data/history.db 存在
        except Exception as e:
            log(f"初始化历史数据库失败: {e}")
        self._prepare_initial_state()

    # ---------- 启动整理 ----------

    def _prepare_initial_state(self):
        with self._cfg_lock:
            cfg = load_config()
            try:
                save_config(cfg)  # 把旧版配置落盘为 v2（迁移不改号码、不删快照）
            except Exception as e:
                log(f"配置迁移保存失败: {e}")
        st = load_state()
        changed = False
        for cid in list(st.keys()):
            if cid not in cfg["cards"]:
                st.pop(cid, None)
                changed = True
        for cid, cc in (cfg.get("cards") or {}).items():
            sample_p = DATA_DIR / f"sample_json_card{cid}.json"
            need = (cid not in st) or st[cid].get("voice_min") is None or st[cid].get("flow_gb") is None
            if sample_p.exists() and need:
                try:
                    with open(sample_p, "r", encoding="utf-8") as f:
                        bag = json.load(f)
                    provider = get_provider(cc.get("carrier"))
                    res = provider.parse(bag, cc.get("number", ""))
                    if res and not res.get("wrong_number") and res.get("flow_gb") is not None:
                        cur = st.get(cid, {})
                        cur.update({
                            "flow_gb": res["flow_gb"], "total_gb": res.get("total_gb"), "used_gb": res.get("used_gb"),
                            "dir_flow_gb": res.get("dir_flow_gb"), "dir_total_gb": res.get("dir_total_gb"),
                            "voice_min": res.get("voice_min"), "packages": res.get("packages", []),
                            "carrier": provider.id, "verified": not provider.experimental,
                        })
                        if cur.get("balance") is None and res.get("balance") is not None:
                            cur["balance"] = res.get("balance")
                        st[cid] = cur
                        changed = True
                except Exception:
                    pass
        if changed:
            save_state(st)

    # ---------- 状态输出 ----------

    def build_state_json(self):
        with self._st_lock:
            cfg = load_config()
            st = load_state()
            cards_out = {}
            for cid, cc in (cfg.get("cards") or {}).items():
                if not isinstance(cc, dict):
                    continue
                provider = get_provider(cc.get("carrier"))
                sc = st.get(cid, {}) or {}
                cards_out[cid] = {
                    "id": cid,
                    "label": cc.get("label", cid),
                    "number": cc.get("number", ""),
                    "carrier": provider.id,
                    "carrier_name": provider.name,
                    "carrier_short": provider.short,
                    "carrier_experimental": provider.experimental,
                    "group": cc.get("group", "") or "",
                    "order": cc.get("order", 0),
                    "flow_gb": sc.get("flow_gb"),
                    "used_gb": sc.get("used_gb"),
                    "total_gb": sc.get("total_gb"),
                    "dir_flow_gb": sc.get("dir_flow_gb"),
                    "dir_total_gb": sc.get("dir_total_gb"),
                    "voice_min": sc.get("voice_min"),
                    "balance": sc.get("balance"),
                    "packages": sc.get("packages", []),
                    "updated_at": sc.get("updated_at"),
                    "status": sc.get("status", "未绑定"),
                    "error": sc.get("error"),
                    "stale": bool(sc.get("stale")) if sc.get("stale") is not None else bool(sc.get("error") and sc.get("flow_gb") is not None),
                    "last_error_at": sc.get("last_error_at"),
                }
            ui = cfg.get("ui", {}) or {}
            return {
                "cards": cards_out,
                "busy": {cid: self.engine.busy.get(cid) for cid in cards_out},
                "busy_since": {cid: self.engine.busy_since.get(cid) for cid in cards_out if self.engine.busy.get(cid)},
                "batch": dict(self.engine.batch) if self.engine.batch else None,
                "notice": self.engine.last_notice,
                "ui": {
                    "group_mode": ui.get("group_mode", "custom"),
                    "sort_mode": ui.get("sort_mode", "manual"),
                    "groups": ui.get("groups", []),
                },
                "providers": list_providers(),
            }

    # ---------- 卡片增删改 ----------

    def add_card(self, body: dict):
        number = _clean_number(body.get("number"))
        if not NUMBER_RE.match(number):
            return {"ok": False, "msg": "手机号需为 11 位大陆手机号（1 开头）。"}
        carrier = str(body.get("carrier") or "")
        if carrier not in provider_ids():
            return {"ok": False, "msg": "不支持的运营商。"}
        provider = get_provider(carrier)
        label = str(body.get("label") or "").strip()[:30]
        group = str(body.get("group") or "").strip()[:20]
        with self._cfg_lock:
            cfg = load_config()
            for cid, cc in cfg["cards"].items():
                if str(cc.get("number", "")) == number:
                    return {"ok": False, "msg": f"该手机号已存在（{cc.get('label', '卡' + cid)}）。"}
            cid = next_card_id(cfg)
            if not label:
                label = f"卡{cid}"
            orders = [cc.get("order", 0) for cc in cfg["cards"].values() if isinstance(cc, dict)]
            order = (max(orders) if orders else 0) + 10
            cfg["cards"][cid] = {
                "label": label,
                "number": number,
                "carrier": carrier,
                "group": group,
                "order": order,
                "query_url": provider.query_url,
                "profile_dir": f"data/profile_card{cid}",
            }
            if group:
                ui = cfg.setdefault("ui", {})
                groups = ui.setdefault("groups", [])
                if group not in groups:
                    groups.append(group)
            save_config(cfg)
        log(f"新增卡片 {cid}（{provider.name}，尾号 {number[-4:]}）")
        return {"ok": True, "cid": cid}

    def update_card(self, body: dict):
        cid = str(body.get("cid") or "")
        with self._cfg_lock:
            cfg = load_config()
            card = cfg["cards"].get(cid)
            if not card:
                return {"ok": False, "msg": "卡片不存在。"}
            number = _clean_number(body.get("number"))
            if not NUMBER_RE.match(number):
                return {"ok": False, "msg": "手机号需为 11 位大陆手机号（1 开头）。"}
            for other_cid, cc in cfg["cards"].items():
                if other_cid != cid and str(cc.get("number", "")) == number:
                    return {"ok": False, "msg": f"该手机号已被 {cc.get('label', '卡' + other_cid)} 使用。"}
            carrier = str(body.get("carrier") or card.get("carrier") or "")
            if carrier not in provider_ids():
                return {"ok": False, "msg": "不支持的运营商。"}
            provider = get_provider(carrier)
            label = str(body.get("label") or "").strip()[:30] or card.get("label", f"卡{cid}")
            group = str(body.get("group") or "").strip()[:20]

            old_number = str(card.get("number", ""))
            old_carrier = card.get("carrier", "")
            identity_changed = (number != old_number) or (carrier != old_carrier)

            card["label"] = label
            card["number"] = number
            card["group"] = group
            if group:
                ui = cfg.setdefault("ui", {})
                groups = ui.setdefault("groups", [])
                if group not in groups:
                    groups.append(group)
            if carrier != old_carrier:
                card["carrier"] = carrier
                card["query_url"] = provider.query_url
                # 换运营商：换独立 profile 目录，避免旧运营商 Cookie 混用
                card["profile_dir"] = f"data/profile_card{cid}_{carrier}"
            save_config(cfg)

            msg = ""
            if identity_changed:
                # 号码或运营商变了：旧会话/旧数据立即作废，必须重新登录
                try:
                    snapshot_path(cid).unlink(missing_ok=True)
                except Exception:
                    pass
                try:
                    (DATA_DIR / f"sample_json_card{cid}.json").unlink(missing_ok=True)
                except Exception:
                    pass
                st = load_state()
                if cid in st:
                    st.pop(cid, None)
                    save_state(st)
                msg = "已保存；运营商或手机号已变更，旧会话已清除，请重新点「登录 / 重登」。"
            log(f"更新卡片 {cid}: label={label} carrier={carrier} group={group!r} identity_changed={identity_changed}")
        return {"ok": True, "msg": msg}

    def delete_card(self, body: dict):
        cid = str(body.get("cid") or "")
        delete_profile = bool(body.get("delete_profile", True))
        with self._cfg_lock:
            cfg = load_config()
            card = cfg["cards"].pop(cid, None)
            if not card:
                return {"ok": False, "msg": "卡片不存在。"}
            save_config(cfg)
            st = load_state()
            if cid in st:
                st.pop(cid, None)
                save_state(st)
            for p in (snapshot_path(cid), DATA_DIR / f"sample_json_card{cid}.json"):
                try:
                    p.unlink(missing_ok=True)
                except Exception:
                    pass
            profile_dir = card.get("profile_dir") or ""
        log(f"删除卡片 {cid}")
        if delete_profile and profile_dir:
            def _rm():
                try:
                    target = (BASE_DIR / profile_dir).resolve()
                    if str(target).lower().startswith(str(BASE_DIR.resolve()).lower()) and target.exists():
                        shutil.rmtree(target, ignore_errors=True)
                        log(f"已清理卡片 {cid} 的浏览器配置目录")
                except Exception:
                    pass
            threading.Thread(target=_rm, daemon=True).start()
        return {"ok": True}

    # ---------- 排序 / 分类 / UI 偏好 ----------

    def save_order(self, body: dict):
        groups = body.get("groups")
        mode = str(body.get("group_mode") or "custom")
        if not isinstance(groups, list):
            return {"ok": False, "msg": "参数错误"}
        counter = 0
        with self._cfg_lock:
            cfg = load_config()
            cards = cfg["cards"]
            seen = set()
            for g in groups:
                if not isinstance(g, dict):
                    continue
                gname = str(g.get("name") or "").strip()[:20]
                if gname == "未分类":
                    gname = ""
                cids = g.get("cids") or []
                if mode == "custom" and gname:
                    ui = cfg.setdefault("ui", {})
                    glist = ui.setdefault("groups", [])
                    if gname not in glist:
                        glist.append(gname)
                for cid in cids:
                    cid = str(cid)
                    if cid in cards and cid not in seen:
                        seen.add(cid)
                        counter += 1
                        cards[cid]["order"] = counter * 10
                        if mode == "custom":
                            cards[cid]["group"] = gname
            # 未出现在 payload 中的卡保留原顺序（排到最后）
            for cid, cc in cards.items():
                if cid not in seen:
                    counter += 1
                    cc["order"] = counter * 10
            ui = cfg.setdefault("ui", {})
            ui["sort_mode"] = "manual"
            save_config(cfg)
        return {"ok": True}

    def set_ui(self, body: dict):
        with self._cfg_lock:
            cfg = load_config()
            ui = cfg.setdefault("ui", {})
            if body.get("group_mode") in GROUP_MODES:
                ui["group_mode"] = body["group_mode"]
            if body.get("sort_mode") in SORT_MODES:
                ui["sort_mode"] = body["sort_mode"]
            save_config(cfg)
        return {"ok": True}

    def manage_group(self, body: dict):
        action = str(body.get("action") or "")
        name = str(body.get("name") or "").strip()[:20]
        with self._cfg_lock:
            cfg = load_config()
            ui = cfg.setdefault("ui", {})
            groups = ui.setdefault("groups", [])
            if action == "create":
                if not name:
                    return {"ok": False, "msg": "分类名不能为空。"}
                if name == "未分类":
                    return {"ok": False, "msg": "「未分类」为系统保留名称。"}
                if name in groups:
                    return {"ok": False, "msg": "分类已存在。"}
                groups.append(name)
                save_config(cfg)
                return {"ok": True}
            if action == "rename":
                new_name = str(body.get("new_name") or "").strip()[:20]
                if name not in groups:
                    return {"ok": False, "msg": "分类不存在。"}
                if not new_name:
                    return {"ok": False, "msg": "新分类名不能为空。"}
                if new_name == "未分类":
                    return {"ok": False, "msg": "「未分类」为系统保留名称。"}
                if new_name != name and new_name in groups:
                    return {"ok": False, "msg": "新分类名已存在。"}
                groups[groups.index(name)] = new_name
                for cc in cfg["cards"].values():
                    if isinstance(cc, dict) and cc.get("group") == name:
                        cc["group"] = new_name
                save_config(cfg)
                return {"ok": True}
            if action == "delete":
                if name not in groups:
                    return {"ok": False, "msg": "分类不存在。"}
                groups.remove(name)
                for cc in cfg["cards"].values():
                    if isinstance(cc, dict) and cc.get("group") == name:
                        cc["group"] = ""
                save_config(cfg)
                return {"ok": True}
        return {"ok": False, "msg": "未知操作。"}

    # ---------- 用量趋势 / 可撑天数看板（第四迭代新增） ----------

    def trend_card(self, cid: str, days: int):
        cfg = load_config()
        card = cfg["cards"].get(cid)
        if not card:
            return {"ok": False, "msg": "卡片不存在"}
        st = (load_state().get(cid) or {})
        try:
            t = get_card_trend(cid, days, current_flow=st.get("flow_gb"))
        except Exception as e:
            log(f"读取趋势记录失败（卡 {cid}）: {e}")
            return {"ok": False, "msg": f"读取历史记录失败：{str(e)[:80]}"}
        t["label"] = card.get("label") or f"卡{cid}"
        t["carrier"] = card.get("carrier") or ""
        t["status"] = st.get("status") or "未绑定"
        return t

    def trend_overview(self, days: int):
        cfg = load_config()
        st_all = load_state()
        rows = []
        for cid, card in (cfg.get("cards") or {}).items():
            if not isinstance(card, dict):
                continue
            s = st_all.get(cid) or {}
            try:
                t = get_card_trend(cid, days, current_flow=s.get("flow_gb"))
            except Exception as e:
                log(f"读取趋势记录失败（卡 {cid}）: {e}")
                t = {"ok": False}
            rows.append({
                "cid": cid,
                "label": card.get("label") or f"卡{cid}",
                "carrier": card.get("carrier") or "",
                "status": s.get("status") or "未绑定",
                "flow_gb": t.get("current_flow_gb"),
                "days": days,
                "daily_avg_gb": t.get("daily_avg_gb"),
                "days_left": t.get("days_left"),
                "runout_date": t.get("runout_date"),
                "level": t.get("level") or "unknown",
                "samples_n": t.get("samples_n", 0),
                "span_days": t.get("span_days", 0),
                "consumed_gb": t.get("consumed_gb", 0),
                "note": t.get("note", ""),
            })
        # 可撑天数从少到多；数据不足的排最后
        rows.sort(key=lambda r: (r["days_left"] is None, r["days_left"] if r["days_left"] is not None else 9e9))
        return {
            "ok": True, "days": days, "cards": rows,
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }

    # ---------- 诊断与日志 ----------

    def export_diagnostics(self, include_screenshots: bool = False):
        """一键打包诊断包（日志/脱敏配置状态/抓包样本/失败诊断记录，截图需显式勾选）"""
        try:
            p = export_bundle(BASE_DIR, DATA_DIR, include_screenshots=include_screenshots)
            log(f"已导出诊断包（含截图={include_screenshots}）：{p}")
            return {"ok": True, "path": str(p), "name": p.name, "include_screenshots": bool(include_screenshots)}
        except Exception as e:
            log(f"导出诊断包失败: {e}")
            return {"ok": False, "msg": f"导出诊断包失败：{str(e)[:100]}"}

    # ---------- 动作触发 ----------

    def trigger(self, action: str, cid: str, body: dict | None = None):
        body = body or {}
        self.last_seen = time.time()
        if action == "refresh":
            if cid == "all":
                if self.engine.is_any_busy():
                    return {"ok": False, "msg": "已有查询或登录正在进行中"}
                self.engine.submit(self.engine.refresh_all())
            else:
                if cid not in load_config()["cards"]:
                    return {"ok": False, "msg": "卡片不存在"}
                if self.engine.busy.get(cid):
                    return {"ok": False, "msg": "该卡正在处理中"}
                self.engine.submit(self.engine.refresh(cid))
            return {"ok": True}
        if action == "login":
            if cid not in load_config()["cards"]:
                return {"ok": False, "msg": "卡片不存在"}
            if self.engine.busy.get(cid):
                return {"ok": False, "msg": "该卡正在处理中"}
            self.engine.submit(self.engine.login(cid))
            return {"ok": True}
        if action == "login_confirm":
            return self.engine.confirm_login(cid)
        if action == "open_official":
            if cid in load_config()["cards"]:
                provider = get_provider(load_config()["cards"][cid].get("carrier"))
                webbrowser.open(provider.hall_url or provider.query_url)
                return {"ok": True}
            return {"ok": False, "msg": "卡片不存在"}
        if action == "quit":
            threading.Thread(target=self._do_quit, daemon=True).start()
            return {"ok": True}
        return {"ok": False}

    def _do_quit(self):
        time.sleep(0.4)
        log("收到退出指令，关闭后台服务与专属浏览器")
        try:
            self.engine.shutdown()
        except Exception:
            pass
        os._exit(0)

    def is_idle(self) -> bool:
        now = time.time()
        grace_passed = (now - self.start_time) > 90
        silent_too_long = (now - self.last_seen) > 75
        no_tasks = not self.engine.is_any_busy()
        return (grace_passed and silent_too_long and no_tasks)


def make_handler(app: AppServer):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send_json(self, obj, status=200):
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            app.last_seen = time.time()
            parsed = urlparse(self.path)
            if parsed.path == "/":
                data = HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            elif parsed.path == "/api/state":
                self._send_json(app.build_state_json())
            elif parsed.path == "/api/trends":
                try:
                    qs = parse_qs(parsed.query or "")
                    try:
                        days = int((qs.get("days") or ["7"])[0])
                    except Exception:
                        days = 7
                    days = max(1, min(180, days))
                    cid = (qs.get("cid") or [""])[0].strip()
                    if cid:
                        self._send_json(app.trend_card(cid, days))
                    else:
                        self._send_json(app.trend_overview(days))
                except Exception as e:
                    log(f"趋势接口异常: {e}")
                    self._send_json({"ok": False, "msg": f"读取趋势失败：{str(e)[:80]}"}, status=500)
            elif parsed.path == "/api/history/export":
                try:
                    qs = parse_qs(parsed.query or "")
                    fmt = ((qs.get("format") or ["csv"])[0] or "csv").strip().lower()
                    ts = time.strftime("%Y%m%d_%H%M%S")
                    if fmt == "json":
                        payload = export_history_json()
                        data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
                        ctype = "application/json; charset=utf-8"
                        name = f"DualSIMDashboard_history_{ts}.json"
                    else:
                        data = export_history_csv().encode("utf-8")
                        ctype = "text/csv; charset=utf-8"
                        name = f"DualSIMDashboard_history_{ts}.csv"
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Disposition",
                                     "attachment; filename=\"history_" + ts + ("." + ("json" if fmt == "json" else "csv")) +
                                     "\"; filename*=UTF-8''" + quote(name))
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                    log(f"已导出历史数据（{fmt}，{len(data)} bytes）")
                except Exception as e:
                    log(f"导出历史数据异常: {e}")
                    self._send_json({"ok": False, "msg": f"导出历史数据失败：{str(e)[:80]}"}, status=500)
            elif parsed.path == "/api/diagnostics/download":
                try:
                    qs = parse_qs(parsed.query or "")
                    name = (qs.get("name") or [""])[0]
                    if (not name or "/" in name or "\\" in name or ".." in name
                            or not name.startswith("诊断包_") or not name.endswith(".zip")):
                        self._send_json({"error": "bad name"}, status=400)
                        return
                    fp = (BUNDLE_DIR / name).resolve()
                    if not str(fp).lower().startswith(str(BUNDLE_DIR.resolve()).lower()) or not fp.exists():
                        self._send_json({"error": "not found"}, status=404)
                        return
                    data = fp.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/zip")
                    self.send_header("Content-Disposition",
                                     "attachment; filename=\"diagnostics.zip\"; filename*=UTF-8''" + quote(name))
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                except Exception as e:
                    log(f"下载诊断包异常: {e}")
                    self._send_json({"error": "download failed"}, status=500)
            elif parsed.path == "/favicon.ico":
                icon = BASE_DIR / "icon.ico"
                if icon.exists():
                    data = icon.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/x-icon")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self.send_response(204)
                    self.end_headers()
            else:
                self._send_json({"error": "not found"}, status=404)

        def do_POST(self):
            app.last_seen = time.time()
            parsed = urlparse(self.path)
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode("utf-8") or "{}")
            except Exception:
                body = {}
            try:
                if parsed.path == "/api/refresh":
                    self._send_json(app.trigger("refresh", str(body.get("cid", "all"))))
                elif parsed.path == "/api/login":
                    self._send_json(app.trigger("login", str(body.get("cid", ""))))
                elif parsed.path == "/api/login_confirm":
                    self._send_json(app.trigger("login_confirm", str(body.get("cid", ""))))
                elif parsed.path == "/api/open_official":
                    self._send_json(app.trigger("open_official", str(body.get("cid", ""))))
                elif parsed.path == "/api/card/add":
                    self._send_json(app.add_card(body))
                elif parsed.path == "/api/card/update":
                    self._send_json(app.update_card(body))
                elif parsed.path == "/api/card/delete":
                    self._send_json(app.delete_card(body))
                elif parsed.path == "/api/order":
                    self._send_json(app.save_order(body))
                elif parsed.path == "/api/ui":
                    self._send_json(app.set_ui(body))
                elif parsed.path == "/api/groups":
                    self._send_json(app.manage_group(body))
                elif parsed.path == "/api/export_diagnostics":
                    self._send_json(app.export_diagnostics(bool(body.get("include_screenshots"))))
                elif parsed.path == "/api/quit":
                    self._send_json(app.trigger("quit", ""))
                else:
                    self._send_json({"error": "not found"}, status=404)
            except Exception as e:
                log(f"接口 {parsed.path} 异常: {e}")
                self._send_json({"ok": False, "msg": f"服务端异常：{str(e)[:80]}"}, status=500)
    return Handler


def pick_port() -> int:
    for p in [PREFERRED_PORT] + list(range(PREFERRED_PORT + 1, PREFERRED_PORT + 30)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return 0  # 交给系统分配


def open_panel_window(port: int):
    url = f"http://127.0.0.1:{port}/"
    try:
        win = load_config().get("window") or {}
        width = max(1000, int(win.get("width") or 1000))
        height = max(680, int(win.get("height") or 680))
    except Exception:
        width, height = 1000, 680
    # 用 Edge 独立 app 窗口打开（无地址栏、独立任务栏图标，像原生软件窗口）
    subprocess.Popen([
        EDGE_EXE, f"--app={url}", f"--window-size={width},{height}",
        "--window-position=120,60", "--no-first-run", "--no-default-browser-check"
    ], close_fds=True)


def main():
    # 纯 kernel32 互斥体，避免重复启动多个后台服务
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW(None, False, MUTEX_NAME)
    if k32.GetLastError() == 183:
        port = None
        if PORT_FILE.exists():
            try:
                port = int(PORT_FILE.read_text().strip())
            except Exception:
                pass
        if port:
            open_panel_window(port)
        return

    app = AppServer()
    port = pick_port()
    app.port = port
    PORT_FILE.write_text(str(port), encoding="utf-8")

    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    httpd.daemon_threads = True
    app.httpd = httpd
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    log(f"HTTP 面板服务已启动，端口 {port}")

    # 打开应用窗口（快捷方式触发时；自检环境变量可跳过弹窗）
    if os.environ.get("DSH_NO_OPEN_WINDOW") != "1":
        open_panel_window(port)

    # 主线程看门狗：闲置自动退出（不依赖 GUI 线程）
    try:
        while True:
            time.sleep(5)
            if app.is_idle():
                log("面板页面闲置超过 75 秒且无任务在跑，自动退出后台服务")
                app._do_quit()
    except KeyboardInterrupt:
        app._do_quit()


if __name__ == "__main__":
    main()