"""
Chronic disease risk calculator - Stage 3 chatbot
TFM

Run with:  streamlit run app.py

Needs in this folder: stage2_engine.py, A1_Base.csv, A2_County.csv, B_RR.csv,
stage1_models.pkl. If any is missing the app shows a red banner and runs on
demo numbers instead.

All category strings below are verified against B_RR.csv.
"""

import math

import streamlit as st
import plotly.graph_objects as go

st.set_page_config(page_title="Risk calculator", layout="centered")

# ---------------------------------------------------------------- constants

COUNTIES = [
    "Alameda", "Alpine", "Amador", "Butte", "Calaveras", "Colusa", "Contra Costa",
    "Del Norte", "El Dorado", "Fresno", "Glenn", "Humboldt", "Imperial", "Inyo",
    "Kern", "Kings", "Lake", "Lassen", "Los Angeles", "Madera", "Marin", "Mariposa",
    "Mendocino", "Merced", "Modoc", "Mono", "Monterey", "Napa", "Nevada", "Orange",
    "Placer", "Plumas", "Riverside", "Sacramento", "San Benito", "San Bernardino",
    "San Diego", "San Francisco", "San Joaquin", "San Luis Obispo", "San Mateo",
    "Santa Barbara", "Santa Clara", "Santa Cruz", "Shasta", "Sierra", "Siskiyou",
    "Solano", "Sonoma", "Stanislaus", "Sutter", "Tehama", "Trinity", "Tulare",
    "Tuolumne", "Ventura", "Yolo", "Yuba",
]

# keys match the Condition column in B_RR.csv
CONDITIONS = {
    "Type 2 diabetes": "Type 2 diabetes",
    "Hypertension": "High blood pressure",
    "Coronary Heart Disease": "Heart disease",
    "Stroke": "Stroke",
}

COL_NOW = "Chance you have it today"
COL_FUTURE = "If you don't have it yet: chance of developing it in 10 years"

# Factor name in B_RR.csv -> what the person sees
DISPLAY = {
    "Smoking": "Smoking",
    "BMI": "Weight",
    "Physical activity": "Exercise",
    "Sleep": "Sleep",
    "Alcohol consumption": "Alcohol",
    "Diet": "Sugary drinks",
    "Family history": "Family history",
    "Pregnancy complications": "Pregnancy history",
    "Working hours": "Work hours",
    "Shift work": "Night shifts",
    "Depression": "Mood",
    "Sleep apnea": "Sleep apnea",
    "Coffee consumption": "Coffee",
    "Sodium intake": "Salt",
    "Social isolation": "Loneliness",
    "Cannabis consumption": "Cannabis",
    "Education": "Education",
}

N_STEPS = 4

# ------------------------------------------------------------ binning rules
# Every string returned here is verified against the Category column of
# B_RR.csv. A mismatch does not error, it silently returns 1.0.


def bmi_from_height_weight(height_cm, weight_kg):
    if not height_cm or not weight_kg:
        return None
    return weight_kg / ((height_cm / 100) ** 2)


def bmi_to_category(bmi):
    if bmi is None:
        return None
    if bmi < 18.5:
        return "Underweight"
    if bmi < 25:
        return "Normal"
    if bmi < 30:
        return "Overweight"
    if bmi < 35:
        return "Obese I"
    return "Obese II+"

    # BMI scale shown on the first screen: (label, lower, upper, color, % of US adults)
# Shares from NHANES 2017-2018 (NCHS Health E-Stats 2020); Obese I/II split approximated
BMI_BANDS = [
    ("Underweight", 15.0, 18.5, "#9ecae1", 1.6),
    ("Normal",      18.5, 25.0, "#74c476", 25.3),
    ("Overweight",  25.0, 30.0, "#fed976", 30.7),
    ("Obese I",     30.0, 35.0, "#fd8d3c", 21.0),
    ("Obese II",    35.0, 40.0, "#e6550d", 12.2),
    ("Obese III",   40.0, 45.0, "#a63603", 9.2),
]


