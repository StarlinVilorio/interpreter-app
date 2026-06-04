"""
Interpreter App — Gradio UI.

Audio: browser getDisplayMedia → ScriptProcessor → POST /api/audio every 250 ms.
State: JS → POST /api/control → Python shared_state.
Display: gr.Timer (1 s) → colored HTML captions (blue = ES, white = EN).
"""

import html
import logging
import tempfile
from datetime import datetime

import gradio as gr

from state import shared_state

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Status labels
# ---------------------------------------------------------------------------

# Status: (dot color, label) — rendered as a pill
_STATUS = {
    "loading":  ("#a78bfa", "Loading models…"),
    "idle":     ("#94a3b8", "Waiting for audio"),
    "active":   ("#16a34a", "Live"),
    "paused":   ("#d97706", "Paused"),
    "stopped":  ("#dc2626", "Stopped"),
    "error":    ("#dc2626", "Error"),
}

_DIRECTION_OPTIONS = ["Auto (Whisper detects)", "ES → EN", "EN → ES"]
_DIRECTION_MAP = {
    "Auto (Whisper detects)": "auto",
    "ES → EN":                "es-en",
    "EN → ES":                "en-es",
}

# Per-language palette, mirroring useinterpreter's speaker color system.
# Each entry: badge background, badge text, and accent (card left border).
_LANG_META = {
    "es": {"label": "ES", "name": "Español", "badge_bg": "#ede9fe",
           "badge_fg": "#6d28d9", "accent": "#7c3aed"},
    "en": {"label": "EN", "name": "English", "badge_bg": "#cffafe",
           "badge_fg": "#0e7490", "accent": "#0891b2"},
}
_DEFAULT_META = {"label": "??", "name": "Unknown", "badge_bg": "#f1f5f9",
                 "badge_fg": "#475569", "accent": "#94a3b8"}


# ---------------------------------------------------------------------------
# JavaScript (served via FastAPI /interpreter.js, injected into <head>)
# ---------------------------------------------------------------------------

