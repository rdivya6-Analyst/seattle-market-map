import streamlit as st
import pandas as pd
import plotly.express as px
import requests

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Seattle Business Market Map",
    page_icon="🗺️",
    layout="wide",
)

st.title("🗺️ Seattle Business Opportunity Map")
st.caption("Live data from Seattle Open Data · Active Business License Tax Certificates")

# ─────────────────────────────────────────────────────────────────────────────
# HOW THE API CALL WORKS
# ─────────────────────────────────────────────────────────────────────────────
# Seattle's Open Data portal runs on Socrata, a platform many US cities use.
# Every dataset has a unique ID — ours is "wnbq-64tb".
# Appending ".json" to the resource URL gives us a JSON REST endpoint.
# We pass two query parameters:
#   $limit=1000  → return up to 1,000 rows (Socrata default cap is 1,000)
#   $order=:id   → stable ordering so results are reproducible
#
# requests.get() sends an HTTP GET request and .json() parses the response
# body into a Python list-of-dicts, which pandas turns into a DataFrame.
# ─────────────────────────────────────────────────────────────────────────────

API_URL = "https://data.seattle.gov/resource/wnbq-64tb.json"


# ─────────────────────────────────────────────────────────────────────────────
# HOW @st.cache_data WORKS
# ─────────────────────────────────────────────────────────────────────────────
# Streamlit re-runs your entire script from top to bottom every time a user
# interacts with a widget (e.g. moves a slider or changes a dropdown).
# Without caching, that means a fresh HTTP request to Seattle's API on every
# single interaction — slow, wasteful, and risks hitting rate limits.
#
# @st.cache_data tells Streamlit: "the first time this function is called,
# run it and store the result in memory. Every subsequent call with the same
# arguments returns the cached result instantly — no network request."
#
# ttl=3600 sets a Time-To-Live of 3,600 seconds (1 hour). After that the
# cache expires and the next call fetches fresh data from the API.
# ─────────────────────────────────────────────────────────────────────────────

@st.cache_data(ttl=3600)
def fetch_data() -> pd.DataFrame:
    """Fetch the latest 1,000 active business licence records from Seattle Open Data."""
    response = requests.get(API_URL, params={"$limit": 1000, "$order": ":id"}, timeout=15)
    response.raise_for_status()          # raises an error if the API returns 4xx/5xx
    raw = response.json()                # list of dicts
    return pd.DataFrame(raw)


@st.cache_data(ttl=3600)
def clean_data(df: pd.DataFrame) -> pd.DataFrame:
    """
    Ensure latitude and longitude exist as numeric columns and drop any row
    that is missing either value — those rows cannot be plotted on a map.
    """
    # The API returns all values as strings; cast coordinates to float
    df = df.copy()
    df["latitude"]  = pd.to_numeric(df.get("latitude"),  errors="coerce")
    df["longitude"] = pd.to_numeric(df.get("longitude"), errors="coerce")

    before = len(df)
    df = df.dropna(subset=["latitude", "longitude"])
    dropped = before - len(df)

    if dropped:
        st.sidebar.caption(f"ℹ️ {dropped} rows dropped (missing coordinates)")

    return df


# ── Fetch + clean ─────────────────────────────────────────────────────────────
with st.spinner("Fetching live data from Seattle Open Data API..."):
    raw_df  = fetch_data()
    map_df  = clean_data(raw_df)

# ── Sidebar filters ───────────────────────────────────────────────────────────
st.sidebar.header("Filters")

# Industry filter — driven by naics_code_description
industry_options = ["All Industries"]
if "naics_code_description" in map_df.columns:
    industries = sorted(map_df["naics_code_description"].dropna().unique().tolist())
    industry_options += industries

selected_industry = st.sidebar.selectbox("Industry (NAICS)", industry_options)

# Apply filter
filtered_df = map_df.copy()
if selected_industry != "All Industries":
    filtered_df = filtered_df[filtered_df["naics_code_description"] == selected_industry]

# ── KPI row ───────────────────────────────────────────────────────────────────
k1, k2, k3 = st.columns(3)
k1.metric("Total Records Fetched", f"{len(raw_df):,}")
k2.metric("Mappable Businesses",   f"{len(map_df):,}")
k3.metric("Showing (filtered)",    f"{len(filtered_df):,}")

st.divider()

# ── Map ───────────────────────────────────────────────────────────────────────
# scatter_mapbox plots one dot per row using latitude/longitude.
# hover_data surfaces extra columns in the tooltip when a user hovers a point.
# We use the "open-street-map" tile layer — no API key required.

hover_cols = [c for c in ["trade_name", "naics_code_description", "city", "zip"] if c in filtered_df.columns]

if filtered_df.empty:
    st.warning("No businesses match the current filter.")
else:
    fig = px.scatter_mapbox(
        filtered_df,
        lat="latitude",
        lon="longitude",
        hover_name="trade_name" if "trade_name" in filtered_df.columns else None,
        hover_data={c: True for c in hover_cols},
        color="naics_code_description" if "naics_code_description" in filtered_df.columns else None,
        zoom=11,
        center={"lat": 47.6062, "lon": -122.3321},   # Seattle city centre
        height=600,
        title=f"Active Businesses — {selected_industry}",
    )
    fig.update_layout(mapbox_style="open-street-map", margin={"r": 0, "t": 40, "l": 0, "b": 0})
    st.plotly_chart(fig, use_container_width=True)

# ── Market gap table ──────────────────────────────────────────────────────────
st.subheader("Market Gap Explorer — Business Count by Industry")
st.caption("Industries with the fewest active licences may signal underserved markets.")

if "naics_code_description" in map_df.columns:
    gap_df = (
        map_df["naics_code_description"]
        .value_counts()
        .rename_axis("Industry")
        .reset_index(name="Active Businesses")
        .sort_values("Active Businesses")
    )
    st.dataframe(gap_df, use_container_width=True, height=300)

# ── Raw data expander ─────────────────────────────────────────────────────────
with st.expander("View raw data"):
    st.dataframe(filtered_df, use_container_width=True)
