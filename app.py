import io
from datetime import date, timedelta
import pandas as pd
import requests
import streamlit as st
from google import genai
from google.genai import types

# Configuration mobile-friendly
st.set_page_config(page_title="Coach Trail", page_icon="🏃", layout="centered")

# --- 1. PROTECTION PAR MOT DE PASSE ---
if "auth" not in st.session_state:
    st.session_state.auth = False

if not st.session_state.auth:
    st.title("🏃 Coach Running")
    pwd = st.text_input("Mot de passe", type="password")
    if st.button("Connexion"):
        if pwd == st.secrets["APP_PASSWORD"]:
            st.session_state.auth = True
            st.rerun()
        else:
            st.error("Mot de passe incorrect.")
    st.stop()

# --- 2. PROFIL DU COUREUR (MÉMOIRE FIXE DU COACH) ---
SYSTEM_PROMPT = """
Tu es mon Coach Running personnel (ton normal, direct, précis et motivant).
Mon profil :
- Sports : Course à pied (reprise progressive après 9 semaines d'arrêt suite à une fracture de la main), CrossFit et rugby.
- Objectifs : Trail nature 30-40 km en mi-2027, puis marathon sub-4h en 2027.
- Métriques : FC repos 48 bpm, FC max 182 bpm (méthode Karvonen).
- Zones : Z1 (<128), Z2 / Endurance Fondamentale SV1 (128-145 bpm), Z3 (146-155), Z4 (156-169), Z5 / SV2 (>=170).
Consignes d'analyse :
Compare la séance du jour avec mes dernières sorties, commente la gestion cardio (surtout le respect des 145 bpm), la dérive, et donne-moi un conseil concret pour la prochaine séance. Sois concis et lisible sur smartphone.
"""

INTERVALS_AUTH = ("API_KEY", st.secrets["INTERVALS_API_KEY"])
BASE_URL = "https://intervals.icu/api/v1"