def bmi_band(bmi):
    # Name of the BMI band, with obesity split into I, II and III for display
    for label, lo, hi, _, _ in BMI_BANDS:
        if bmi < hi:
            return label
    return "Obese III"


def bmi_percentile(bmi):
    # Share of US adults with a lower BMI, interpolating inside each band
    below = 0.0
    for _, lo, hi, _, share in BMI_BANDS:
        if bmi >= hi and hi != 45.0:
            below += share
            continue
        top = 60.0 if hi == 45.0 else hi
        frac = (min(bmi, top) - lo) / (top - lo)
        return max(1.0, min(99.0, below + share * max(0.0, frac)))
    return 99.0


def bmi_scale(bmi):
    # Colored BMI scale with a dot where the person sits
    fig = go.Figure()
    for label, lo, hi, color, share in BMI_BANDS:
        fig.add_shape(type="rect", x0=lo, x1=hi, y0=0, y1=1, layer="below",
                      fillcolor=color, line=dict(color="white", width=2))
        fig.add_annotation(x=(lo + hi) / 2, y=-0.35, text=f"<b>{label}</b>",
                           showarrow=False, font=dict(size=11))
        fig.add_annotation(x=(lo + hi) / 2, y=-0.8, text=f"{share:.0f}% of adults",
                           showarrow=False, font=dict(size=10, color="grey"))
    x = min(max(bmi, 15.3), 44.7)
    fig.add_trace(go.Scatter(
        x=[x], y=[0.5], mode="markers+text", text=[f"You: {bmi:.1f}"],
        textposition="top center", textfont=dict(size=13, color="black"),
        marker=dict(size=20, color="black", line=dict(color="white", width=3)),
        hoverinfo="skip"))
    fig.update_xaxes(range=[15, 45], tickvals=[18.5, 25, 30, 35, 40],
                     showgrid=False, zeroline=False, side="top", fixedrange=True)
    fig.update_yaxes(range=[-1.1, 1.8], visible=False, fixedrange=True)
    fig.update_layout(height=200, showlegend=False, plot_bgcolor="white",
                      margin=dict(t=30, b=0, l=10, r=10))
    return fig


def activity_to_category(minutes_per_week):
    """Minutes of moderate activity -> MET-min/week at 4 METs."""
    if minutes_per_week is None:
        return None
    met_min = minutes_per_week * 4
    if met_min < 600:
        return "Low"
    if met_min < 4000:
        return "Moderate"
    return "High"


def sleep_to_category(hours):
    if hours is None:
        return None
    if hours < 7:
        return "Short"
    if hours <= 8:
        return "Normal"
    return "Long"


def alcohol_to_category(drinks_per_week):
    if drinks_per_week is None:
        return None
    per_day = drinks_per_week / 7
    if per_day == 0:
        return "None"
    if per_day < 3:
        return "Moderate"
    return "Heavy"


def diet_to_category(servings_per_day):
    """Sugary drinks. The factor is called Diet in B_RR.csv."""
    if servings_per_day is None:
        return None
    if servings_per_day == 0:
        return "None/rarely"
    if servings_per_day <= 1:
        return "Moderate"
    return "High"


def coffee_to_category(cups_per_day):
    if cups_per_day is None:
        return None
    if cups_per_day < 2:
        return "None/rare"
    if cups_per_day <= 3:
        return "Moderate"
    return "High"


def workhours_to_category(hours):
    if hours is None:
        return None
    if hours <= 40:
        return "Standard"
    if hours <= 54:
        return "Long"
    return "Very long"


def family_to_category(answer):
    """UI wording -> B_RR labels."""
    return {"Nobody": "None",
            "One of them": "One",
            "Two or more": "Two or more"}.get(answer)


def age_to_band(age):
    if age < 35:
        return "18-34"
    if age < 50:
        return "35-49"
    if age < 65:
        return "50-64"
    return "65+"


# --------------------------------------------------------------- state


