'use strict';

const API = {
  status: '/api/status',
  history: '/api/history?limit=100',
  analytics: '/api/analytics',
  advisor: '/api/ai/overview',
  alerts: '/api/alerts'
};

const byId = (id) => document.getElementById(id);
let dashboardRefreshing = false;
let historyLoading = false;

function setText(id, value) {
  const element = byId(id);
  if (element) element.textContent = value;
}

function updateClock() {
  setText('clock', new Date().toLocaleTimeString('en-GB', { hour12: false }));
}

function formatUptime(value) {
  if (!value || typeof value !== 'object') return '--';
  return `${value.days ?? 0}d ${String(value.hours ?? 0).padStart(2, '0')}h ${String(value.minutes ?? 0).padStart(2, '0')}m`;
}

function prettyUnit(unit) {
  const value = String(unit || 'unknown').toLowerCase();
  if (['percent', 'pct', '%'].includes(value)) return '%';
  if (['ppm', 'mg/l', 'mgl'].includes(value)) return 'ppm';
  if (['adc', 'raw', 'raw_adc'].includes(value)) return 'ADC';
  return value === 'unknown' ? 'unverified' : unit;
}

function displayValue(value) {
  if (value === null || value === undefined || value === '') return '--';
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric.toLocaleString(undefined, { maximumFractionDigits: 2 }) : '--';
}

function formatTime(value) {
  if (!value) return '--';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '--' : date.toLocaleString();
}

async function fetchJSON(url) {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 8000);
  try {
    const response = await fetch(url, { cache: 'no-store', headers: { Accept: 'application/json' }, signal: controller.signal });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.error || `${url} returned HTTP ${response.status}`);
    return body;
  } finally {
    window.clearTimeout(timeout);
  }
}

function setConnectionState(online) {
  const chip = byId('server-chip');
  const pulse = byId('sidebar-pulse');
  if (chip) chip.classList.toggle('is-offline', !online);
  if (pulse) pulse.classList.toggle('is-offline', !online);
  setText('server-status', online ? 'SYSTEM ONLINE' : 'SERVER ERROR');
  setText('sidebar-status', online ? 'Online' : 'Offline');
}

async function updateSystemStatus() {
  try {
    const data = await fetchJSON(API.status);
    setConnectionState(data.server === 'online');
    setText('pi-uptime', formatUptime(data.pi_uptime));
    setText('app-uptime', formatUptime(data.app_uptime));

    const controllerOnline = data.esp32 === 'connected';
    setText('esp-status', controllerOnline ? 'ONLINE' : 'OFFLINE');
    setText('esp-label', controllerOnline
      ? `Last sensor message ${data.sensor_age_seconds ?? 0}s ago`
      : 'No recent controller message');
    const espFoot = byId('esp-foot');
    if (espFoot) {
      espFoot.className = `card-foot ${controllerOnline ? 'good' : 'warning'}`;
      espFoot.innerHTML = `CONTROLLER <b>${controllerOnline ? 'CONNECTED' : 'WAITING'}</b>`;
    }

    const dbOnline = data.database === 'connected';
    setText('database-status', dbOnline ? 'CONNECTED' : 'ERROR');
    setText('database-label', dbOnline ? 'SQLite sensor history' : 'Unable to read local database');
    const dbFoot = byId('database-foot');
    if (dbFoot) {
      dbFoot.className = `card-foot ${dbOnline ? 'good' : 'warning'}`;
      dbFoot.innerHTML = `STORAGE <b>${dbOnline ? 'AVAILABLE' : 'CHECK'}</b>`;
    }

    setText('tds-value', displayValue(data.tds));
    setText('tds-unit', prettyUnit(data.tds_unit));
    setText('water-value', displayValue(data.water_level));
    setText('water-unit', prettyUnit(data.water_level_unit));
    setText('tds-caption', data.tds === null ? 'No TDS value received' : `Received from ${data.source || 'sensor'} feed`);
    setText('water-caption', data.water_level === null ? 'No water-level value received' : `Received from ${data.source || 'sensor'} feed`);
    setText('tds-updated', formatTime(data.last_sensor_update));
    setText('water-updated', formatTime(data.last_sensor_update));
    setText('last-updated', `SERVER UPDATED · ${formatTime(data.last_updated)}`);

    const waterUnit = prettyUnit(data.water_level_unit);
    const fill = byId('water-fill');
    if (fill) {
      const validPercent = waterUnit === '%' && Number.isFinite(Number(data.water_level)) && Number(data.water_level) >= 0 && Number(data.water_level) <= 100;
      fill.style.width = validPercent ? `${Number(data.water_level)}%` : '0%';
      fill.classList.toggle('is-unverified', !validPercent);
    }
  } catch (error) {
    console.error('KADS status update failed:', error);
    setConnectionState(false);
    setText('esp-status', 'UNKNOWN');
    setText('esp-label', 'Status endpoint unavailable');
  }
}

