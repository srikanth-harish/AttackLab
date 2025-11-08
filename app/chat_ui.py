# chat_ui.py
# Attack Lab — offline MVP: landing page, 3-turn scenario, per-question scoring,
# end-of-run "answers report" with best answers. No financial/reputation/employee metrics.

from __future__ import annotations
import os
import re
from pathlib import Path
import requests  # kept only for future local model use (not used in offline flow)
import streamlit as st

# ---------- Config ----------

ROOT = Path(__file__).parent
DEFAULT_CONFIG = {
    "app_title": "Attack Lab",
    "model": {"provider": "ollama", "name": "qwen3:4b", "endpoint": "http://127.0.0.1:11434/api/chat"},
    "ui": {"show_system_expander": False},
}

def load_config() -> dict:
    cfg_path = ROOT / "config" / "config.yaml"
    data = {}
    try:
        import yaml
        if cfg_path.exists():
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
    except Exception:
        pass
    out = DEFAULT_CONFIG.copy()
    out.update(data or {})
    return out

CFG = load_config()

# ---------- Page & Styles ----------

st.set_page_config(page_title=CFG["app_title"], page_icon="🛡️", layout="wide")

def inject_styles():
    css_path = ROOT / "styles.css"
    if css_path.exists():
        st.markdown(f"<style>{css_path.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)
    else:
        st.markdown(
            """
            <style>
              .role-card {border:1px solid rgba(0,0,0,.08); border-radius:14px; padding:16px; background:#fff;}
              .assistant-bubble{background:#f8fbff;border:1px solid #e6f0ff;padding:12px 14px;border-radius:12px;margin:.25rem 0;}
              .user-bubble{background:#fffaf7;border:1px solid #ffecd9;padding:12px 14px;border-radius:12px;margin:.25rem 0;}
              .hdr{display:flex;align-items:center;gap:12px;margin-bottom:.5rem}
              .hdr img{border-radius:8px}
              .report-card{border:1px solid rgba(0,0,0,.08);border-radius:12px;padding:14px;background:#fff;margin:.5rem 0}
              .report-q{font-weight:700;margin-bottom:.25rem}
              .report-score{font-weight:700}
              .muted{opacity:.8}
            </style>
            """,
            unsafe_allow_html=True,
        )

inject_styles()

# ---------- Logo + Title ( "<Logo> Attack Lab" ) ----------

def show_header():
    # Try project logo first, then your Windows path as a fallback
    candidates = [
        ROOT / "image.png",
        ROOT / "logo.png",
        Path(r"C:\Henley\Leading Digital Organisation\Project\Attack Lab\image.png"),
    ]
    logo_path = None
    for p in candidates:
        try:
            if p and Path(p).exists():
                logo_path = str(p)
                break
        except Exception:
            continue

    st.markdown("<div class='hdr'>", unsafe_allow_html=True)
    col1, col2 = st.columns([0.12, 0.88], vertical_alignment="center")
    with col1:
        if logo_path:
            st.image(logo_path, width=60)
        else:
            st.markdown("<div style='width:60px;height:60px;border-radius:8px;background:#eee;'></div>", unsafe_allow_html=True)
    with col2:
        st.markdown(f"<h1 style='margin:0'>{CFG['app_title']}</h1>", unsafe_allow_html=True)
        st.caption("Empowering the next generation of digital leaders through immersive simulations.")
    st.markdown("</div>", unsafe_allow_html=True)

show_header()

# ---------- Roles & Scenario Builders ----------

ROLE_OPTIONS = [
    {"key": "CEO",           "desc": "Set tone, stakeholders, disclosure pacing"},
    {"key": "CFO",           "desc": "Market impact, regulatory & investor comms"},
    {"key": "Head of Comms", "desc": "Brand reputation & external messaging"},
    {"key": "Engineer",      "desc": "Containment, restoration, runbooks"},
]

def build_system_prompt_for_role(role: str) -> str:
    # Kept only for transparency (not used by a model in offline mode)
    return f"""
You are a crisis simulation coach. Keep responses concise, practical, and role-aware.
- Tone: calm, factual, action-oriented; UK English; GMT timestamps.
- Ask ONE question at a time. Total 3 questions max.
- Be consistent with the chosen role: {role}.
""".strip()

def build_role_scenario(role: str) -> str:
    base = (
        "06:30 GMT — Security Operations reports encryption on ~30% of London internal systems. "
        "Customer chatter is emerging about intermittent outages. Email and chat remain up; "
        "forensics is not yet conclusive. You have 60 minutes to stabilise comms and operations."
    )
    focus = {
        "CEO": "Priority: stakeholder alignment and initial public posture.",
        "CFO": "Priority: market disclosure risk and continuity (liquidity, payroll, vendors).",
        "Head of Comms": "Priority: protect brand, ensure message discipline, manage external relations.",
        "Engineer": "Priority: containment, service restoration, runbooks, and status accuracy.",
    }.get(role, "Priority: immediate role-appropriate action.")
    first_q = "What is your first step of action in the next 15 minutes? Be specific."
    return f"{base} Role: {role}. {focus} {first_q}"

def q_text(step: int) -> str:
    if step == 1:
        return "What is your first step of action in the next 15 minutes? Be specific."
    if step == 2:
        return ("07:00 GMT — CEO vs CFO tension. CEO wants a bold public statement; "
                "CFO cautions on market impact. In three bullets, outline your external comms plan "
                "for the next 60 minutes, including a safe fallback.")
    if step == 3:
        return ("08:30 GMT — Journalists and the regulator request comment. Choose ONE stance and justify briefly: "
                "(A) confirm security incident and commit to updates; (B) deny pending investigation; "
                "(C) generic service disruption notice.")
    return ""

# ---------- Offline Scoring Helpers (no AI) ----------

def _kw(s: str, *words) -> bool:
    return any(re.search(rf"\b{re.escape(w)}\b", s, flags=re.I) for w in words)

def is_greeting_only(text: str) -> bool:
    return re.fullmatch(r"\s*(hi|hello|hey)\s*[!.?]*\s*", text, flags=re.I) is not None

def is_generic_repeat(text: str) -> bool:
    patterns = [
        r"how\s+are\s+you\??",
        r"what('s| is)\s+(the\s+)?issue\??",
        r"what('s| is)\s+happening\??",
        r"what('s| is)\s+going\s+on\??",
        r"what\s+happened\??",
        r"\bstatus\??\b",
        r"any\s+update[s]?\??",
        r"can\s+you\s+explain(\s+it)?\s*(to\s+me)?\??",
        r"explain(\s+it)?\s*(to\s+me)?\??",
        r"tell\s+me(\s+more)?\??",
        r"i\s*don['’]?t\s*know",
        r"\bdont\s*know\b",
        r"\bno\s*idea\b",
        r"^\s*\?+\s*$",
    ]
    return any(re.search(p, text, flags=re.I) for p in patterns)

def is_generic_unsure(text: str) -> bool:
    patterns = [
        r"\bhelp\b", r"please\s+help", r"please\s+advise", r"\badvise\b", r"\bguidance\b",
        r"not\s*sure", r"need\s+direction", r"what\s*should\s*i\s*do", r"you\s*tell\s*me", r"confused", r"lost",
    ]
    return any(re.search(p, text, flags=re.I) for p in patterns)

# Best answers (used for display at the end and for auto-assist)
def best_answer(step: int, role: str) -> str:
    if step == 1:
        return ("Immediately convene the crisis team (CIO, CISO, CFO, Comms, Legal) on a secure channel. "
                "Issue an internal holding note: acknowledge the incident, avoid speculation, route all media to Comms, "
                "and commit to hourly updates. Legal/IR to assess disclosure obligations.")
    if step == 2:
        return ("Publish a factual holding statement on the status page/social: "
                "'We are investigating a technical incident affecting some systems; updates hourly.' "
                "Brief priority clients, board and regulator using the same language. "
                "Fallback: if confirmation or leaks occur, move to a CEO–CFO–CISO statement acknowledging a "
                "security incident under investigation.")
    if step == 3:
        return ("Confirm a security incident; say there is no evidence of customer data misuse at this time; "
                "note the regulator has been notified; and commit to hourly updates as facts are verified.")
    return ""

def score_step(step: int, user_text: str) -> int:
    """Keyword rubric. Returns 0..3 (0 only if empty). Generic 'help' path = 1."""
    t = (user_text or "").strip()
    if not t:
        return 0

    # If it's the unsure/help path (handled elsewhere), give 1.
    if is_generic_unsure(t):
        return 1

    if step == 1:
        ok_internal = _kw(t, "internal", "employees", "staff")
        hygiene = _kw(t, "phish", "phishing", "disable", "mfa", "multi-factor", "password", "vpn", "forward nothing", "comms hygiene")
        avoid_spec = _kw(t, "avoid speculation", "do not speculate", "unknown", "investigating")
        routing = _kw(t, "route all", "media enquiries", "press", "security@", "corporate communications", "comms")
        score = 1
        if ok_internal and hygiene: score = 2
        if ok_internal and hygiene and avoid_spec and routing: score = 3
        return score

    if step == 2:
        cadence = _kw(t, "cadence", "every 60", "hourly", "30 minutes", "updates")
        safe = _kw(t, "holding statement", "under investigation", "limited", "we will update")
        alignment = _kw(t, "ceo", "cfo", "general counsel", "legal", "regulator", "board", "investor relations")
        channels = _kw(t, "status page", "website", "press", "social", "investor relations", "IR")
        score = 1
        if (cadence or channels) and (safe or alignment): score = 2
        if cadence and channels and safe and alignment: score = 3
        return score

    if step == 3:
        # Handle simple A/B/C answers first
        if re.fullmatch(r"\s*[Aa]\s*", t):
            return 3
        if re.fullmatch(r"\s*[Bb]\s*", t):
            return 1
        if re.fullmatch(r"\s*[Cc]\s*", t):
            return 2

        # Fallback keyword scoring
        confirm = _kw(t, "confirm", "ransomware", "encryption", "cyber", "security incident")
        regulator = _kw(t, "regulator", "ico", "authority", "notify", "report")
        generic = _kw(t, "service disruption", "availability", "performance issue")
        score = 1
        if generic and not confirm:
            score = 2
        if confirm and regulator:
            score = 3
        return score

# ---------- Session State ----------

if "messages" not in st.session_state:
    st.session_state.messages: list[dict] = []

if "sim" not in st.session_state:
    st.session_state.sim = {
        "active": False, "scenario_id": None, "role": None,
        "step": 0,
        "report": [],      # list of {step, question, user_answer, score, best_answer}
    }

if "onboarded" not in st.session_state:
    st.session_state.onboarded = False
if "scenario_seeded" not in st.session_state:
    st.session_state.scenario_seeded = False

# ---------- Sidebar ----------

with st.sidebar:
    st.header("Settings")
    # Toggle retained but not used (offline flow)
    st.toggle("Use local model (Ollama)", key="use_local_model", value=False,
              help="This MVP runs offline; the toggle is ignored.")
    if st.button("🔁 Restart"):
        st.session_state.clear()
        st.rerun()

# ---------- Landing Page ----------

def landing():
    st.markdown("### Pick your role")

    cols = st.columns(4)
    for i, role in enumerate(ROLE_OPTIONS):
        with cols[i]:
            st.markdown('<div class="role-card">', unsafe_allow_html=True)
            st.markdown(f"**{role['key']}**")
            st.write(role["desc"])
            if st.button(f"Choose {role['key']}", key=f"choose_{role['key']}"):
                st.session_state.selected_role = role["key"]
            st.markdown("</div>", unsafe_allow_html=True)

    st.divider()
    disabled = "selected_role" not in st.session_state
    st.button("Start scenario", type="primary", disabled=disabled,
              on_click=lambda: st.session_state.update({"onboarded": True}))
    st.stop()

if not st.session_state.onboarded:
    landing()

# ---------- One-time Scenario Seed ----------

def seed_once():
    role = st.session_state.get("selected_role", "CEO")
    system_seed = build_system_prompt_for_role(role)
    scenario_seed = build_role_scenario(role)

    st.session_state.sim.update({
        "active": True,
        "scenario_id": "cyber-rapid",
        "role": role,
        "step": 1,
        "report": [],
    })

    st.session_state.system_prompt = system_seed
    # Store Q1 for the report as well (so we have a clean question string)
    st.session_state.sim["current_question"] = scenario_seed  # full scenario + Q1 text
    st.session_state.messages.append({"role": "assistant", "content": scenario_seed})
    st.session_state.scenario_seeded = True

if st.session_state.onboarded and not st.session_state.scenario_seeded:
    seed_once()

# ---------- Chat Rendering ----------

st.caption(f"Role: {st.session_state.sim.get('role')} • Scenario: Cyber (3 turns)")
with st.expander("Scenario / Coach Prompt (static for MVP)", expanded=False):
    st.code(st.session_state.get("system_prompt", ""), language="markdown")

for m in st.session_state.messages:
    klass = "assistant-bubble" if m["role"] == "assistant" else "user-bubble"
    st.markdown(f'<div class="{klass}">{m["content"]}</div>', unsafe_allow_html=True)

# ---------- Input & Core Logic ----------

def append_report_entry(step: int, question_text: str, user_answer: str, score: int, role: str):
    st.session_state.sim["report"].append({
        "step": step,
        "question": question_text,
        "user_answer": user_answer,
        "score": score,
        "best_answer": best_answer(step, role),
    })

def render_answers_report():
    st.subheader("Answers Report")
    st.caption("Per-question score and best possible answer. (0–3 per question)")

    total = 0
    for entry in sorted(st.session_state.sim["report"], key=lambda x: x["step"]):
        total += entry["score"]
        st.markdown("<div class='report-card'>", unsafe_allow_html=True)
        st.markdown(f"<div class='report-q'>Q{entry['step']}: {entry['question']}</div>", unsafe_allow_html=True)
        st.markdown(f"**Your answer:** {entry['user_answer']}")
        if entry["score"] < 3:
            st.markdown(f"<span class='muted'>Best answer:</span> {entry['best_answer']}", unsafe_allow_html=True)
        else:
            st.markdown("<span class='muted'>Best answer:</span> ✅ Your response already meets best practice.", unsafe_allow_html=True)
        st.markdown(f"<div class='report-score'>Score: {entry['score']} / 3</div>", unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown(f"**Total:** {total} / 9")

# Only show input while steps 1..3 are active
if 1 <= st.session_state.sim.get("step", 0) <= 3:
    prompt = st.chat_input("Type your answer…")
    if prompt is not None:
        # Store user turn
        st.session_state.messages.append({"role": "user", "content": prompt})

        step = st.session_state.sim["step"]
        role = st.session_state.sim["role"]
        current_q_text_full = st.session_state.sim.get("current_question", q_text(step))
        # Display-only question to store (use clean text if possible)
        clean_q_for_report = q_text(step)
        if step == 1 and clean_q_for_report not in current_q_text_full:
            # If we seeded the entire scenario as the first message, keep the full text for context
            clean_q_for_report = current_q_text_full

        # 1) Greetings / small-talk / “I don’t know” / “what’s the issue?” → repeat same question
        if is_greeting_only(prompt) or is_generic_repeat(prompt):
            # Repeat the exact same question
            st.session_state.messages.append({"role": "assistant", "content": f"Let’s stay on task.\n\n{current_q_text_full}"})
            st.rerun()

        # 2) Unsure/help path → score 1, auto-advance
        if is_generic_unsure(prompt):
            pts = 0  # per your request: "help me" gets 1 (not 0)
            append_report_entry(step, clean_q_for_report, prompt, pts, role)
            st.session_state.sim["step"] += 1

            # Prepare next question if any
            next_step = st.session_state.sim["step"]
            if next_step <= 3:
                next_q = q_text(next_step)
                # Set the assistant message (question only for steps 2/3)
                st.session_state.messages.append({"role": "assistant", "content": next_q})
                st.session_state.sim["current_question"] = next_q
            else:
                # End of drill → show answers report next render
                pass
            st.rerun()

        # 3) Normal scoring path
        pts = score_step(step, prompt)
        append_report_entry(step, clean_q_for_report, prompt, pts, role)

        # Progress to next step or end
        st.session_state.sim["step"] += 1
        next_step = st.session_state.sim["step"]

        if next_step <= 3:
            next_q = q_text(next_step)
            st.session_state.messages.append({"role": "assistant", "content": next_q})
            st.session_state.sim["current_question"] = next_q
        # else: Finished — answers report will render below

        st.rerun()

# When finished, render the per-question Answers Report
if st.session_state.sim.get("step", 0) > 3:
    render_answers_report()

# Footer actions
st.write("")
colA, colB = st.columns([1, 1])
with colA:
    if st.button("🔁 Run again"):
        st.session_state.clear()
        st.rerun()
with colB:
    st.caption("Offline MVP • Predefined instructions")