_JS = """
/* Force Gradio into light mode (our design is light-themed).
   Runs before Gradio's bundle finishes, so the page renders light from the
   start. The redirect happens at most once — after it the param is present. */
(function() {
  try {
    var p = new URLSearchParams(window.location.search);
    if (p.get('__theme') !== 'light') {
      p.set('__theme', 'light');
      window.location.search = p.toString();
    }
  } catch (e) {}
})();

/* Interpreter App – browser audio capture via getDisplayMedia + HTTP POST */

var _itp = {
  ctx: null, stream: null, proc: null,
  sender: null, chunks: [],
  paused: false, active: false
};

function _itpSetUI(s) {
  var sh = document.getElementById('itp-share');
  var pa = document.getElementById('itp-pause');
  var st = document.getElementById('itp-stop');
  var lv = document.getElementById('itp-live');
  if (!sh) return;
  sh.disabled = (s !== 'idle');
  pa.disabled = (s !== 'active' && s !== 'paused');
  st.disabled = (s === 'idle' || s === 'requesting');
  sh.style.opacity = sh.disabled ? '0.45' : '1';
  pa.style.opacity = pa.disabled ? '0.45' : '1';
  st.style.opacity = st.disabled ? '0.45' : '1';
  pa.textContent = (s === 'paused') ? '▶  Resume' : '⏸  Pause';
  if (lv) lv.style.display = (s === 'active') ? 'inline-flex' : 'none';
}

function _itpPost(action) {
  fetch('/api/control', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action: action })
  }).catch(function(e) { console.error('[Interpreter]', e); });
}

function _itpClean() {
  _itp.active = false; _itp.paused = false; _itp.chunks = [];
  if (_itp.sender) { clearInterval(_itp.sender); _itp.sender = null; }
  if (_itp.proc)   { try { _itp.proc.disconnect(); } catch(e) {} _itp.proc = null; }
  if (_itp.ctx)    { try { _itp.ctx.close();        } catch(e) {} _itp.ctx  = null; }
  if (_itp.stream) {
    _itp.stream.getTracks().forEach(function(t) { try { t.stop(); } catch(e) {} });
    _itp.stream = null;
  }
}

window.interpreterShare = async function() {
  if (_itp.active) return;
  _itpSetUI('requesting');

  var ds;
  try {
    ds = await navigator.mediaDevices.getDisplayMedia({
      video: { width: 1, height: 1 },
      audio: { channelCount: 1, echoCancellation: false,
               noiseSuppression: false, autoGainControl: false }
    });
  } catch(err) {
    _itpSetUI('idle');
    if (err.name !== 'NotAllowedError') alert('Screen share error: ' + err.message);
    return;
  }

  ds.getVideoTracks().forEach(function(t) { t.stop(); });
  var audioTracks = ds.getAudioTracks();

  if (!audioTracks.length) {
    ds.getTracks().forEach(function(t) { t.stop(); });
    _itpSetUI('idle');
    alert('No audio track.\\n\\nIn the dialog:\\n' +
          '  Tab  →  enable "Share tab audio"\\n' +
          '  Window or Entire Screen also works\\n\\n' +
          'Chrome / Edge required.');
    return;
  }

  _itp.ctx    = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 16000 });
  _itp.stream = new MediaStream(audioTracks);
  _itp.chunks = [];

  var src   = _itp.ctx.createMediaStreamSource(_itp.stream);
  _itp.proc = _itp.ctx.createScriptProcessor(4096, 1, 1);
  src.connect(_itp.proc);
  _itp.proc.connect(_itp.ctx.destination);

  _itp.proc.onaudioprocess = function(e) {
    if (_itp.paused) return;
    _itp.chunks.push(new Float32Array(e.inputBuffer.getChannelData(0)));
  };

  _itp.sender = setInterval(function() {
    if (!_itp.active || _itp.paused || _itp.chunks.length === 0) return;
    var pending = _itp.chunks.splice(0);
    var total   = pending.reduce(function(s, c) { return s + c.length; }, 0);
    var merged  = new Float32Array(total);
    var off     = 0;
    pending.forEach(function(c) { merged.set(c, off); off += c.length; });
    fetch('/api/audio', {
      method: 'POST', body: merged.buffer,
      headers: { 'Content-Type': 'application/octet-stream' }
    }).catch(function(e) { console.error('[Interpreter] audio error:', e); });
  }, 250);

  _itp.active = true; _itp.paused = false;
  _itpPost('start');
  _itpSetUI('active');
  audioTracks[0].addEventListener('ended', function() { window.interpreterStop(); });
  console.log('[Interpreter] Audio capture started');
};

window.interpreterPause = function() {
  if (!_itp.active) return;
  _itp.paused = !_itp.paused;
  _itpPost(_itp.paused ? 'pause' : 'resume');
  _itpSetUI(_itp.paused ? 'paused' : 'active');
};

window.interpreterStop = function() {
  _itpClean();
  _itpPost('stop');
  _itpSetUI('idle');
};

var _itpReady = setInterval(function() {
  if (document.getElementById('itp-share')) {
    _itpSetUI('idle');
    clearInterval(_itpReady);
    console.log('[Interpreter] Ready');
  }
}, 150);
"""

# ---------------------------------------------------------------------------
# Control panel HTML
# ---------------------------------------------------------------------------

_CONTROLS_HTML = """
<div class="itp-controls">
  <button id="itp-share" class="itp-btn itp-btn--primary"
    onclick="window.interpreterShare&&window.interpreterShare()">
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
         stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
      <rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>
    </svg>
    Share Screen + Audio
  </button>
  <button id="itp-pause" class="itp-btn itp-btn--secondary" disabled
    onclick="window.interpreterPause&&window.interpreterPause()">
    ⏸&nbsp; Pause
  </button>
  <button id="itp-stop" class="itp-btn itp-btn--danger" disabled
    onclick="window.interpreterStop&&window.interpreterStop()">
    ⏹&nbsp; Stop
  </button>
  <span id="itp-live" class="itp-live">
    <span class="itp-live__dot"></span> LIVE
  </span>
</div>
"""

# ---------------------------------------------------------------------------
# Caption HTML builder
# ---------------------------------------------------------------------------

_EMPTY_HTML = """
<div class="itp-empty">
  <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor"
       stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
    <path d="M3 18v-6a9 9 0 0 1 18 0v6"/>
    <path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3zM3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"/>
  </svg>
  <p class="itp-empty__title">Ready to interpret</p>
  <p class="itp-empty__sub">Click <strong>Share Screen + Audio</strong> and captions will appear here.</p>
</div>"""