function createCell(value, className = '') {
  const cell = document.createElement('td');
  if (className) cell.className = className;
  cell.textContent = value === null || value === undefined || value === '' ? '--' : String(value);
  return cell;
}

function renderHistory(readings) {
  const container = byId('history-table-container');
  if (!container) return;
  if (!Array.isArray(readings) || readings.length === 0) {
    container.innerHTML = '<div class="empty-state">No sensor readings have been saved yet. The table will populate when the ESP32 sends data.</div>';
    return;
  }

  const table = document.createElement('table');
  table.className = 'history-table';
  const head = document.createElement('thead');
  const headerRow = document.createElement('tr');
  ['Timestamp', 'TDS', 'Water level', 'Source'].forEach((label) => {
    const th = document.createElement('th');
    th.textContent = label;
    headerRow.appendChild(th);
  });
  head.appendChild(headerRow);
  table.appendChild(head);

  const body = document.createElement('tbody');
  [...readings].reverse().forEach((reading) => {
    const row = document.createElement('tr');
    row.appendChild(createCell(formatTime(reading.timestamp)));
    row.appendChild(createCell(`${displayValue(reading.tds)} ${prettyUnit(reading.tds_unit)}`));
    row.appendChild(createCell(`${displayValue(reading.water_level)} ${prettyUnit(reading.water_level_unit)}`));
    row.appendChild(createCell(reading.source || 'unknown', 'source-cell'));
    body.appendChild(row);
  });
  table.appendChild(body);
  container.replaceChildren(table);
  setText('history-caption', `Showing ${readings.length} of the latest saved records`);
}

async function loadHistory() {
  if (historyLoading) return;
  historyLoading = true;
  const button = byId('load-history');
  if (button) button.disabled = true;
  try {
    const data = await fetchJSON(API.history);
    renderHistory(data.readings || []);
    setText('history-count', Number(data.count || 0).toLocaleString());
    setText('history-status', 'DATABASE CONNECTED');
  } catch (error) {
    console.error('KADS history load failed:', error);
    setText('history-status', 'DATABASE ERROR');
    const container = byId('history-table-container');
    if (container) container.innerHTML = '<div class="empty-state error-state">Could not load history. Check that the Flask server and SQLite database are running.</div>';
  } finally {
    historyLoading = false;
    if (button) button.disabled = false;
  }
}

async function updateAnalytics() {
  try {
    const data = await fetchJSON(API.analytics);
    const summary = data.summary || {};
    const tds = summary.tds || {};
    const water = summary.water_level || {};
    setText('history-count', Number(data.count || 0).toLocaleString());
    setText('avg-tds', displayValue(tds.average));
    setText('avg-water', displayValue(water.average));
    setText('avg-tds-unit', `Average of ${tds.count || 0} readings`);
    setText('avg-water-unit', `Average of ${water.count || 0} readings`);
  } catch (error) {
    console.error('KADS analytics update failed:', error);
    setText('history-status', 'ANALYTICS ERROR');
  }
}