def init_state():
    if "step" not in st.session_state:
        st.session_state.step = 0
    if "a" not in st.session_state:
        st.session_state.a = {}


def goto(n):
    st.session_state.step = n
    st.rerun()


# --------------------------------------------------------- profile builder


def build_profile(a):
    """Raw answers -> the dict the Stage 2 engine expects.

    Keys are the Factor names from B_RR.csv. Optional answers are pre-filled
    with the most common category, so None only appears if a value is missing.
    """
    bmi = bmi_from_height_weight(a.get("height_cm"), a.get("weight_kg"))

    profile = {
        # stratifiers
        "age_band": age_to_band(a["age"]),
        "sex": a["sex"],
        "race": a["race"],
        "county": a["county"],
        # required
        "Smoking": a.get("smoking"),
        "BMI": bmi_to_category(bmi),
        "Physical activity": activity_to_category(a.get("activity_min")),
        "Education": a.get("education"),
        # family history, one answer per condition
        "Family history": {c: family_to_category(a.get(f"fam_{c}"))
                           for c in CONDITIONS},
        # female branch
        "Pregnancy complications": (
            {"Type 2 diabetes": a.get("preg_gdm"), "Hypertension": a.get("preg_htn"),
             "Coronary Heart Disease": a.get("preg_htn"), "Stroke": a.get("preg_htn")}
            if a.get("sex") == "Female" else None),
        # optional
        "Sleep": sleep_to_category(a.get("sleep_hours")),
        "Sleep apnea": a.get("sleep_apnea"),
        "Alcohol consumption": alcohol_to_category(a.get("drinks_week")),
        "Diet": diet_to_category(a.get("ssb_day")),
        "Coffee consumption": coffee_to_category(a.get("coffee_day")),
        "Sodium intake": a.get("salt"),
        "Depression": a.get("depression"),
        "Shift work": a.get("shift_work"),
        "Working hours": workhours_to_category(a.get("work_hours")),
        "Social isolation": a.get("isolation"),
        "Cannabis consumption": a.get("cannabis"),
    }
    return {k: v for k, v in profile.items() if v is not None}, bmi


def stage1_features(a, bmi):
    """The six Stage 1 predictors, in training column order."""
    # Codes match stage1_datacleaning: smoking 0 never / 1 former / 2 current,
    # fin_strain 0 almost never ... 3 very often, binaries 1 = yes
    smoking_code = {"Never": 0, "Former": 1, "Current": 2}
    strain_code = {"Almost never": 0, "Now and then": 1,
                   "Fairly often": 2, "Very often": 3}
    return {
        "smoking": smoking_code.get(a.get("smoking"), 0),
        "bmi": bmi,
        "activity": 1 if (a.get("activity_min") or 0) >= 150 else 0,
        "binge": 1 if a.get("binge") == "Yes" else 0,
        "insured": 1 if a.get("insured") == "Yes" else 0,
        "fin_strain": strain_code.get(a.get("fin_strain"), 0),
    }


# ------------------------------------------------------- contribution split


def contribution_shares(breakdown):
    """RRs multiply, so decompose on the log scale: log R = sum(log RR).

    Reference factors sit at RR 1.0 -> log 0 -> no slice.
    Protective factors come out negative and are reported separately.
    """
    logs = {f: math.log(rr) for f, rr in breakdown.items() if rr and rr > 0}
    up = {f: v for f, v in logs.items() if v > 0.001}
    down = {f: rr for f, rr in breakdown.items() if rr and rr < 0.999}
    total = sum(up.values())
    shares = {DISPLAY.get(f, f): v / total for f, v in up.items()} if total else {}
    return dict(sorted(shares.items(), key=lambda x: -x[1])), down