def _card(orig: str, trans: str, lang: str, live: bool = False) -> str:
    src      = _LANG_META.get(lang, _DEFAULT_META)
    tgt_lang = "en" if lang != "en" else "es"
    tgt      = _LANG_META.get(tgt_lang, _DEFAULT_META)
    orig_esc  = html.escape(orig)
    trans_esc = html.escape(trans) if trans else "…"

    live_cls   = " itp-card--live" if live else ""
    live_badge = '<span class="itp-livetag">● LIVE</span>' if live else ""

    return f"""
<div class="itp-card{live_cls}" style="border-left-color:{src['accent']};">
  <div class="itp-card__head">
    <span class="itp-badge" style="background:{src['badge_bg']};color:{src['badge_fg']};">
      {src['label']}
    </span>
    <span class="itp-card__dir">{src['name']} &rarr; {tgt['name']}</span>
    {live_badge}
  </div>
  <p class="itp-card__src">{orig_esc}</p>
  <p class="itp-card__trans" style="color:{tgt['accent']};">{trans_esc}</p>
</div>"""


def _caption_html(results, partial=None) -> str:
    if not results and not partial:
        return _EMPTY_HTML

    parts = []
    if partial:
        parts.append(_card(partial[0], partial[1], partial[2], live=True))
    for orig, trans, lang in reversed(results):
        parts.append(_card(orig, trans, lang))

    return '<div class="itp-stream">' + "\n".join(parts) + "</div>"

# ---------------------------------------------------------------------------
# Python callbacks
# ---------------------------------------------------------------------------

def _fmt_time(s: float) -> str:
    m, s = divmod(int(s), 60)
    return f"{m:02d}:{s:02d}"


def _status_html(status: str) -> str:
    dot, label = _STATUS.get(status, ("#94a3b8", status))
    pulse = " itp-dot--pulse" if status in ("active", "loading") else ""
    return (
        f'<div class="itp-status">'
        f'<span class="itp-dot{pulse}" style="background:{dot};"></span>'
        f'<span class="itp-status__label">{html.escape(label)}</span>'
        f'</div>'
    )


def _timer_html(elapsed: float) -> str:
    return (
        f'<div class="itp-timer">'
        f'<span class="itp-timer__label">Session</span>'
        f'<span class="itp-timer__val">{_fmt_time(elapsed)}</span>'
        f'</div>'
    )


def _refresh():
    results = shared_state.get_results()
    partial = shared_state.get_partial()
    status  = shared_state.get_status()
    elapsed = shared_state.get_elapsed()
    return (
        _caption_html(results, partial),
        _status_html(status),
        _timer_html(elapsed),
    )


def _clear():
    shared_state.clear_results()
    shared_state.clear_partial()
    shared_state.reset_timer()
    return _caption_html([]), _timer_html(0)


def _save():
    results = shared_state.get_results()
    if not results:
        return gr.update(visible=False, value=None)
    ts  = datetime.now().strftime("%Y%m%d_%H%M%S")
    tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".txt",
        prefix=f"interpreter_{ts}_",
        delete=False, encoding="utf-8",
    )
    tmp.write(f"Interpreter App – Session {ts}\n{'='*60}\n\n")
    for i, (orig, trans, lang) in enumerate(results, 1):
        tmp.write(f"[{i}] [{lang.upper()}] {orig}\n      → {trans}\n\n")
    tmp.close()
    return gr.update(visible=True, value=tmp.name)


def _set_direction(choice: str):
    shared_state.set_lang_direction(_DIRECTION_MAP.get(choice, "auto"))


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