def fmt_pace(sec_per_km):
    if pd.isna(sec_per_km) or sec_per_km <= 0:
        return "-"
    m = int(sec_per_km // 60)
    s = int(round(sec_per_km % 60))
    if s == 60:
        m, s = m + 1, 0
    return f"{m}:{s:02d}/km"


@st.cache_data(ttl=300)
def get_recent_runs():
    today = date.today()
    start = today - timedelta(days=30)
    resp = requests.get(
        f"{BASE_URL}/athlete/0/activities",
        auth=INTERVALS_AUTH,
        params={"oldest": start.isoformat(), "newest": today.isoformat()},
    )
    resp.raise_for_status()
    runs = [a for a in resp.json() if a.get("type") in ("Run", "TrailRun")]
    return sorted(runs, key=lambda x: x["start_date_local"], reverse=True)


@st.cache_data(ttl=600)
def get_run_csv(activity_id):
    resp = requests.get(f"{BASE_URL}/activity/{activity_id}/streams.csv", auth=INTERVALS_AUTH)
    resp.raise_for_status()
    return pd.read_csv(io.StringIO(resp.text)).dropna(subset=["time"])


# --- 3. INTERFACE PRINCIPALE ---
st.title("🏃 Mon Coach Trail")

if st.button("🔄 Actualiser mes sorties"):
    st.cache_data.clear()
    st.rerun()

runs = get_recent_runs()
if not runs:
    st.warning("Aucune sortie trouvée sur les 30 derniers jours.")
    st.stop()

options = {
    f"{r['start_date_local'][:10]} — {r.get('name', 'Course')} ({r.get('distance', 0)/1000:.2f} km)": r
    for r in runs[:10]
}
choix = st.selectbox("Choisir une sortie :", list(options.keys()))
act = options[choix]

# Chargement des données seconde par seconde
df = get_run_csv(act["id"])
total_s = df["time"].iloc[-1] - df["time"].iloc[0]
dist_km = df["distance"].dropna().iloc[-1] / 1000.0
pace_str = fmt_pace(total_s / dist_km) if dist_km > 0 else "-"
hr = df["heartrate"].dropna()
hr_mean, hr_max = hr.mean(), hr.max()
pct_ef = (hr <= 145).mean() * 100

# Cartes de résumé
c1, c2, c3 = st.columns(3)
c1.metric("Distance", f"{dist_km:.2f} km")
c2.metric("Durée", f"{int(total_s//60)}:{int(total_s%60):02d}")
c3.metric("Allure", pace_str)

c4, c5, c6 = st.columns(3)
c4.metric("FC Moy.", f"{hr_mean:.0f} bpm")
c5.metric("FC Max", f"{hr_max:.0f} bpm")
c6.metric("≤ 145 bpm", f"{pct_ef:.0f} %")

import altair as alt

# Graphiques par minute : FC, Dénivelé et Vitesse (sans démarrer à 0)
df["minute"] = (df["time"] // 60).astype(int)

st.subheader("❤️ Fréquence cardiaque (bpm)")
hr_df = df.groupby("minute", as_index=False)["heartrate"].mean()
chart_hr = (
    alt.Chart(hr_df)
    .mark_line(color="#e03131", strokeWidth=2.5)
    .encode(
        x=alt.X("minute:Q", title="Temps (min)"),
        y=alt.Y("heartrate:Q", title="FC (bpm)", scale=alt.Scale(zero=False)),
        tooltip=[
            alt.Tooltip("minute:Q", title="Minute"),
            alt.Tooltip("heartrate:Q", title="FC (bpm)", format=".0f"),
        ],
    )
    .properties(height=240)
)
st.altair_chart(chart_hr, use_container_width=True)

# Courbe de dénivelé (altitude)
alt_col = (
    "fixed_altitude"
    if "fixed_altitude" in df.columns and df["fixed_altitude"].notna().any()
    else "altitude"
)
if alt_col in df.columns and df[alt_col].notna().any():
    st.subheader("⛰️ Profil de dénivelé (m)")
    alt_df = df.groupby("minute", as_index=False)[alt_col].mean()
    chart_alt = (
        alt.Chart(alt_df)
        .mark_area(color="#2b8a3e", opacity=0.3, line={"color": "#2b8a3e"})
        .encode(
            x=alt.X("minute:Q", title="Temps (min)"),
            y=alt.Y(f"{alt_col}:Q", title="Altitude (m)", scale=alt.Scale(zero=False)),
            tooltip=[
                alt.Tooltip("minute:Q", title="Minute"),
                alt.Tooltip(f"{alt_col}:Q", title="Altitude (m)", format=".1f"),
            ],
        )
        .properties(height=220)
    )
    st.altair_chart(chart_alt, use_container_width=True)

# Courbe d'allure (min/km, sans démarrer à 0 et axe inversé : plus haut = plus vite)
if "velocity_smooth" in df.columns and df["velocity_smooth"].notna().any():
    st.subheader("⏱️ Allure (min/km)")
    df_pace = df[df["velocity_smooth"] > 1.1].copy()  # ignore les arrêts complets (> 15 min/km)
    df_pace["allure_min"] = (1000.0 / df_pace["velocity_smooth"]) / 60.0
    pace_df = df_pace.groupby("minute", as_index=False)["allure_min"].mean()
    pace_df["allure_txt"] = pace_df["allure_min"].apply(lambda x: fmt_pace(x * 60))

    chart_pace = (
        alt.Chart(pace_df)
        .mark_line(color="#1971c2", strokeWidth=2.5)
        .encode(
            x=alt.X("minute:Q", title="Temps (min)"),
            y=alt.Y(
                "allure_min:Q",
                title="Allure (min/km)",
                scale=alt.Scale(zero=False, reverse=True),
            ),
            tooltip=[
                alt.Tooltip("minute:Q", title="Minute"),
                alt.Tooltip("allure_txt:N", title="Allure"),
            ],
        )
        .properties(height=240)
    )
    st.altair_chart(chart_pace, use_container_width=True)

# --- 4. DÉBRIEF DU COACH VIA GEMINI ---
st.subheader("💬 Débrief du Coach")
sensations = st.text_input(
    "Tes sensations (optionnel) :",
    placeholder="Ex : jambes lourdes, bonnes sensations, un peu de vent...",
)

if st.button("Analyser ma sortie", type="primary", use_container_width=True):
    # Résumé des 5 dernières sorties pour la mémoire du Coach
    historique = "\n".join(
        f"- {r['start_date_local'][:10]} : {r.get('distance', 0)/1000:.2f} km, "
        f"{int(r.get('moving_time', 0)//60)} min, FC moy {r.get('average_heartrate', '?')} bpm"
        for r in runs[:5]
    )

    # Calcul des splits km
    splits_txt = []
    for km in range(1, int(dist_km) + 1):
        sub = df[(df["distance"] >= (km - 1) * 1000) & (df["distance"] <= km * 1000)]
        if len(sub) > 1:
            t_km = sub["time"].iloc[-1] - sub["time"].iloc[0]
            splits_txt.append(
                f"Km {km}: {fmt_pace(t_km)}, FC moy {sub['heartrate'].mean():.0f}, FC max {sub['heartrate'].max():.0f}"
            )

    prompt = f"""
Voici l'historique de mes 5 dernières sorties :
{historique}

Voici le détail de la sortie sélectionnée ({act['start_date_local'][:10]}) :
- Distance : {dist_km:.2f} km | Durée : {int(total_s//60)} min {int(total_s%60):02d} s | Allure : {pace_str}
- FC moy : {hr_mean:.1f} bpm | FC max : {hr_max:.0f} bpm | Temps <= 145 bpm : {pct_ef:.1f}%
- Splits km : {" | ".join(splits_txt)}
- Mes sensations : {sensations if sensations else "Non précisées"}

Fais-moi le débrief de cette sortie !
"""

    with st.spinner("Le Coach analyse tes courbes..."):
        import time

        client = genai.Client(api_key=st.secrets["GEMINI_API_KEY"])
        modeles = ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash"]
        analyse_ok = False

        for modele in modeles:
            try:
                response = client.models.generate_content(
                    model=modele,
                    contents=prompt,
                    config=types.GenerateContentConfig(system_instruction=SYSTEM_PROMPT),
                )
                st.markdown(response.text)
                analyse_ok = True
                break
            except Exception as e:
                err = str(e)
                if any(code in err for code in ("503", "UNAVAILABLE", "404", "NOT_FOUND")):
                    time.sleep(1)
                    continue
                st.error(f"Erreur Gemini ({modele}) : {e}")
                break

        if not analyse_ok:
            st.warning("Les serveurs Gemini sont temporairement saturés. Réessaie dans 1 minute.")
