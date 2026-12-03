'use strict';
const byId=id=>document.getElementById(id);
let nativeState=null,settingsState=null,qrTimer=null,qrDeadline=0,pairStartedAt=0,pendingRevoke=null,toastTimer=null;
let activePage='home',desktopVisible=!window.chrome?.webview,receiverState=null,legacyReceipts=[];
const pendingRefresh=new Set();
let refreshWork=null;
const icon=name=>{const s=document.createElementNS('http://www.w3.org/2000/svg','svg');const u=document.createElementNS(s.namespaceURI,'use');u.setAttribute('href','#i-'+name);s.append(u);return s;};
const text=(tag,value,cls)=>{const n=document.createElement(tag);n.textContent=value;if(cls)n.className=cls;return n;};
const date=value=>{if(!value)return '时间未记录';const d=new Date(value);return Number.isNaN(+d)?'时间未记录':d.toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});};
const bytes=n=>Number.isFinite(n)?(n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB'):'大小未记录';
function toast(message,error=false){clearTimeout(toastTimer);const n=byId('toast');n.textContent=message;n.className=error?'error':'';n.hidden=false;toastTimer=setTimeout(()=>n.hidden=true,4500);}
window.navigate=page=>{if(!byId('page-'+page))return;activePage=page;document.querySelectorAll('.page').forEach(n=>n.classList.toggle('active',n.id==='page-'+page));document.querySelectorAll('.nav').forEach(n=>{n.classList.toggle('active',n.dataset.page===page);if(n.dataset.page===page)n.setAttribute('aria-current','page');else n.removeAttribute('aria-current');});document.querySelector('main').scrollTop=0;refresh();};
document.querySelectorAll('[data-page]').forEach(n=>n.onclick=()=>navigate(n.dataset.page));
async function request(path,body){const response=await fetch(path,{method:body===undefined?'GET':'POST',headers:body===undefined?{}:{'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body),cache:'no-store',signal:AbortSignal.timeout(5000)});const value=await response.json();if(!response.ok)throw Error(value.error||'请求未成功');return value;}
async function revokeAndConfirm(deviceId, api=request){
let result;
try { result=await api('/api/revoke',{deviceId}); }
catch(error){
  let state;
  try { state=await api('/api/state'); }
  catch { throw Error('无法连接接收服务，暂不能确认撤销结果。请恢复连接后重试。'); }
  if(!state.devices.some(device=>device.id===deviceId))return {status:'confirmed_absent'};
  throw Error(error instanceof TypeError || error.name==='TimeoutError' || error.name==='AbortError' ? '撤销结果未确认，设备仍在授权列表中，请重试。' : error.message);
}
return result;
}
async function bridge(method,...args){if(!window.pywebview?.api)throw Error('此功能请在 MoryPaste 桌面客户端中使用');return window.pywebview.api[method](...args);}
const openToolbox = byId('openToolbox');
const installToolbox = byId('installToolbox');
if (openToolbox && installToolbox) {
  const panel = byId('toolboxInstall');
  const status = byId('toolboxDownloadStatus');
  const download = byId('toolboxDownloadProgress');
  const launch = async () => {
    const result = await bridge('open_toolbox');
    panel.hidden = !result.needsInstall;
    if (result.needsInstall) {
      byId('toolboxDownloadSize').textContent = `${(result.size / 1_000_000).toFixed(1)} MB`;
      installToolbox.focus();
    } else if (result.alreadyOpen && !result.activated) {
      toast('投屏工具已打开，可以从任务栏切回。');
    }
  };
  openToolbox.onclick = async () => {
    openToolbox.disabled = true;
    try { await launch(); }
    catch { toast('无法打开投屏工具，请重新打开 MoryPaste 后重试。', true); }
    finally { openToolbox.disabled = false; }
  };
  installToolbox.onclick = async () => {
    openToolbox.disabled = installToolbox.disabled = true;
    download.value = 0;
    download.hidden = status.hidden = false;
    status.textContent = '正在从官方来源下载…';
    const timer = setInterval(async () => {
      try {
        const value = await bridge('toolbox_download_progress');
        if (installToolbox.disabled && value.phase !== 'idle') {
          download.max = value.total;
          download.value = value.bytes;
          status.textContent = value.phase === 'verify' ? '正在校验和准备组件…' :
            `正在下载… ${Math.floor(100 * value.bytes / value.total)}%`;
        }
      } catch { /* The installation result still reports success or failure. */ }
    }, 350);
    try {
      const result = await bridge('install_toolbox');
      if (result.error) throw Error(result.error);
      panel.hidden = true;
      await launch();
    } catch (error) {
      if (panel.hidden) toast('组件已下载，暂时无法打开投屏工具。请重试。', true);
      else {
        status.textContent = error.message || '下载未完成，请重试。';
        installToolbox.textContent = '重试下载';
      }
    } finally {
      clearInterval(timer);
      download.hidden = true;
      openToolbox.disabled = installToolbox.disabled = false;
    }
  };
}
function closeDialog(d){d.close();if(d.id==='pairDialog')resetPairDialog();if(d.id==='confirmDialog')pendingRevoke=null;}
window.stcqEscape=()=>{const opened=[...document.querySelectorAll('dialog[open]')];if(opened.length)closeDialog(opened.at(-1));else bridge('hide_window').catch(()=>{});};
document.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();window.stcqEscape();}},true);
document.querySelectorAll('dialog').forEach(d=>d.addEventListener('cancel',e=>{e.preventDefault();closeDialog(d);}));
document.querySelector('.close-dialog').onclick=()=>closeDialog(byId('pairDialog'));
function explainDeviceAction(button, description) {
  const wrapper = text('span', '', 'device-action-help');
  wrapper.dataset.help = description;
  button.setAttribute('aria-description', description);
  wrapper.append(button);
  return wrapper;
}

function renderDevices(devices) {
  const root = byId('deviceList');
  const signature = JSON.stringify(devices);
  if (root.dataset.signature === signature) return;
  root.dataset.signature = signature;
  const focused = document.activeElement;
  const focusedDevice = focused?.closest('.device-row')?.dataset.deviceId;
  const focusedAction = focused?.dataset.action;
  root.replaceChildren();
  if (!devices.length) {
    root.append(text('div', '还没有授权手机', 'empty'));
    return;
  }
  for (const device of devices) {
    const row = text('div', '', 'device-row');
    row.dataset.deviceId = device.id;
    const badge = text('div', '', 'device-icon');
    badge.append(icon('device'));
    const info = text('div', '', 'device-info');
    const identity = text('div', '', 'device-identity');
    const syncState = device.clipboardSync ? (device.clipboardConnected ? 'connected' : 'disconnected') : 'off';
    const syncStatus = {connected: '同步已连接', disconnected: '同步待连接', off: '同步未开启'};
    identity.append(text('strong', device.name), text('span', syncStatus[syncState], 'device-sync-state is-' + syncState));
    info.append(identity, text('p', '配对时间：' + date(device.created)));
    const revoke = text('button', '撤销授权', 'text-button device-revoke');
    revoke.dataset.action = 'revoke';
    revoke.onclick = () => {
      pendingRevoke = device;
      byId('confirmMessage').textContent = '撤销“' + device.name + '”后，这台手机将无法与电脑传送文件或同步剪贴板。你可以重新配对。';
      byId('confirmDialog').showModal();
    };
    const sync = text('button', '', 'copy-sync-switch');
    sync.dataset.action = 'sync';
    sync.setAttribute('role', 'switch');
    sync.setAttribute('aria-checked', String(device.clipboardSync === true));
    const track = text('span', '', 'copy-sync-track');
    track.setAttribute('aria-hidden', 'true');
    sync.append(text('span', '复制同步'), track);
    sync.onclick = async () => {
      sync.disabled = true;
      try {
        await request('/api/clipboard-target', {deviceId: device.clipboardSync ? null : device.id});
        await queueRefresh('devices');
      } catch (error) {
        toast(error.message, true);
      } finally {
        sync.disabled = false;
      }
    };
    const transfer = device.outgoing;
    const remaining = transfer?.remainingMs == null ? '' : ' · 剩余 ' + formatTransferTime(transfer.remainingMs);
    const progress = transfer?.total ? Math.min(99, Math.floor(100 * transfer.sent / transfer.total)) : 0;
    const messages = {
      waiting: '等待手机确认' + remaining + '，请在手机上打开 MoryPaste',
      sending: transfer?.saving ? '手机正在保存' : '正在传送 · ' + progress + '%',
      rejected: '手机已拒绝',
      complete: '文件已送达',
      timeout: '手机未确认，请打开 MoryPaste 后重试',
      failed: '传送失败，请检查连接与文件后重试',
    };
    const sendError = outgoingErrors.get(device.id);
    const dismissed = transfer?.id && dismissedTransfers.get(device.id) === transfer.id;
    const message = sendError || (dismissed ? undefined : messages[transfer?.status]);
    const send = text('button', '传送文件', 'primary device-send');
    send.dataset.action = 'send';
    send.disabled = filePickerOpen || ['waiting', 'sending'].includes(transfer?.status);
    send.onclick = async () => {
      if (filePickerOpen) return;
      filePickerOpen = true;
      outgoingErrors.delete(device.id);
      send.disabled = true;
      try {
        const result = await bridge('send_files', device.id);
        if (result.error) outgoingErrors.set(device.id, result.error);
      } catch (error) {
        outgoingErrors.set(device.id, error.message || '无法打开文件选择器');
      } finally {
        filePickerOpen = false;
        send.disabled = false;
        await queueRefresh('devices');
      }
    };
    const actions = text('div', '', 'device-actions');
    actions.append(
      explainDeviceAction(send, '从电脑选文件，发送到这台手机。'),
      explainDeviceAction(sync, '开启后，电脑复制的文字可在这台手机上粘贴。'),
      revoke,
    );
    row.append(badge, info, actions);
    if (message) {
      const status = sendError ? 'failed' : transfer.status;
      const notice = text('div', '', 'device-transfer-status is-' + status);
      notice.append(text('span', message));
      if (status === 'failed' || status === 'timeout') {
        const dismiss = text('button', '×', 'device-transfer-dismiss');
        dismiss.dataset.action = 'dismiss';
        dismiss.setAttribute('aria-label', '关闭传送提示');
        dismiss.onclick = () => {
          outgoingErrors.delete(device.id);
          if (transfer?.id && ['failed', 'timeout'].includes(transfer.status)) {
            dismissedTransfers.set(device.id, transfer.id);
          }
          notice.remove();
          send.focus();
        };
        notice.append(dismiss);
      }
      row.append(notice);
    }
    root.append(row);
    if (focusedAction && device.id === focusedDevice) {
      row.querySelector(`button[data-action="${focusedAction}"]`)?.focus({preventScroll: true});
    }
  }
}

let filePickerOpen = false;
const outgoingErrors = new Map();
const dismissedTransfers = new Map();
function formatTransferTime(milliseconds) {
  const seconds = Math.ceil(milliseconds / 1000);
  const pad = value => String(value).padStart(2, '0');
  return pad(Math.floor(seconds / 60)) + ':' + pad(seconds % 60);
}
setInterval(() => {
  if (desktopVisible && activePage === 'home'
      && receiverState?.devices.some(device => ['waiting', 'sending', 'complete', 'rejected'].includes(device.outgoing?.status))) {
    queueRefresh('devices');
  }
}, 1000);

let pairingAuthorization = false, lanPairError = '';
function renderHomeActions(running) {
  const firewall = nativeState?.firewall;
  const waiting = nativeState?.serviceState === 'WAITING';
  const needsAttention = running && firewall?.available !== false && firewall?.authorized !== true;
  const hint = byId('lanPairHint');
  hint.hidden = !lanPairError && !waiting && !needsAttention && !pairingAuthorization;
  hint.textContent = pairingAuthorization ? '正在准备局域网接收…' : lanPairError ||
    (firewall?.authorized === true ? '添加手机时将启动局域网接收。' : '首次连接手机可能需要 Windows 授权。');
  if (needsAttention) {
    byId('serviceStatus').textContent = firewall?.authorized === false
      ? '请检查局域网授权' : '正在确认局域网授权…';
    byId('serviceDot').className = 'dot waiting';
  }
}

const receiveCategory = {image:'张图片', video:'段视频', document:'份文档', other:'个文件'};
async function openReceiveRoot() {
  if (window.pywebview?.api) {
    const result = await bridge('open_received_folder');
    if (!result.ok) throw Error(result.error);
    return;
  }
  await request('/api/received/action', {action:'openRoot'});
}
function receiptName(name) {
  const title = text('strong', '', 'receipt-name');
  const parts = /^(.+)(\.[^.]{1,16})$/.exec(name);
  title.append(text('span', parts?.[1] || name));
  if (parts) title.append(text('span', parts[2]));
  title.title = name;
  return title;
}
function renderRecent(items) {
  const root = byId('recent');
  items = items.slice(0, 4);
  const signature = JSON.stringify(items);
  if (root.dataset.signature === signature) return;
  const openRecords = new Set([...root.querySelectorAll('.receipt-files:not([hidden])')].map(node => node.id));
  root.dataset.signature = signature;
  root.replaceChildren();
  if (!items.length) {
    root.append(text('div', '还没有接收记录', 'empty'));
    return;
  }
  for (const item of items) {
    const record = text('div', '', 'receipt');
    const row = text('div', '', 'receipt-row');
    const symbol = text('div', '', 'receipt-icon');
    symbol.append(icon('arrow'));
    const info = text('div', '', 'receipt-info');
    const side = text('div', date(item.timestamp), 'receipt-side');
    row.append(symbol, info, side);
    record.append(row);
    root.append(record);
    if (!item.files) {
      info.append(text('strong', item.device || '已授权手机'));
      info.append(text('p', (item.mime === 'image/png' ? 'PNG' : 'JPEG') + ' · ' + bytes(item.bytes)));
      side.append(text('span', '已写入剪贴板'));
      continue;
    }
    const counts = {};
    for (const file of item.files) counts[file.category] = (counts[file.category] || 0) + 1;
    const title = Object.keys(receiveCategory).filter(key => counts[key])
      .map(key => counts[key] + ' ' + receiveCategory[key]).join(' · ');
    const complete = item.files.length === item.total;
    if (complete && item.total === 1) info.append(receiptName(item.files[0].name));
    else info.append(text('strong', title || '文件'));
    const result = {
      image: '已保存 · 可直接粘贴',
      files: '已保存 · 可作为文件粘贴',
      failed: '已保存 · 图片未写入剪贴板',
      unchanged: '已保存至目录',
    };
    const status = ' · ' + (complete ? (result[item.clipboard] || '已保存至目录') : '已保存 ' + item.files.length + '/' + item.total);
    const source = item.device || '已授权手机';
    const description = (complete && item.total === 1 ? title + ' · ' : '') + source + status;
    const metadata = text('p', description);
    metadata.title = description;
    const meta = text('div', '', 'receipt-meta');
    meta.append(metadata);
    info.append(meta);
    if (item.total > 1) {
      const files = text('ul', '', 'receipt-files');
      files.id = 'receipt-files-' + item.id;
      files.hidden = !openRecords.has(files.id);
      const toggle = text('button', files.hidden ? '查看文件' : '收起文件', 'text-button');
      toggle.type = 'button';
      toggle.setAttribute('aria-controls', files.id);
      toggle.setAttribute('aria-expanded', String(!files.hidden));
      toggle.onclick = () => {
        files.hidden = !files.hidden;
        toggle.textContent = files.hidden ? '查看文件' : '收起文件';
        toggle.setAttribute('aria-expanded', String(!files.hidden));
      };
      meta.append(toggle);
      for (const file of item.files) files.append(text('li', file.name));
      record.append(files);
    }
  }
}

async function refreshReceipts(includeLegacy, directoryOnly) {
  const legacy = includeLegacy && window.pywebview?.api
    ? bridge('get_legacy_receipts').catch(() => legacyReceipts) : Promise.resolve(legacyReceipts);
  try {
    const [received, previous] = await Promise.all([request('/api/received'), legacy]);
    legacyReceipts = previous;
    byId('receiveSettings').hidden = !window.pywebview?.api;
    byId('receiveDirectory').textContent = received.root;
    if (directoryOnly) return;
    byId('openReceiveRoot').hidden = false;
    byId('receiptError').hidden = true;
    byId('recent').hidden = false;
    const batches = received.batches.map(batch => ({...batch, timestamp:batch.updated * 1000}));
    const items = [...batches, ...legacyReceipts].sort((a, b) => +new Date(b.timestamp) - +new Date(a.timestamp));
    renderRecent(items);
  } catch {
    byId('receiveSettings').hidden = true;
    if (directoryOnly) return;
    byId('openReceiveRoot').hidden = true;
    legacyReceipts = await legacy;
    const root = byId('recent');
    if (!root.querySelector('.receipt')) renderRecent(legacyReceipts);
    root.hidden = !root.querySelector('.receipt');
    byId('receiptError').hidden = false;
  }
}
function renderSettings(settings, state) {
  settingsState=settings;
  if (settings) {
    const startup=settings.startup;
    byId('startupDescription').textContent=startup.description;
    const sw=byId('startupSwitch');
    sw.disabled=false;
    sw.setAttribute('aria-checked', String(startup.enabled));
    sw.classList.toggle('mixed', startup.registered && !['enabled','system_disabled'].includes(startup.state));
    sw.title=startup.description;
    byId('removeStartup').hidden=!startup.registered;
    const notify=byId('notificationSwitch');
    notify.disabled=!settings.notificationsSupported;
    notify.setAttribute('aria-checked', String(settings.preferences.notifications));
    if(!settings.notificationsSupported)byId('notificationDescription').textContent='当前 Windows 托盘不支持通知，文件接收和剪贴板文字仍可使用。';
    const fw=settings.firewall;
    byId('firewallStatus').textContent=fw.available===false?fw.reason:fw.authorized===true
      ?'已授权 · '+(fw.interface||'当前网卡')+' · '+(fw.profile||'当前网络'):fw.reason||'尚未授权局域网接收';
    byId('authorizeFirewall').hidden=fw.available===false||(fw.authorized===true&&nativeState?.running===true);
  }
  if (!state) return;
  if(!copyqPathDirty && document.activeElement!==byId('copyqPath'))byId('copyqPath').value=state.copyqPath||'';
  const installed=state.copyqInstalled===true,running=settings?.copyqRunning;
  byId('copyqBadge').textContent=running===true?'正在运行':running===false?(installed?'未运行':'未检测到'):'运行状态未确认';
  byId('copyqBadge').className='plain-status'+(running?' success':'');
  byId('copyqStatus').textContent=(installed?'已检测到程序 · '+state.copyqVersion:'未检测到已验证的 CopyQ 程序')
    +(running===false?' · 接收时将使用 Windows 原生剪贴板':'');
}

function renderReceiverState(state) {
  const ip = state?.ip || '';
  byId('lanIpAddress').textContent = ip || '暂未获取';
  byId('copyLanIp').disabled = !ip;
  const running=Boolean(state) && (!window.pywebview?.api || nativeState?.running === true);
  const waiting=nativeState?.serviceState==='WAITING';
  const stopped=['STOPPED','FAILED','STOPPING'].includes(nativeState?.serviceState);
  byId('serviceStatus').textContent=running?'接收服务运行中':waiting?'局域网接收尚未启用':stopped?'服务已停止':'服务异常';
  byId('serviceDot').className='dot'+(running?'':waiting?' waiting':' error');
  byId('retryState').hidden=running||waiting;
  if (!state) {
    byId('networkSummary').textContent='接收端状态未确认';
    renderHomeActions(false);
    return;
  }
  byId('appVersion').textContent='版本 '+(nativeState?.version || state.appVersion);
  byId('computerName').textContent=state.computerName;
  byId('networkSummary').textContent='局域网：'+(state.interface||'网卡信息未取得');
  renderDevices(state.devices);
  renderHomeActions(running);
  if (byId('pairDialog').open && qrDeadline && !state.pairingActive && Number(state.lastPairing?.time)>pairStartedAt) {
    clearInterval(qrTimer);
    qrDeadline=0;
    byId('pairWaiting').hidden=true;
    const dialog=byId('pairDialog');
    dialog.classList.add('pair-complete');
    dialog.setAttribute('aria-labelledby','pairSuccessTitle');
    byId('pairedPhoneName').textContent=state.lastPairing.device||'已授权手机';
    byId('pairSuccess').hidden=false;
    byId('completePair').focus();
  }
}

async function queueRefresh(...parts) {
  if (!desktopVisible) return;
  for (const part of parts) pendingRefresh.add(part);
  if (refreshWork) return refreshWork;
  refreshWork=(async()=>{
    while (desktopVisible && pendingRefresh.size) {
      const parts=new Set(pendingRefresh);
      pendingRefresh.clear();
      const health=parts.has('health');
      const state=health || parts.has('devices') || parts.has('settings');
      const native=Boolean(window.pywebview?.api);
      const work=[];
      if (state) {
        work.push(Promise.all([
          request('/api/state').catch(()=>null),
          health && native ? bridge('get_state').catch(()=>null) : nativeState,
        ]).then(([nextState, healthState])=>{
          receiverState=nextState;
          nativeState=healthState;
          renderReceiverState(receiverState);
        }));
      }
      if (parts.has('receipts') || parts.has('legacy') || parts.has('directory')) {
        work.push(refreshReceipts(parts.has('legacy'), parts.has('directory') && !parts.has('receipts') && !parts.has('legacy')));
      }
      if (parts.has('settings')) {
        const settings=native ? bridge('get_settings') : Promise.resolve(null);
        work.push(Promise.all([settings, work[0]]).then(([value])=>{
          if (nativeState && value) {
            nativeState.firewall=value.firewall;
            renderReceiverState(receiverState);
          }
          renderSettings(value, receiverState);
        }).catch(()=>toast('无法读取桌面设置', true)));
      }
      await Promise.all(work);
    }
  })();
  try { await refreshWork; }
  finally { refreshWork=null; }
}

function refresh() {
  if (activePage==='home') return queueRefresh('health','legacy');
  if (activePage==='clipboard') return Promise.all([queueRefresh('settings'), refreshArchive()]);
  if (activePage==='settings') return queueRefresh('settings','directory');
  return queueRefresh('devices');
}

window.morypasteWindowVisible=visible=>{
  if (desktopVisible===visible) return;
  desktopVisible=visible;
  if (visible) {
    refresh();
  } else {
    pendingRefresh.clear();
  }
};
if (!window.chrome?.webview) {
  document.addEventListener('visibilitychange',()=>window.morypasteWindowVisible(!document.hidden));
  setInterval(()=>{
    if (desktopVisible && activePage==='home'
        && receiverState?.devices.some(device=>device.clipboardSync)) {
      queueRefresh('devices');
    }
  }, 2000);
} else {
  window.chrome.webview.addEventListener('message',({data})=>{
    if (data?.type==='morypasteWindowVisible') window.morypasteWindowVisible(data.value);
    if (data?.type==='morypasteReceiverChanged') window.morypasteReceiverChanged(data.value);
    if (data?.type==='morypastePairProgress' && pairingAuthorization && byId('pairDialog').open) {
      const message = {
        windows: '请在 Windows 授权窗口中确认。若窗口未弹到前面，请查看任务栏。',
        verify: '正在核验 Windows 局域网授权…',
        start: '正在启动局域网接收服务…',
      }[data.value];
      if (message && byId('pairDialog').classList.contains('pair-authorizing')) {
        byId('expiry').textContent = message;
      }
    }
    if (data?.type==='morypasteUpdateProgress') {
      byId('updateStatus').textContent=data.value===null?'正在下载安装包…':`正在下载安装包 · ${data.value}%`;
    }
  });
}
window.morypasteReceiverChanged=kind=>{
  if (kind==='status') { queueRefresh('health'); return; }
  if (kind==='devices' && (activePage==='home' || byId('pairDialog').open)) {
    queueRefresh('devices');
  } else if (activePage==='home' && (kind==='files' || kind==='legacy')) {
    queueRefresh(kind==='legacy'?'legacy':'receipts');
  }
};


let pairDialogGeneration = 0;
function resetPairDialog() {
  clearInterval(qrTimer);
  qrTimer = null;
  qrDeadline = 0;
  return ++pairDialogGeneration;
}

function preparePairDialog(message, authorizing = false) {
  const dialog = byId('pairDialog');
  const generation = resetPairDialog();
  dialog.classList.remove('pair-complete', 'android-guide');
  dialog.classList.add('pair-preparing');
  dialog.classList.toggle('pair-authorizing', authorizing);
  dialog.classList.remove('pair-error');
  dialog.setAttribute('aria-labelledby', 'pairTitle');
  byId('pairTitle').hidden = false;
  byId('androidGuide').hidden = true;
  byId('pairWaiting').hidden = false;
  byId('pairSuccess').hidden = true;
  byId('qrimg').replaceChildren();
  byId('pairResult').textContent = '';
  byId('expiry').setAttribute('aria-live', 'polite');
  byId('expiry').textContent = message;
  byId('regeneratePair').disabled = true;
  if (!dialog.open) dialog.showModal();
  return generation;
}

function showPairRetry(message, buttonText) {
  byId('expiry').textContent = message;
  byId('pairDialog').classList.add('pair-error');
  const button = byId('regeneratePair');
  button.textContent = buttonText;
  button.disabled = false;
}

async function pair() {
  const generation = preparePairDialog('正在生成配对二维码…');
  pairStartedAt = Date.now() / 1000;

  try {
    const r = await request('/api/pairing', {});
    if (generation !== pairDialogGeneration) return;
    const svg = new DOMParser().parseFromString(r.svg, 'image/svg+xml').documentElement;
    if (svg.tagName.toLowerCase() !== 'svg' || svg.querySelector('script,foreignObject')) {
      throw Error('二维码格式无效');
    }
    byId('qrimg').replaceChildren(document.importNode(svg, true));
    byId('pairDialog').classList.remove('pair-preparing');
    byId('expiry').setAttribute('aria-live', 'off');
    byId('regeneratePair').textContent = '重新生成二维码';
    qrDeadline = Date.now() + r.expiresIn * 1000;
    const tick = () => {
      const left = Math.max(0, Math.ceil((qrDeadline - Date.now()) / 1000));
      byId('expiry').textContent = left
        ? '有效时间 ' + Math.floor(left / 60) + ':' + String(left % 60).padStart(2, '0')
        : '二维码已过期，请重新生成。';
      if (!left) clearInterval(qrTimer);
      else if (!window.pywebview?.api && left % 2 === 0) queueRefresh('devices');
    };
    qrTimer = setInterval(tick, 1000);
    tick();
    queueRefresh('devices');
  } catch (error) {
    if (generation === pairDialogGeneration) showPairRetry('生成失败：' + error.message, '重新生成二维码');
  } finally {
    if (generation === pairDialogGeneration) byId('regeneratePair').disabled = false;
  }
}

async function startPairing() {
  if (pairingAuthorization) return;
  if (window.pywebview?.api && (!nativeState?.running || nativeState.firewall?.authorized === false)) {
    pairingAuthorization = true;
    lanPairError = '';
    const generation = preparePairDialog('正在检查局域网和 Windows 授权…', true);
    const buttons = [...document.querySelectorAll('[data-add-device]')];
    buttons.forEach(button => button.disabled = true);
    renderReceiverState(receiverState);
    try {
      const result = await bridge('authorize_firewall');
      if (!result.serviceReady) {
        lanPairError = result.message || '无法启用局域网接收，请重试。';
      }
    } catch {
      lanPairError = '无法启用局域网接收，请重试。';
    } finally {
      pairingAuthorization = false;
      buttons.forEach(button => button.disabled = false);
      renderReceiverState(receiverState);
      queueRefresh('health');
    }
    if (generation !== pairDialogGeneration) return;
    if (lanPairError) {
      showPairRetry(lanPairError, '重试授权');
      return;
    }
  }
  await pair();
}

document.querySelectorAll('[data-add-device]').forEach(button => button.onclick = startPairing);
byId('regeneratePair').onclick = () => byId('pairDialog').classList.contains('pair-authorizing') ? startPairing() : pair();

async function showAndroidGuide() {
  const dialog = byId('pairDialog');
  const generation = resetPairDialog();
  dialog.classList.remove('pair-complete', 'pair-preparing', 'pair-authorizing', 'pair-error');
  dialog.classList.add('android-guide');
  dialog.setAttribute('aria-labelledby', 'androidGuideTitle');
  for (const id of ['pairTitle', 'pairWaiting', 'pairSuccess']) byId(id).hidden = true;
  byId('androidGuide').hidden = false;
  if (!dialog.open) dialog.showModal();
  byId('backToPair').focus();

  const image = byId('androidDownloadQr');
  const status = byId('androidDownloadStatus');
  image.hidden = true;
  status.textContent = '正在准备下载二维码…';
  const open = byId('openAndroidRelease');
  open.disabled = true;
  try {
    const result = await bridge('get_android_download_guide');
    if (generation !== pairDialogGeneration) return;
    image.src = result.qr;
    image.hidden = false;
    status.textContent = '';
  } catch {
    if (generation === pairDialogGeneration) status.textContent = '二维码暂时不可用，可以打开下载页。';
  } finally {
    if (generation === pairDialogGeneration) open.disabled = false;
  }
}

function enableDesktopLinks() {
  const visible = Boolean(window.pywebview?.api);
  const toolboxNav = byId('toolboxNav');
  if (toolboxNav) toolboxNav.hidden = !visible;
  document.querySelectorAll('[data-android-guide]').forEach(button => {
    button.hidden = !visible;
    button.onclick = showAndroidGuide;
  });
  byId('openFeedback').hidden = !visible;
}

window.addEventListener('pywebviewready', enableDesktopLinks);
window.addEventListener('pywebviewready', () => { if (activePage === 'clipboard') refreshArchive(); });
window.addEventListener('focus', () => { if (activePage === 'clipboard') refreshArchive(); });

let archiveState, archiveDraft;
let archiveBusy = false, archiveStorageDirty = false, archiveStorageDraft;
const storageUsage = value => value < 1048576 ? (value / 1024).toFixed(1) + ' KB' : (value / 1048576).toFixed(1) + ' MB';
const archiveLabel = ([mods, key]) => [
  mods & 2 ? 'Ctrl' : '', mods & 1 ? 'Alt' : '', mods & 4 ? 'Shift' : '', key,
].filter(Boolean).join(' + ');

function renderArchive(state) {
  byId('clipboardArchive').hidden = !state.available;
  if (!state.available) return;
  archiveState = state;
  byId('archiveEnabled').checked = !!state.enabled;
  byId('archiveEnabled').disabled = archiveBusy || !!state.error || (!state.enabled && !state.windowsEnabled);
  byId('archiveWindows').hidden = !!state.windowsEnabled || !!state.error;
  for (const id of ['archiveView', 'archiveEdit', 'archiveBinding', 'archiveClear']) {
    byId(id).hidden = !!state.error;
  }
  if (state.error) {
    byId('archiveStatus').textContent = state.error;
    return;
  }
  if (state.storage) {
    if (!archiveStorageDirty) {
      byId('archiveDays').value = state.storage.days;
      byId('archiveImageLimit').value = state.storage.imageLimit;
    }
    byId('archiveUsage').textContent = '文字 ' + storageUsage(state.storage.textBytes) + ' · 图片 ' + storageUsage(state.storage.imageBytes);
  }
  byId('archiveBinding').textContent = archiveLabel([state.mods, state.key]);
  byId('archiveStatus').textContent = !state.windowsEnabled ? 'Windows 历史未开启。已保存的记录仍可查看。'
    : !state.enabled ? '开启后，跟随 Windows 剪贴板历史保存到本机。'
    : state.syncError || (!state.hotkeyReady ? '本地保存已开启。快捷键被占用，请修改。' : '正在跟随 Windows 剪贴板历史。');
}

async function refreshArchive() {
  if (!window.pywebview?.api || archiveBusy) return;
  try {
    const state = await bridge('get_clipboard_archive');
    if (!archiveBusy) renderArchive(state);
  } catch {
    renderArchive({available: true, error: '无法读取本地历史状态。'});
  }
}

async function changeArchive(action, value = null) {
  if (archiveBusy) return false;
  archiveBusy = true;
  byId('archiveEnabled').disabled = true;
  try {
    const state = await bridge('change_clipboard_archive', action, value);
    if (state.error) throw Error(state.error);
    if (typeof state.enabled === 'boolean') renderArchive({available: true, ...state});
    return state;
  } catch (error) {
    toast(error.message, true);
    return false;
  } finally {
    archiveBusy = false;
    if (archiveState) renderArchive(archiveState);
  }
}

byId('archiveEnabled').onchange = event => changeArchive('enable', event.target.checked);
byId('archiveWindows').onclick = () => changeArchive('settings');
byId('archiveView').onclick = () => changeArchive('view');
byId('archiveDays').onchange = byId('archiveImageLimit').oninput = () => { archiveStorageDirty = true; };
byId('archiveFolder').onclick = () => changeArchive('storage_folder');
const retentionDialog = byId('archiveRetentionDialog');
byId('archiveRetentionCancel').onclick = () => retentionDialog.close();

async function saveArchiveStorage(binding, confirmedCount) {
  const state = await changeArchive('storage', [...binding, confirmedCount]);
  if (!state) return;
  if (typeof state.pending === 'number') {
    if (state.pending === 0 && confirmedCount === null) {
      await saveArchiveStorage(binding, 0);
      return;
    }
    archiveStorageDraft = {binding, count: state.pending};
    byId('archiveRetentionMessage').textContent = '此设置将清理 ' + state.pending + ' 条本地记录。系统 Win + V 历史会保留。';
    if (!retentionDialog.open) retentionDialog.showModal();
    return;
  }
  archiveStorageDirty = false;
  renderArchive(archiveState);
  if (retentionDialog.open) retentionDialog.close();
  toast('已保存历史存储设置');
}

byId('archiveSaveStorage').onclick = () => {
  const limit = byId('archiveImageLimit');
  if (!limit.value || !limit.reportValidity()) return;
  saveArchiveStorage([Number(byId('archiveDays').value), Number(limit.value)], null);
};
byId('archiveRetentionConfirm').onclick = () => {
  if (archiveStorageDraft) saveArchiveStorage(archiveStorageDraft.binding, archiveStorageDraft.count);
};

byId('archiveClear').onclick = () => byId('archiveClearDialog').showModal();
byId('archiveKeep').onclick = () => byId('archiveClearDialog').close();
byId('archiveConfirmClear').onclick = async () => {
  if (await changeArchive('clear')) {
    byId('archiveClearDialog').close();
    toast('已清空本地剪贴板历史');
  }
};
const setArchiveDraft = binding => {
  archiveDraft = binding;
  byId('archiveCapture').textContent = archiveLabel(binding);
  byId('archiveShortcutMessage').textContent = '';
};
byId('archiveEdit').onclick = () => {
  setArchiveDraft([archiveState.mods, archiveState.key]);
  byId('archiveShortcutDialog').showModal();
  byId('archiveCapture').focus();
};
byId('archiveCancel').onclick = () => byId('archiveShortcutDialog').close();
byId('archiveReset').onclick = () => setArchiveDraft([7, 'V']);
byId('archiveCapture').onkeydown = event => {
  if (['Escape', 'Tab'].includes(event.key)) return;
  event.preventDefault();
  if (['Control', 'Alt', 'Shift', 'Meta'].includes(event.key)) return;
  if (event.metaKey || !(event.ctrlKey || event.altKey) || !/^Key[A-Z]$/.test(event.code)) {
    byId('archiveShortcutMessage').textContent = '请使用 Ctrl 或 Alt 搭配一个英文字母。';
    return;
  }
  const mods = (event.ctrlKey ? 2 : 0) | (event.altKey ? 1 : 0) | (event.shiftKey ? 4 : 0);
  setArchiveDraft([mods, event.code.slice(3)]);
};
byId('archiveSave').onclick = async () => {
  if (await changeArchive('shortcut', archiveDraft)) byId('archiveShortcutDialog').close();
};
enableDesktopLinks();
byId('backToPair').onclick = startPairing;
byId('openAndroidRelease').onclick = async () => {
  const dialogGeneration = pairDialogGeneration;
  try {
    const result = await bridge('open_android_download_page');
    if (!result.opened && dialogGeneration === pairDialogGeneration) byId('androidDownloadStatus').textContent = result.message;
  } catch {
    if (dialogGeneration === pairDialogGeneration) byId('androidDownloadStatus').textContent = '暂时无法打开 Android 下载页，请稍后重试。';
  }
};
byId('openFeedback').onclick = () => bridge('open_feedback_page').catch(() => toast('暂时无法打开 GitHub 反馈页。', true));


byId('completePair').onclick=()=>{closeDialog(byId('pairDialog'));byId('addHomeDevice').focus();};
byId('cancelRevoke').onclick=()=>closeDialog(byId('confirmDialog'));byId('confirmRevoke').onclick=async()=>{const device=pendingRevoke;if(!device||byId('confirmRevoke').disabled)return;const button=byId('confirmRevoke');button.disabled=true;try{await revokeAndConfirm(device.id);closeDialog(byId('confirmDialog'));toast('已撤销这台手机的授权');await queueRefresh('devices');}catch(e){toast(e.message,true);}finally{button.disabled=false;}};
byId('startupSwitch').onclick=async()=>{const button=byId('startupSwitch');button.disabled=true;try{if(settingsState.startup.state==='system_disabled'){await bridge('open_startup_settings');return;}await bridge('set_startup',!settingsState.startup.registered);await refresh();}catch(e){toast(e.message,true);}finally{button.disabled=false;}};
byId('removeStartup').onclick=async()=>{try{await bridge('set_startup',false);await refresh();toast('已移除登录启动项');}catch(e){toast(e.message,true);}};byId('systemStartup').onclick=()=>bridge('open_startup_settings').catch(e=>toast(e.message,true));
byId('notificationSwitch').onclick=async()=>{try{await bridge('set_notifications',!settingsState.preferences.notifications);await refresh();}catch(e){toast(e.message,true);}};
let copyqPathDirty = false;
byId('copyqPath').addEventListener('input', () => { copyqPathDirty = true; });
byId('saveSettings').onclick=async()=>{const b=byId('saveSettings');b.disabled=true;b.textContent='检查中…';try{const field=byId('copyqPath');const submitted=field.value;const r=await request('/api/settings',{copyqPath:submitted});if(field.value===submitted){field.value=r.copyqPath;copyqPathDirty=false;}await refresh();toast('CopyQ 路径已检查并保存');}catch(e){toast('设置未保存：'+e.message,true);}finally{b.disabled=false;b.textContent='检查并保存';}};
byId('authorizeFirewall').onclick=async()=>{const b=byId('authorizeFirewall');b.disabled=true;try{const result=await bridge('authorize_firewall');lanPairError='';await queueRefresh('health','settings');toast(result.message,!result.serviceReady);}catch{toast('无法启用局域网接收，请重试。',true);}finally{b.disabled=false;}};
byId('copyLanIp').onclick = async () => {
  const ip = receiverState?.ip;
  if (!ip) return;
  try {
    await navigator.clipboard.writeText(ip);
    toast('已复制局域网 IP');
  } catch {
    toast('复制失败，可选中地址手动复制。', true);
  }
};
byId('exportLogs').onclick = async () => {
  const button = byId('exportLogs');
  button.disabled = true;
  try {
    const result = await bridge('export_logs');
    if (result.saved) toast('日志已导出');
  } catch (error) {
    toast(error.message || '导出日志失败', true);
  } finally {
    button.disabled = false;
  }
};
byId('checkUpdates').onclick = async () => {
  const button = byId('checkUpdates');
  const status = byId('updateStatus');
  const notes = byId('updateNotes');
  const download = byId('openUpdatePage');
  const install = byId('installUpdate');
  button.disabled = true;
  status.hidden = false;
  status.textContent = '正在检查更新…';
  notes.hidden = true;
  download.hidden = true;
  install.hidden = true;
  try {
    const result = await bridge('check_for_updates');
    if (result.status === 'available') {
      status.textContent = '发现新版本 ' + result.version;
      notes.textContent = result.notes || '';
      notes.hidden = !result.notes;
      download.hidden = false;
      install.hidden = !result.canInstall;
    } else {
      status.textContent = ({
        current: '没有可用更新',
        unconfigured: '更新渠道尚未启用',
        error: result.message || '暂时无法检查更新'
      })[result.status] || '暂时无法检查更新';
    }
  } catch {
    status.textContent = '暂时无法检查更新，请稍后重试。';
  } finally {
    button.disabled = false;
  }
};
byId('installUpdate').onclick = async () => {
  const install = byId('installUpdate');
  const check = byId('checkUpdates');
  const status = byId('updateStatus');
  install.disabled = true;
  check.disabled = true;
  status.textContent = '正在下载，完成后将退出客户端并打开安装器…';
  try {
    const result = await bridge('install_update');
    status.textContent = result.started ? '已校验安装包，正在打开安装器…' : result.message;
  } catch {
    status.textContent = '未能启动更新，请重试或打开发布页。';
  } finally {
    install.disabled = false;
    check.disabled = false;
  }
};
byId('openUpdatePage').onclick = async () => {
  try { await bridge('open_update_page'); }
  catch (error) { toast(error.message || '无法打开下载页面', true); }
};
byId('openReceiveRoot').onclick = async () => {
  try { await openReceiveRoot(); }
  catch (error) { toast(error.message, true); }
};
byId('chooseReceiveDirectory').onclick = async () => {
  const button = byId('chooseReceiveDirectory');
  button.disabled = true;
  try {
    const result = await bridge('choose_receive_directory');
    if (result.changed) {
      byId('receiveDirectory').textContent = result.root;
      toast('接收目录已更改，新文件将保存到这里');
    }
  } catch (error) { toast(error.message, true); }
  finally { button.disabled = false; }
};
byId('retryState').onclick=()=>queueRefresh('health');
byId('retryReceipts').onclick=()=>queueRefresh('legacy');
if (desktopVisible) refresh();
