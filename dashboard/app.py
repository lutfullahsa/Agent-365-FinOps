import os
from datetime import datetime, timezone
import pandas as pd
import requests
import streamlit as st
from i18n import get_text

st.set_page_config(
    page_title="Agent365 FinOps Shield",
    page_icon="🛡️",
    layout="wide",
)

DEFAULT_API_URL = os.getenv("BACKEND_API_URL", "http://localhost:8000/api/v1")
DEFAULT_API_KEY = os.getenv("DEFAULT_DEMO_API_KEY", "a365_live_demo_key_9988776655")
CURRENT_PERIOD = datetime.now(timezone.utc).strftime("%Y-%m")

with st.sidebar:
    lang = st.selectbox("🌐 Language / Dil", options=["EN", "TR"], index=0)
    st.header(get_text(lang, "sidebar_header"))
    api_base_url = st.text_input(get_text(lang, "api_url_label"), value=DEFAULT_API_URL).rstrip("/")
    api_key = st.text_input(get_text(lang, "api_key_label"), value=DEFAULT_API_KEY, type="password")
    billing_period = st.text_input(get_text(lang, "billing_period_label"), value=CURRENT_PERIOD)

    headers = {"X-API-Key": api_key, "Content-Type": "application/json"}

    if st.button(get_text(lang, "scan_zombies_btn"), use_container_width=True):
        try:
            scan_res = requests.post(
                f"{api_base_url}/governance/scan-zombies",
                headers=headers,
                timeout=10,
            )
            scan_res.raise_for_status()
            flagged = scan_res.json()
            st.success(f"{get_text(lang, 'scan_zombies_ok')} {len(flagged)}")
        except Exception as exc:
            st.error(f"{get_text(lang, 'api_error')} {exc}")

st.title(f"🛡️ {get_text(lang, 'page_title')}")
st.caption(get_text(lang, "subtitle"))


def fetch_endpoint(path: str, params: dict | None = None):
    resp = requests.get(f"{api_base_url}{path}", headers=headers, params=params, timeout=10)
    resp.raise_for_status()
    return resp.json()


try:
    summary = fetch_endpoint("/reports/executive-summary", {"billing_period": billing_period})
    departments = fetch_endpoint("/departments", {"billing_period": billing_period})
    agents = fetch_endpoint("/agents", {"billing_period": billing_period})
    actions = fetch_endpoint("/governance/actions", {"billing_period": billing_period})
except Exception as exc:
    st.error(f"{get_text(lang, 'api_error')} {exc}")
    st.stop()

# KPI Kartları (Şema anahtarlarıyla tam uyumlu güvenli okuma)
total_spend = float(summary.get("total_spend_usd") or summary.get("total_period_spend_usd") or 0)
license_spend = float(summary.get("total_license_spend_usd") or summary.get("fixed_license_spend_usd") or 0)
token_spend = float(summary.get("total_token_spend_usd") or summary.get("variable_token_spend_usd") or 0)
zombie_savings = float(summary.get("potential_zombie_savings_usd") or summary.get("zombie_reclaimable_savings_usd") or 0)
active_cnt = summary.get("active_agents_count") or summary.get("active_agents") or 0
total_cnt = summary.get("total_agents_count") or summary.get("total_agents") or len(agents)

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric(get_text(lang, "kpi_total_spend"), f"${total_spend:,.2f}")
c2.metric(get_text(lang, "kpi_license_spend"), f"${license_spend:,.2f}")
c3.metric(get_text(lang, "kpi_token_spend"), f"${token_spend:,.2f}")
c4.metric(
    get_text(lang, "kpi_potential_savings"),
    f"${zombie_savings:,.2f}",
    delta=f"-${zombie_savings:,.2f}" if zombie_savings > 0 else None,
    delta_color="inverse",
)
c5.metric(
    get_text(lang, "kpi_active_agents"),
    f"{active_cnt} / {total_cnt}",
)

st.divider()

# Departman Bütçe vs Gerçekleşen Harcama Grafiği
if departments:
    st.subheader(get_text(lang, "dept_chart_title"))
    dept_df = pd.DataFrame(departments)
    spend_col = next(
        (c for c in ["current_period_spend_usd", "period_spend_usd", "actual_spend_usd", "total_spend_usd"] if c in dept_df.columns),
        None,
    )
    dept_df[get_text(lang, "dept_budget_col")] = dept_df["monthly_budget_usd"].astype(float)
    dept_df[get_text(lang, "dept_spend_col")] = dept_df[spend_col].astype(float) if spend_col else 0.0
    chart_df = dept_df.set_index("department_name")[
        [get_text(lang, "dept_budget_col"), get_text(lang, "dept_spend_col")]
    ]
    st.bar_chart(chart_df)
tab1, tab2, tab3 = st.tabs([
    get_text(lang, "tab_inventory"),
    get_text(lang, "tab_simulator"),
    get_text(lang, "tab_governance"),
])