def build_slices(breakdown, cutoff=0.03):
    """Collapse small slices into one, keeping their detail for the hover."""
    shares, protective = contribution_shares(breakdown)
    rr_by_name = {DISPLAY.get(f, f): rr for f, rr in breakdown.items()}

    big = {k: v for k, v in shares.items() if v >= cutoff}
    small = {k: v for k, v in shares.items() if v < cutoff}

    labels = list(big)
    values = list(big.values())
    hovers = [f"<b>{k}</b><br>{v:.0%} of your added risk"
              f"<br>multiplies by {rr_by_name.get(k, 1):.2f}"
              for k, v in big.items()]

    if small:
        labels.append("Everything else")
        values.append(sum(small.values()))
        inner = "<br>".join(f"{k} &mdash; {v:.0%}" for k, v in small.items())
        hovers.append(f"<b>Everything else</b> &mdash; {sum(small.values()):.0%}"
                      f"<br><br>{inner}")

    return labels, values, hovers, protective

# ---------------------------------------------------- improvable factors
# Factors a person can change: category to aim for, how to show their value,
# what to compare it with, and what the change means in words


IMPROVABLE = {
    "BMI": dict(
        target="Normal",
        yours=lambda a, bmi: f"BMI {bmi:.1f}",
        ref=lambda a: ("Average US adult",
                       "BMI 29.1" if a.get("sex") == "Male" else "BMI 29.6"),
        goal="getting into the healthy weight range (BMI 18.5 to 24.9)"),
    "Smoking": dict(
        target="Former",
        yours=lambda a, bmi: "Smoker",
        ref=lambda a: ("Most US adults", "Non smoker"),
        goal="quitting smoking"),
    "Physical activity": dict(
        target="Moderate",
        yours=lambda a, bmi: f"{a.get('activity_min', 0)} min/week",
        ref=lambda a: ("Recommended", "150 min/week"),
        goal="reaching 150 minutes of exercise a week"),
    "Sleep": dict(
        target="Normal",
        yours=lambda a, bmi: f"{a.get('sleep_hours', 0):g} h/night",
        ref=lambda a: ("Most US adults", "7 to 8 h/night"),
        goal="sleeping 7 to 8 hours a night"),
    "Alcohol consumption": dict(
        target="Moderate",
        yours=lambda a, bmi: f"{a.get('drinks_week', 0)} drinks/week",
        ref=lambda a: ("Recommended limit",
                       "14/week" if a.get("sex") == "Male" else "7/week"),
        goal="cutting down to the recommended limit"),
    "Diet": dict(
        target="None/rarely",
        yours=lambda a, bmi: f"{a.get('ssb_day', 0)} a day",
        ref=lambda a: ("Most US adults", "1 or fewer a day"),
        goal="cutting out sugary drinks"),
    "Sodium intake": dict(
        target="Low",
        yours=lambda a, bmi: {"Moderate": "Somewhat salty",
                              "High": "Very salty"}.get(a.get("salt"), ""),
        ref=lambda a: ("Recommended", "Not very salty"),
        goal="eating less salt"),
    "Working hours": dict(
        target="Standard",
        yours=lambda a, bmi: f"{a.get('work_hours', 0)} h/week",
        ref=lambda a: ("Standard week", "40 h"),
        goal="working closer to a standard 40 hour week"),
    "Social isolation": dict(
        target="No",
        yours=lambda a, bmi: "Often lonely",
        ref=lambda a: ("Most US adults (90%)", "Not lonely"),
        goal="spending more time with other people"),
    "Cannabis consumption": dict(
        target="No/rare",
        yours=lambda a, bmi: "Daily",
        ref=lambda a: ("Most US adults", "Rarely or never"),
        goal="cutting down on cannabis"),
    "Depression": dict(
        target="No",
        yours=lambda a, bmi: "Often feeling down",
        ref=lambda a: ("Most US adults (87%)", "No"),
        goal="getting support for low mood from a doctor"),
}


# Factors a person cannot change
UNCHANGEABLE = {"Family history", "Education", "Pregnancy complications"}