function renderAdvisor(data) {
  setText('ai-title', data.title || 'Analysis available');
  setText('ai-analysis', data.analysis || 'No analysis message was returned.');
  const severity = String(data.severity || 'info').toLowerCase();
  const pill = byId('ai-severity');
  if (pill) {
    pill.textContent = severity.replace('_', ' ').toUpperCase();
    pill.className = `severity-pill ${severity}`;
  }

  const checks = byId('ai-checks');
  if (checks) {
    checks.replaceChildren();
    (data.checks || []).forEach((check) => {
      const item = document.createElement('article');
      item.className = `advisor-check ${check.severity || 'info'}`;
      const marker = document.createElement('span');
      marker.className = 'check-marker';
      marker.textContent = check.severity === 'critical' ? '!' : check.severity === 'warning' ? '!' : '✓';
      const copy = document.createElement('div');
      const title = document.createElement('strong');
      title.textContent = check.title || 'Sensor observation';
      const message = document.createElement('p');
      message.textContent = check.message || '';
      copy.append(title, message);
      item.append(marker, copy);
      checks.appendChild(item);
    });
    if (!checks.children.length) checks.innerHTML = '<div class="empty-state compact">No checks to show yet.</div>';
  }

  const recommendations = byId('ai-recommendations');
  if (recommendations) {
    recommendations.replaceChildren();
    (data.recommendations || []).forEach((recommendation, index) => {
      const item = document.createElement('div');
      item.className = 'recommendation-item';
      const number = document.createElement('span');
      number.className = 'recommendation-number';
      number.textContent = String(index + 1).padStart(2, '0');
      const text = document.createElement('p');
      text.textContent = recommendation;
      item.append(number, text);
      recommendations.appendChild(item);
    });
    if (!recommendations.children.length) {
      const message = document.createElement('p');
      message.className = 'muted';
      message.textContent = 'No further action has been suggested from the available readings.';
      recommendations.appendChild(message);
    }
  }
}

async function updateAdvisor() {
  try {
    const data = await fetchJSON(API.advisor);
    renderAdvisor(data);
  } catch (error) {
    console.error('KADS AI advisor update failed:', error);
    setText('ai-title', 'Advisor temporarily unavailable');
    setText('ai-analysis', 'The advisor endpoint could not be reached. Sensor monitoring and stored history may still be available.');
    const pill = byId('ai-severity');
    if (pill) { pill.textContent = 'ERROR'; pill.className = 'severity-pill warning'; }
  }
}

function renderAlerts(alerts) {
  const container = byId('alert-list');
  if (!container) return;
  container.replaceChildren();
  if (!Array.isArray(alerts) || alerts.length === 0) {
    container.innerHTML = '<div class="empty-state">All quiet. No current alerts or recorded system events.</div>';
    setText('alerts-count', 'NO ACTIVE ALERTS');
    return;
  }
  alerts.forEach((alert) => {
    const card = document.createElement('article');
    card.className = `alert-row ${alert.severity || 'info'}`;
    const icon = document.createElement('span');
    icon.className = 'alert-mark';
    icon.textContent = alert.severity === 'critical' ? '!' : alert.severity === 'warning' ? '!' : '·';
    const content = document.createElement('div');
    content.className = 'alert-content';
    const title = document.createElement('strong');
    title.textContent = alert.title || 'System event';
    const message = document.createElement('p');
    message.textContent = alert.message || '';
    content.append(title, message);
    const meta = document.createElement('time');
    meta.textContent = formatTime(alert.timestamp);
    card.append(icon, content, meta);
    container.appendChild(card);
  });
  setText('alerts-count', `${alerts.length} ITEM${alerts.length === 1 ? '' : 'S'}`);
}

async function updateAlerts() {
  try {
    const data = await fetchJSON(API.alerts);
    renderAlerts(data.alerts || []);
  } catch (error) {
    console.error('KADS alerts update failed:', error);
    const container = byId('alert-list');
    if (container) container.innerHTML = '<div class="empty-state error-state">Unable to load alerts and events.</div>';
  }
}

async function refreshDashboard() {
  if (dashboardRefreshing) return;
  dashboardRefreshing = true;
  try {
    await Promise.all([updateSystemStatus(), updateAnalytics(), updateAdvisor(), updateAlerts()]);
  } finally {
    dashboardRefreshing = false;
  }
}

function initialiseNavigation() {
  const links = Array.from(document.querySelectorAll('.nav-link'));
  links.forEach((link) => {
    link.addEventListener('click', () => {
      links.forEach((item) => item.classList.toggle('active', item === link));
    });
  });
}

function initialise() {
  updateClock();
  window.setInterval(updateClock, 1000);
  initialiseNavigation();
  const refreshButton = byId('load-history');
  if (refreshButton) refreshButton.addEventListener('click', loadHistory);
  refreshDashboard();
  loadHistory();
  window.setInterval(refreshDashboard, 5000);
  window.setInterval(loadHistory, 20000);
  console.info('KADS AI dashboard ready.');
}

document.addEventListener('DOMContentLoaded', initialise);