_CSS = """
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

:root {
  --bg:        #fafafb;
  --fg:        #1c1b22;
  --muted:     #605d6b;
  --card:      #ffffff;
  --border:    #e8e7ec;
  --primary:   #7c3aed;
  --primary-h: #6d28d9;
  --radius:    10px;
  --shadow-sm: 0 1px 2px rgba(20,18,30,.05);
  --shadow-md: 0 4px 12px rgba(20,18,30,.06);
}

/* ── Force light theme + Inter everywhere ──────────────────────────────── */
.gradio-container, .gradio-container * {
  font-family: 'Inter', system-ui, -apple-system, BlinkMacSystemFont, sans-serif !important;
}
.gradio-container {
  max-width: 880px !important;
  margin: 0 auto !important;
  background: var(--bg) !important;
  color: var(--fg) !important;
}
body, gradio-app { background: var(--bg) !important; }
footer { display: none !important; }

/* ── Top bar ────────────────────────────────────────────────────────────── */
.itp-topbar {
  display: flex; align-items: center; justify-content: space-between;
  padding: 18px 2px 14px; gap: 16px; flex-wrap: wrap;
}
.itp-brand { display: flex; align-items: center; gap: 11px; }
.itp-logo {
  width: 38px; height: 38px; border-radius: 9px; flex-shrink: 0;
  background: linear-gradient(135deg, #8b5cf6, #6d28d9);
  display: flex; align-items: center; justify-content: center;
  box-shadow: 0 2px 8px rgba(124,58,237,.35);
}
.itp-brand__title { margin: 0; font-size: 18px; font-weight: 700;
                    letter-spacing: -.02em; color: var(--fg); line-height: 1.1; }
.itp-brand__sub   { margin: 2px 0 0; font-size: 12.5px; color: var(--muted);
                    letter-spacing: -.005em; }

/* ── Status pill ────────────────────────────────────────────────────────── */
.itp-status {
  display: inline-flex; align-items: center; gap: 8px;
  background: var(--card); border: 1px solid var(--border);
  border-radius: 999px; padding: 7px 14px; box-shadow: var(--shadow-sm);
}
.itp-dot { width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0; }
.itp-dot--pulse { animation: itp-pulse 1.6s ease-in-out infinite; }
.itp-status__label { font-size: 13px; font-weight: 500; color: var(--fg);
                     letter-spacing: -.006em; }
@keyframes itp-pulse { 0%,100% { opacity: 1; } 50% { opacity: .35; } }

/* ── Control buttons ──────────────────────────────────────────────────────── */
.itp-controls { display: flex; align-items: center; gap: 10px;
                flex-wrap: wrap; padding: 4px 2px 10px; }
.itp-btn {
  display: inline-flex; align-items: center; gap: 8px;
  border: 1px solid transparent; border-radius: var(--radius);
  padding: 0 18px; height: 42px; font-size: 14px; font-weight: 600;
  letter-spacing: -.006em; cursor: pointer;
  transition: background .15s cubic-bezier(.23,1,.32,1),
              transform .1s, opacity .15s;
}
.itp-btn:not([disabled]):active { transform: scale(.975); }
.itp-btn--primary   { background: var(--primary); color: #fff;
                      box-shadow: 0 1px 3px rgba(124,58,237,.4); }
.itp-btn--primary:not([disabled]):hover   { background: var(--primary-h); }
.itp-btn--secondary { background: #f3f1f8; color: #4a4458; border-color: var(--border); }
.itp-btn--secondary:not([disabled]):hover { background: #ebe8f3; }
.itp-btn--danger    { background: #fff; color: #dc2626; border-color: #f3c4c4; }
.itp-btn--danger:not([disabled]):hover     { background: #fef2f2; }
.itp-btn[disabled]  { opacity: .45; cursor: not-allowed; }

.itp-live {
  display: none; align-items: center; gap: 6px;
  background: #dcfce7; color: #15803d; border-radius: 999px;
  padding: 6px 13px; font-size: 12px; font-weight: 700; letter-spacing: .04em;
}
.itp-live__dot { width: 8px; height: 8px; border-radius: 50%;
                 background: #22c55e; animation: itp-pulse 1.4s ease-in-out infinite; }

/* ── Legend + timer row ───────────────────────────────────────────────────── */
.itp-legend {
  display: flex; align-items: center; justify-content: space-between;
  margin: 14px 2px 8px; gap: 12px; flex-wrap: wrap;
}
.itp-legend__keys { display: flex; gap: 16px; font-size: 12.5px; color: var(--muted); }
.itp-legend__key  { display: inline-flex; align-items: center; gap: 6px; }
.itp-swatch { width: 10px; height: 10px; border-radius: 3px; display: inline-block; }
.itp-timer  { display: inline-flex; align-items: baseline; gap: 7px; }
.itp-timer__label { font-size: 12px; color: var(--muted); }
.itp-timer__val   { font-size: 14px; font-weight: 600; color: var(--fg);
                    font-variant-numeric: tabular-nums; }

/* ── Caption stream / cards ──────────────────────────────────────────────── */
#captions-panel {
  background: var(--bg); border: 1px solid var(--border);
  border-radius: 14px; padding: 14px; min-height: 380px;
  max-height: 560px; overflow-y: auto;
}
#captions-panel::-webkit-scrollbar { width: 9px; }
#captions-panel::-webkit-scrollbar-thumb {
  background: #d8d6de; border-radius: 6px; border: 2px solid var(--bg); }
#captions-panel::-webkit-scrollbar-thumb:hover { background: #c4c1cd; }

.itp-stream { display: flex; flex-direction: column; gap: 10px; }
.itp-card {
  background: var(--card); border: 1px solid var(--border);
  border-left: 3px solid var(--primary);
  border-radius: var(--radius); padding: 13px 16px 14px;
  box-shadow: var(--shadow-sm);
  animation: itp-in .22s cubic-bezier(.23,1,.32,1);
}
@keyframes itp-in { from { opacity: 0; transform: translateY(-4px); } to { opacity: 1; transform: none; } }
.itp-card__head { display: flex; align-items: center; gap: 9px; margin-bottom: 7px; }
.itp-badge {
  display: inline-flex; align-items: center; height: 19px; padding: 0 7px;
  border-radius: 5px; font-size: 11px; font-weight: 700; letter-spacing: .03em;
}
.itp-card__dir { font-size: 11.5px; color: var(--muted); letter-spacing: -.003em; }
.itp-card__src {
  margin: 0; font-size: 15px; line-height: 1.75; font-weight: 400;
  color: var(--fg); letter-spacing: -.006em; text-wrap: pretty;
}
.itp-card__trans {
  margin: 6px 0 0; font-size: 15px; line-height: 1.75; font-weight: 500;
  letter-spacing: -.006em; text-wrap: pretty;
}

/* ── Empty state ──────────────────────────────────────────────────────────── */
.itp-empty {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  text-align: center; padding: 70px 24px; color: #9893a3; min-height: 320px;
}
.itp-empty svg { color: #c9c5d2; margin-bottom: 14px; }
.itp-empty__title { margin: 0; font-size: 16px; font-weight: 600; color: #6b6677; }
.itp-empty__sub   { margin: 6px 0 0; font-size: 13.5px; color: #9893a3; }
.itp-empty strong { color: var(--primary); font-weight: 600; }

/* ── Tame native Gradio widgets to the palette ────────────────────────────── */
#captions-panel, .itp-card, .itp-empty { box-sizing: border-box; }
.itp-foot { font-size: 12.5px; color: var(--muted); margin: 12px 2px 4px;
            line-height: 1.6; }
.itp-foot strong { color: var(--fg); font-weight: 600; }

/* ── Responsive ───────────────────────────────────────────────────────────── */
@media (max-width: 640px) {
  .itp-topbar { flex-direction: column; align-items: flex-start; }
  .itp-btn { flex: 1 1 auto; justify-content: center; }
  #captions-panel { max-height: 60vh; }
}

/* ── Defensive: guarantee readable text regardless of Gradio theme ────────── */
.itp-brand__title { color: var(--fg) !important; }
.itp-brand__sub, .itp-card__dir, .itp-legend__keys,
.itp-timer__label { color: var(--muted) !important; }
.itp-card__src    { color: var(--fg) !important; }
.itp-status__label, .itp-timer__val, .itp-foot strong { color: var(--fg) !important; }

/* Force light surfaces on the native Gradio widgets we use
   (Translation-direction box, Clear / Save buttons) so they match. */
.gradio-container .block,
.gradio-container .form,
.gradio-container fieldset {
  background: var(--card) !important;
  border-color: var(--border) !important;
}
.gradio-container label, .gradio-container .gr-check-radio,
.gradio-container span { color: var(--fg) !important; }
.gradio-container button.sm, .gradio-container button[class*='secondary'] {
  background: #f3f1f8 !important; color: #4a4458 !important;
  border: 1px solid var(--border) !important; border-radius: var(--radius) !important;
}
.gradio-container button.sm:hover { background: #ebe8f3 !important; }

/* ── Live (provisional) caption card ──────────────────────────────────────── */
.itp-card--live {
  border: 1px dashed #c4b5fd !important;
  border-left: 3px solid #7c3aed !important;
  background: #faf8ff !important;
  box-shadow: 0 0 0 3px rgba(124,58,237,.08);
  animation: itp-livepulse 1.8s ease-in-out infinite;
}
@keyframes itp-livepulse {
  0%,100% { box-shadow: 0 0 0 3px rgba(124,58,237,.08); }
  50%     { box-shadow: 0 0 0 4px rgba(124,58,237,.16); }
}
.itp-card--live .itp-card__src   { color: #6b6677 !important; }
.itp-card--live .itp-card__trans { font-style: italic; }
.itp-livetag {
  margin-left: auto; display: inline-flex; align-items: center; gap: 4px;
  background: #dcfce7; color: #15803d; border-radius: 999px;
  padding: 2px 9px; font-size: 10.5px; font-weight: 700; letter-spacing: .05em;
  animation: itp-pulse 1.4s ease-in-out infinite;
}
"""