def top_improvable(condition, d, engine):
    # Biggest risk factor the person can change, and their risk if they did
    best = None
    for factor, rr_now in d["breakdown"].items():
        info = IMPROVABLE.get(factor)
        if info is None or rr_now <= 1.001:
            continue
        rr_goal = engine.factor_rr(condition, factor, info["target"]) if engine else 1.0
        if rr_goal >= rr_now:
            continue
        if best is None or rr_now / rr_goal > best[1] / best[2]:
            best = (factor, rr_now, rr_goal)
    if best is None:
        return None
    factor, rr_now, rr_goal = best
    new_R = d["R"] / rr_now * rr_goal
    new_risk = min(0.90, 1 - (1 - d["p0"]) ** new_R)
    return factor, new_risk
# ------------------------------------------------------------- model calls
# PLUG IN. Both fall back to stubs so the app runs before they exist.


LOAD_ERRORS = []

# Stage 1 model keys (training labels) -> app condition keys
S1_KEYS = {"diabetes": "Type 2 diabetes", "hypertension": "Hypertension",
           "chd": "Coronary Heart Disease", "stroke": "Stroke"}


@st.cache_resource
def load_engine():
    try:
        import stage2_engine
        return stage2_engine, None
    except Exception as e:
        return None, f"Stage 2 engine not loaded: {e}"


@st.cache_resource
def load_stage1():
    try:
        import joblib
        from pathlib import Path
        return joblib.load(Path(__file__).parent / "stage1_models.pkl"), None
    except Exception as e:
        return None, f"Stage 1 models not loaded: {e}"


def run_stage2(profile):
    engine, err = load_engine()
    if engine is not None:
        return engine.project_all(profile)
    LOAD_ERRORS.append(err)
    # Deliberately different per condition, roughly in line with B_RR.csv,
    # so the chart behaves the way it will once the real engine is in.
    stub = {
        "Type 2 diabetes": {
            "BMI": 4.56, "Family history": 2.60, "Physical activity": 1.30,
            "Smoking": 1.37, "Sleep": 1.10, "Coffee consumption": 0.82},
        "Hypertension": {
            "BMI": 2.40, "Family history": 1.80, "Sodium intake": 1.35,
            "Physical activity": 1.20, "Smoking": 1.00, "Sleep apnea": 1.30},
        "Coronary Heart Disease": {
            "Smoking": 2.44, "BMI": 1.70, "Family history": 1.60,
            "Physical activity": 1.25, "Social isolation": 1.08},
        "Stroke": {
            "Smoking": 1.90, "BMI": 1.45, "Family history": 1.30,
            "Physical activity": 1.20, "Sodium intake": 1.12},
    }
    return {c: {"risk": r, "p0": r / 2, "R": 2.0, "breakdown": stub[c]}
            for c, r in zip(CONDITIONS, [0.34, 0.58, 0.14, 0.07])}


def run_stage1(features):
    models, err = load_stage1()
    if models is not None:
        import pandas as pd
        X = pd.DataFrame([features])[["smoking", "bmi", "activity", "binge",
                                      "insured", "fin_strain"]]
        return {S1_KEYS[c]: float(m.predict_proba(X)[0, 1])
                for c, m in models.items()}
    LOAD_ERRORS.append(err)
    return dict(zip(CONDITIONS, [0.18, 0.41, 0.09, 0.03]))


# ------------------------------------------------------------------ screens