with tab1:
    status_options = [get_text(lang, "all_statuses"), "ACTIVE", "ZOMBIE", "FROZEN", "RECLAIMED"]
    selected_status = st.selectbox(get_text(lang, "filter_status"), status_options)

    filtered_agents = (
        agents
        if selected_status == get_text(lang, "all_statuses")
        else [a for a in agents if a["status"] == selected_status]
    )

    if filtered_agents:
        agents_df = pd.DataFrame(filtered_agents)
        candidate_cols = [
            "agent_name", "platform", "environment", "billing_model",
            "status", "seat_count", "monthly_license_cost_usd",
            "current_period_token_spend_usd", "current_period_total_spend_usd",
            "period_token_spend_usd", "period_total_spend_usd", "owner_email"
        ]
        display_cols = [c for c in candidate_cols if c in agents_df.columns]
        st.dataframe(agents_df[display_cols], use_container_width=True)

        col_act1, col_act2 = st.columns(2)
        with col_act1:
            zombie_agents = [a for a in agents if a["status"] == "ZOMBIE"]
            if zombie_agents:
                target_zombie = st.selectbox(
                    "ZOMBIE Agents",
                    options=zombie_agents,
                    format_func=lambda x: f"{x['agent_name']} (${float(x['monthly_license_cost_usd']):,.2f}/mo)",
                )
                if st.button(get_text(lang, "reclaim_btn"), type="primary"):
                    r = requests.post(
                        f"{api_base_url}/agents/{target_zombie['id']}/reclaim",
                        headers=headers,
                        timeout=10,
                    )
                    r.raise_for_status()
                    st.success(get_text(lang, "action_success"))
                    st.rerun()

        with col_act2:
            frozen_agents = [a for a in agents if a["status"] == "FROZEN"]
            if frozen_agents:
                target_frozen = st.selectbox(
                    "FROZEN Agents",
                    options=frozen_agents,
                    format_func=lambda x: f"{x['agent_name']} ({x.get('frozen_reason') or 'Budget Limit'})",
                )
                if st.button(get_text(lang, "unfreeze_agent_btn")):
                    r = requests.post(
                        f"{api_base_url}/agents/{target_frozen['id']}/unfreeze",
                        headers=headers,
                        timeout=10,
                    )
                    r.raise_for_status()
                    st.success(get_text(lang, "action_success"))
                    st.rerun()

    frozen_depts = [d for d in departments if d.get("is_frozen")]
    if frozen_depts:
        st.warning(get_text(lang, "unfreeze_dept_header"))
        target_dept = st.selectbox(
            "Frozen Departments",
            options=frozen_depts,
            format_func=lambda d: f"{d['department_name']} ({d['department_code']})",
        )
        if st.button(get_text(lang, "unfreeze_dept_btn")):
            r = requests.post(
                f"{api_base_url}/departments/{target_dept['id']}/unfreeze",
                headers=headers,
                timeout=10,
            )
            r.raise_for_status()
            st.success(get_text(lang, "action_success"))
            st.rerun()

with tab2:
    st.subheader(get_text(lang, "sim_header"))
    active_or_frozen = [a for a in agents if a["status"] in ("ACTIVE", "ZOMBIE")]
    if active_or_frozen:
        with st.form("usage_sim_form"):
            sim_agent = st.selectbox(
                get_text(lang, "sim_select_agent"),
                options=active_or_frozen,
                format_func=lambda a: f"{a['agent_name']} [{a['platform']}] - {a['status']}",
            )
            sc1, sc2, sc3, sc4 = st.columns(4)
            p_tokens = sc1.number_input(get_text(lang, "sim_prompt_tokens"), min_value=0, value=15000, step=1000)
            c_tokens = sc2.number_input(get_text(lang, "sim_completion_tokens"), min_value=0, value=5000, step=500)
            calls = sc3.number_input(get_text(lang, "sim_api_calls"), min_value=1, value=25, step=5)
            cost_usd = sc4.number_input(get_text(lang, "sim_cost_usd"), min_value=0.0, value=120.0, step=10.0)
            submitted = st.form_submit_button(get_text(lang, "sim_submit_btn"))

            if submitted:
                payload = {
                    "agent_id": sim_agent["id"],
                    "billing_period": billing_period,
                    "prompt_tokens": int(p_tokens),
                    "completion_tokens": int(c_tokens),
                    "api_calls_count": int(calls),
                    "api_cost_usd": str(cost_usd),
                }
                resp = requests.post(f"{api_base_url}/usage", json=payload, headers=headers, timeout=10)
                if resp.status_code == 201:
                    data = resp.json()
                    alerts = data.get("triggered_alerts", [])
                    if alerts:
                        st.error(get_text(lang, "sim_alerts_title"))
                        for alert in alerts:
                            st.write(f"- **{alert}**")
                    else:
                        st.success(get_text(lang, "no_alerts"))
                else:
                    st.error(f"{resp.status_code}: {resp.text}")

with tab3:
    st.subheader(get_text(lang, "gov_header"))
    if actions:
        msg_col = "message_tr" if lang == "TR" else "message_en"
        gov_df = pd.DataFrame(actions)[
            ["created_at", "action_type", "severity", "estimated_monthly_savings_usd", msg_col]
        ]
        st.dataframe(gov_df, use_container_width=True)