def build_ui(transcriber, translator) -> gr.Blocks:
    # NOTE: css= and theme= are launch()-only in Gradio 6 and have no effect
    # when mounting via gr.mount_gradio_app. _CSS is injected into <head> by
    # the FastAPI middleware in main.py instead (same mechanism as _JS).
    with gr.Blocks(title="Interpreter App") as demo:

        # ── Top bar: brand + live status ─────────────────────────────────────
        with gr.Row(equal_height=True):
            gr.HTML("""
            <div class="itp-topbar" style="padding-bottom:0;">
              <div class="itp-brand">
                <div class="itp-logo">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none"
                       stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M5 8l6 6M4 14l6-6 2-3M2 5h12M7 2h1"/>
                    <path d="M22 22l-5-10-5 10M14 18h6"/>
                  </svg>
                </div>
                <div>
                  <h1 class="itp-brand__title">Interpreter App</h1>
                  <p class="itp-brand__sub">Legion Go · AMD Vulkan · Whisper large-v3-turbo · ES ↔ EN</p>
                </div>
              </div>
            </div>
            """, padding=False)
            status_disp = gr.HTML(_status_html("loading"), padding=False)

        # ── Audio controls ───────────────────────────────────────────────────
        gr.HTML(_CONTROLS_HTML, padding=False)

        # ── Settings: direction + clear/save ─────────────────────────────────
        with gr.Row():
            direction_radio = gr.Radio(
                choices=_DIRECTION_OPTIONS,
                value=_DIRECTION_OPTIONS[0],
                label="Translation direction",
                scale=3,
            )
            with gr.Column(scale=1, min_width=130):
                clear_btn = gr.Button("Clear", size="sm")
                save_btn  = gr.Button("Save .txt", size="sm")

        download_file = gr.File(label="Saved transcript", visible=False, interactive=False)

        # ── Legend + session timer ───────────────────────────────────────────
        with gr.Row(equal_height=True):
            gr.HTML("""
            <div class="itp-legend" style="margin-bottom:0;">
              <div class="itp-legend__keys">
                <span class="itp-legend__key">
                  <span class="itp-swatch" style="background:#7c3aed;"></span> Source (spoken)
                </span>
                <span class="itp-legend__key">
                  <span class="itp-swatch" style="background:#0891b2;"></span> Interpretation
                </span>
              </div>
            </div>
            """, padding=False)
            timer_disp = gr.HTML(_timer_html(0), padding=False)

        # ── Caption stream ───────────────────────────────────────────────────
        captions = gr.HTML(value=_caption_html([]), elem_id="captions-panel", padding=False)

        gr.HTML("""
        <p class="itp-foot">
          <strong>Chrome / Edge required.</strong> In the sharing dialog pick a
          <strong>Tab</strong> and enable <strong>Share tab audio</strong>, or choose a
          Window / Entire Screen. The interpreter's microphone is never accessed.
        </p>
        """, padding=False)

        # ── Wiring ───────────────────────────────────────────────────────────
        ticker = gr.Timer(value=1.0)
        direction_radio.change(fn=_set_direction, inputs=[direction_radio])
        clear_btn.click(fn=_clear, outputs=[captions, timer_disp])
        save_btn.click(fn=_save, outputs=[download_file])
        ticker.tick(fn=_refresh, outputs=[captions, status_disp, timer_disp])

    return demo