def screen_about():
    st.subheader("About you")
    a = st.session_state.a

    a["age"] = st.number_input("How old are you?", 18, 100, 45, key="age_w")
    a["sex"] = st.radio(
        "Sex assigned at birth", ["Male", "Female"],
        help="Used because the studies behind this tool report male and "
             "female separately.",
        horizontal=True, key="sex_w",
    )
    a["race"] = st.selectbox(
        "Which best describes you?",
        ["Hispanic or Latino", "White", "Black or African American",
         "Asian", "Another background"], key="race_w",
    )
    a["county"] = st.selectbox("Which California county do you live in?",
                               COUNTIES, index=COUNTIES.index("Los Angeles"),
                               key="county_w")

    units = st.radio("Units", ["Feet, inches and pounds", "Centimeters and kilos"],
                     horizontal=True, key="units")

    if units == "Feet, inches and pounds":
        c1, c2, c3 = st.columns(3)
        ft = c1.number_input("Height (feet)", 3, 7, 5, key="ft")
        inch = c2.number_input("and inches", 0, 11, 6, key="inch")
        lb = c3.number_input("Weight (pounds)", 70, 450, 165, key="lb")
        a["height_cm"] = (ft * 12 + inch) * 2.54
        a["weight_kg"] = lb * 0.453592
    else:
        c1, c2 = st.columns(2)
        a["height_cm"] = c1.number_input("Height (cm)", 120, 220, 165, key="cm")
        a["weight_kg"] = c2.number_input("Weight (kg)", 35, 200, 70, key="kg")

        # Show the BMI on a scale against the US adult population
    bmi = bmi_from_height_weight(a.get("height_cm"), a.get("weight_kg"))
    if bmi:
        st.markdown(f"Your BMI is **{bmi:.1f}**, which is **{bmi_band(bmi)}**. "
                    f"That is higher than about **{bmi_percentile(bmi):.0f}%** "
                    f"of US adults.")
        st.plotly_chart(bmi_scale(bmi), use_container_width=True,
                        config={"displayModeBar": False})

def screen_health():
    st.subheader("Your health so far")
    a = st.session_state.a

    a["diagnosed"] = st.multiselect(
        "Has a doctor ever told you that you have any of these?",
        list(CONDITIONS.values()),
        help="We will not project a condition you already have.",
        key="dx",
    )

    st.markdown("**Has a parent, brother or sister had any of these?**")
    fam_opts = ["Nobody", "One of them", "Two or more"]
    for key, label in CONDITIONS.items():
        a[f"fam_{key}"] = st.selectbox(label, fam_opts, key=f"fam_{key}_w")

    if a.get("sex") == "Female":
        st.markdown("**Pregnancy history**")
        # Two questions: the diabetes RR is for gestational diabetes, the others
        # are for preeclampsia / high blood pressure in pregnancy
        a["preg_gdm"] = st.radio(
            "During a pregnancy, were you ever told you had diabetes?",
            ["No", "Yes"], horizontal=True, key="preg_gdm_w",
            help="Answer No if you have never been pregnant.",
        )
        a["preg_htn"] = st.radio(
            "During a pregnancy, were you ever told you had preeclampsia or "
            "high blood pressure?",
            ["No", "Yes"], horizontal=True, key="preg_htn_w",
            help="Answer No if you have never been pregnant.",
        )

    a["insured"] = st.radio("Do you have health insurance right now?",
                            ["Yes", "No"], horizontal=True, key="ins")


def screen_daily():
    st.subheader("Daily life")
    a = st.session_state.a

    a["smoking"] = st.radio(
        "Do you smoke cigarettes?",
        ["Never", "Former", "Current"],
        format_func=lambda x: {"Never": "Never smoked regularly",
                               "Former": "I used to, but I quit",
                               "Current": "Yes, currently"}[x],
        key="smoke",
    )
    a["activity_min"] = st.slider(
        "In a typical week, how many minutes of exercise that gets you "
        "breathing harder?", 0, 600, 90, step=15, key="act")
    a["education"] = st.selectbox(
        "What is the highest level of school you finished?",
        ["High", "Middle", "Low"],
        format_func=lambda x: {"High": "College degree or more",
                               "Middle": "High school or some college",
                               "Low": "Less than high school"}[x],
        key="edu",
    )


def screen_optional():
    # Optional questions, pre-filled with the most common answer in the US adult population
    st.subheader("A few more questions")
    st.caption("We have filled in a typical value for each one. Use + and − "
               "or pick another option to change anything that doesn't fit you.")
    a = st.session_state.a

    with st.expander("Sleep", expanded=True):
        a["sleep_hours"] = st.number_input("Hours of sleep on a typical night",
                                           0.0, 12.0, 7.0, step=0.5, key="slp")
        a["sleep_apnea"] = st.radio("Ever been told you have sleep apnea?",
                                    ["No", "Yes"], index=0, horizontal=True, key="osa")

    with st.expander("Food and drink", expanded=True):
        a["drinks_week"] = st.number_input("Alcoholic drinks in a typical week",
                                           0, 40, 2, step=1, key="alc")
        a["binge"] = st.radio(
            "In the last month, did you ever have 5 or more drinks "
            "(4 for women) in one sitting?", ["No", "Yes"],
            horizontal=True, key="binge_w")
        a["ssb_day"] = st.number_input(
            "Sugary drinks per day (soda, juice, energy drinks)", 0, 6, 1,
            step=1, key="ssb")
        a["coffee_day"] = st.number_input("Cups of coffee per day", 0, 8, 1,
                                          step=1, key="cof")
        a["salt"] = st.radio("How salty is your food, usually?",
                             ["Low", "Moderate", "High"],
                             format_func=lambda x: {"Low": "Not very",
                                                    "Moderate": "Somewhat",
                                                    "High": "Very"}[x],
                             index=1, horizontal=True, key="salt_w")

    with st.expander("Work and mood", expanded=True):
        a["depression"] = st.radio(
            "Over the last two weeks, have you often felt down, depressed "
            "or hopeless?", ["No", "Yes"], index=0, horizontal=True, key="dep")
        a["shift_work"] = st.radio("Do you work nights or rotating shifts?",
                                   ["No", "Yes"], index=0, horizontal=True, key="shift")
        a["work_hours"] = st.number_input("Hours you usually work per week",
                                          0, 90, 40, step=1, key="wh")
        a["isolation"] = st.radio("Do you often feel isolated or lonely?",
                                  ["No", "Yes"], index=0, horizontal=True, key="iso")
        a["cannabis"] = st.radio("Do you use cannabis daily or near daily?",
                                 ["No/rare", "Yes"], horizontal=True, key="thc")
        a["fin_strain"] = st.select_slider(
            "How often do you worry about keeping up with rent or mortgage?",
            ["Almost never", "Now and then", "Fairly often", "Very often"],
            key="fin")


def screen_results():
    a = st.session_state.a
    profile, bmi = build_profile(a)
    s2 = run_stage2(profile)
    s1 = run_stage1(stage1_features(a, bmi))

    for err in LOAD_ERRORS:
        st.error(f"DEMO NUMBERS. {err}")

    st.subheader("Your results")
    # Explain why the two columns answer different questions
    st.caption("These two numbers answer different questions. Neither is a "
               "diagnosis.")
    with st.expander("How to read these two numbers"):
        st.markdown(
            "**Chance you have it today** is the probability that you already "
            "have the condition, even if nobody has told you. It counts everyone "
            "who has developed it at any point in their life up to now.\n\n"
            "**Chance of developing it in 10 years** is the probability of getting "
            "it over the next ten years, assuming you don't have it yet. It only "
            "counts new cases.\n\n"
            "So the 10-year number is not *today plus what comes next*, it is only "
            "*what comes next*. Your total chance of having the condition in ten "
            "years combines both numbers, and is always higher than today's.")

    header = st.columns([1.4, 1, 1])
    header[1].caption(COL_NOW)
    header[2].caption(COL_FUTURE)

    for key, label in CONDITIONS.items():
        already = label in a.get("diagnosed", [])
        c = st.columns([1.4, 1, 1])
        c[0].markdown(f"**{label}**")
        c[1].markdown(f"### {s1[key]:.0%}")
        if already:
            c[2].caption("Already diagnosed, so we do not project this one.")
        else:
            shown = f"{s2[key]['risk']:.0%}"
            if s2[key].get("capped"):
                shown += "+"
            c[2].markdown(f"### {shown}")
        st.divider()

    st.caption("How to read the 10-year column: high blood pressure means reaching "
               "130/80 or above, which many people do before they are diagnosed. "
               "For heart disease, the 10-year column is the chance of a heart attack; "
               "the today column covers any kind of heart disease.")

    with st.expander("What is driving these numbers"):
        pick = st.selectbox("Condition", list(CONDITIONS.values()), key="pick")
        key = [k for k, v in CONDITIONS.items() if v == pick][0]
        d = s2[key]

        st.write(f"Starting point for someone your age, sex, background and "
                 f"county with no major risk factors: **{d['p0']:.1%}**")
        st.write(f"Everything about your daily life multiplies that by "
                 f"**{d['R']:.2f}**")

        labels, values, hovers, protective = build_slices(d["breakdown"])

        if labels:
            fig = go.Figure(go.Pie(
                labels=labels, values=values, hole=0.45, sort=False,
                hovertext=hovers, hovertemplate="%{hovertext}<extra></extra>",
                textposition="inside", textinfo="label+percent",
                texttemplate="%{label}<br>%{percent:.0%}",
                insidetextorientation="horizontal",
            ))
            fig.update_layout(showlegend=False, height=360,
                              margin=dict(t=10, b=10, l=10, r=10))
            st.plotly_chart(fig, use_container_width=True)
            st.caption("Hover any slice for detail. This shows what is adding "
                       "to your risk on top of the starting point for someone "
                       "your age and background.")
        else:
            st.write("Nothing in your answers is pushing your risk above the "
                     "starting point for someone your age and background.")
        
# Highlight the biggest factor the person can change, with average vs yours
        tip = top_improvable(key, d, load_engine()[0]) if labels else None
        if tip:
            factor, new_risk = tip
            info = IMPROVABLE[factor]
            name = DISPLAY.get(factor, factor)
            st.markdown(f"#### The biggest thing you can change: {name.lower()}")
            # Explain why the top slice is not the one highlighted
            top = labels[0]
            top_factor = next((f for f, n in DISPLAY.items() if n == top), None)
            if top not in (name, "Everything else") and top_factor:
                if top_factor in UNCHANGEABLE:
                    st.caption(f"{top} adds more to your risk, but it is not "
                               f"something you can change.")
                elif top_factor in IMPROVABLE:
                    st.caption(f"{top} adds more to your risk, and "
                               f"{IMPROVABLE[top_factor]['goal']} would also help, "
                               f"but {info['goal']} would lower your risk more.")
            ref_label, ref_value = info["ref"](a)
            m = st.columns(2)
            m[0].metric("Yours", info["yours"](a, bmi))
            m[1].metric(ref_label, ref_value)
            st.caption(f"You can lower your risk by {info['goal']}.")

        if protective:
            names = ", ".join(DISPLAY.get(f, f).lower() for f in protective)
            st.success(f"Working in your favor: {names}")

        skipped = [DISPLAY[f] for f in DISPLAY if f not in profile
                   and not (f == "Pregnancy complications" and a.get("sex") != "Female")]
        if skipped:
            st.caption("Treated as average: " + ", ".join(skipped))

    st.info("This tool estimates risk from population patterns. It cannot tell "
            "you whether you personally will develop a condition. Talk to a "
            "doctor about anything that concerns you.")

    if st.button("Start over"):
        st.session_state.clear()
        st.rerun()


# ------------------------------------------------------------------- router

init_state()
st.title("Chronic disease risk calculator")

SCREENS = [screen_about, screen_health, screen_daily, screen_optional]
step = st.session_state.step

if step < N_STEPS:
    st.progress(step / N_STEPS, text=f"Step {step + 1} of {N_STEPS}")
    SCREENS[step]()
    st.write("")
    left, right = st.columns(2)
    if step > 0 and left.button("Back", use_container_width=True):
        goto(step - 1)
    label = "See my results" if step == N_STEPS - 1 else "Next"
    if right.button(label, type="primary", use_container_width=True):
        goto(step + 1)
else:
    screen_results()