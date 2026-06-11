import streamlit as st
import pandas as pd
from sqlalchemy import create_engine
import plotly.express as px
import plotly.graph_objects as go


# =========================
# Page config
# =========================

st.set_page_config(
    page_title="Flight Traffic Dashboard",
    layout="wide",
    initial_sidebar_state="expanded"
)

st.title("Flight Traffic Dashboard")
st.caption("OpenSky Network aircraft telemetry analysis")


# =========================
# Database connection
# =========================

def get_engine():
    db = st.secrets["database"]

    db_uri = (
        f"mysql+pymysql://{db['user']}:{db['password']}"
        f"@{db['host']}:{db['port']}/{db['database']}"
    )

    return create_engine(db_uri)


# =========================
# Data loading
# =========================

@st.cache_data(ttl=300)
def load_flight_data():
    engine = get_engine()

    query = """
        SELECT
            ls.icao24,
            ls.callsign,
            ls.timestamp,
            ls.latitude,
            ls.longitude,
            ls.altitude,
            ls.geo_altitude,
            ls.velocity,
            ls.heading,
            ls.vertical_rate,
            ls.on_ground,
            ls.category,
            ls.squawk,
            a.origin_country
        FROM live_states ls
        LEFT JOIN aircraft a ON ls.icao24 = a.icao24
        WHERE
            ls.latitude IS NOT NULL
            AND ls.longitude IS NOT NULL
            AND ls.timestamp IS NOT NULL
            AND ls.altitude IS NOT NULL
            AND ls.velocity IS NOT NULL
            AND ls.altitude BETWEEN 0 AND 15000
            AND ls.velocity BETWEEN 0 AND 350
    """

    df = pd.read_sql(query, engine)
    df["timestamp"] = pd.to_datetime(df["timestamp"])

    return df


@st.cache_data(ttl=300)
def load_airports():
    engine = get_engine()

    query = """
        SELECT
            icao,
            name,
            country,
            municipality,
            airport_type,
            elevation_ft,
            latitude,
            longitude
        FROM airports
        WHERE
            latitude IS NOT NULL
            AND longitude IS NOT NULL
            AND icao IS NOT NULL
    """

    df = pd.read_sql(query, engine)
    return df


with st.spinner("Loading data from database..."):
    try:
        df = load_flight_data()
        airports_df = load_airports()
    except Exception as e:
        st.error(f"Database connection error: {e}")
        st.stop()


if df.empty:
    st.error("No valid flight data found.")
    st.stop()


# =========================
# Region filtering
# =========================

REGIONS = {
    "Europe": {
        "lat": (35, 72),
        "lon": (-25, 45)
    },
    "North America": {
        "lat": (15, 75),
        "lon": (-170, -50)
    },
    "South America": {
        "lat": (-60, 15),
        "lon": (-90, -30)
    },
    "Asia": {
        "lat": (-10, 80),
        "lon": (45, 150)
    },
    "World": {
        "lat": (-90, 90),
        "lon": (-180, 180)
    }
}


# =========================
# Sidebar filters
# =========================

st.sidebar.header("Filters")

region = st.sidebar.selectbox(
    "Region",
    options=list(REGIONS.keys()),
    index=0
)

lat_min, lat_max = REGIONS[region]["lat"]
lon_min, lon_max = REGIONS[region]["lon"]

region_df = df[
    (df["latitude"].between(lat_min, lat_max)) &
    (df["longitude"].between(lon_min, lon_max))
].copy()

region_airports = airports_df[
    (airports_df["latitude"].between(lat_min, lat_max)) &
    (airports_df["longitude"].between(lon_min, lon_max))
].copy()

if region_df.empty:
    st.warning("No aircraft data available for the selected region.")
    st.stop()


min_date = region_df["timestamp"].min().date()
max_date = region_df["timestamp"].max().date()

date_range = st.sidebar.date_input(
    "Date range",
    value=(min_date, max_date),
    min_value=min_date,
    max_value=max_date
)

if isinstance(date_range, tuple) and len(date_range) == 2:
    start_date, end_date = date_range
else:
    start_date, end_date = min_date, max_date


countries = sorted(region_df["origin_country"].dropna().unique())
selected_countries = st.sidebar.multiselect(
    "Country of origin",
    options=countries
)

icao_options = sorted(region_df["icao24"].dropna().unique())
selected_icao = st.sidebar.multiselect(
    "Aircraft ICAO24",
    options=icao_options
)

on_ground_filter = st.sidebar.selectbox(
    "Flight status",
    options=["All", "Airborne", "On ground"]
)

altitude_range = st.sidebar.slider(
    "Altitude range [m]",
    min_value=0,
    max_value=15000,
    value=(0, 15000),
    step=500
)

velocity_range = st.sidebar.slider(
    "Velocity range [m/s]",
    min_value=0,
    max_value=350,
    value=(0, 350),
    step=10
)

show_airports = st.sidebar.checkbox(
    "Show airports on map",
    value=True
)


# =========================
# Apply filters
# =========================

filtered_df = region_df.copy()

filtered_df = filtered_df[
    (filtered_df["timestamp"].dt.date >= start_date) &
    (filtered_df["timestamp"].dt.date <= end_date)
]

if selected_countries:
    filtered_df = filtered_df[
        filtered_df["origin_country"].isin(selected_countries)
    ]

if selected_icao:
    filtered_df = filtered_df[
        filtered_df["icao24"].isin(selected_icao)
    ]

if on_ground_filter == "Airborne":
    filtered_df = filtered_df[filtered_df["on_ground"] == 0]
elif on_ground_filter == "On ground":
    filtered_df = filtered_df[filtered_df["on_ground"] == 1]

filtered_df = filtered_df[
    (filtered_df["altitude"].between(*altitude_range)) &
    (filtered_df["velocity"].between(*velocity_range))
]


if filtered_df.empty:
    st.warning("No records match the selected filters.")
    st.stop()


# =========================
# Metrics
# =========================

m1, m2, m3, m4, m5 = st.columns(5)

m1.metric("Records", f"{len(filtered_df):,}")
m2.metric("Aircraft", filtered_df["icao24"].nunique())
m3.metric("Countries", filtered_df["origin_country"].nunique())
m4.metric("Avg altitude", f"{filtered_df['altitude'].mean():.0f} m")
m5.metric("Avg velocity", f"{filtered_df['velocity'].mean():.1f} m/s")

st.divider()


# =========================
# Tabs
# =========================

tab_map, tab_quant, tab_time, tab_data = st.tabs([
    "Map",
    "Quantitative analysis",
    "Time series",
    "Raw data"
])


# =========================
# MAP
# =========================

with tab_map:
    st.subheader("Aircraft positions and airports")

    latest_positions = (
        filtered_df.sort_values("timestamp")
        .groupby("icao24")
        .last()
        .reset_index()
    )

    fig_map = px.scatter_mapbox(
        latest_positions,
        lat="latitude",
        lon="longitude",
        hover_name="icao24",
        hover_data={
            "callsign": True,
            "origin_country": True,
            "altitude": ":.0f",
            "velocity": ":.1f",
            "heading": ":.1f",
            "latitude": False,
            "longitude": False
        },
        zoom=3,
        height=650
    )

    fig_map.update_traces(
        marker=dict(size=8),
        name="Aircraft"
    )

    if show_airports and not region_airports.empty:
        airport_sample = region_airports.copy()

        if len(airport_sample) > 800:
            airport_sample = airport_sample.sample(800, random_state=42)

        fig_airports = px.scatter_mapbox(
            airport_sample,
            lat="latitude",
            lon="longitude",
            hover_name="name",
            hover_data={
                "icao": True,
                "municipality": True,
                "country": True,
                "airport_type": True,
                "elevation_ft": True,
                "latitude": False,
                "longitude": False
            }
        )

        fig_airports.update_traces(
            marker=dict(size=6, opacity=0.55),
            name="Airports",
            showlegend=True
        )

        for trace in fig_airports.data:
            fig_map.add_trace(trace)

    if selected_icao and len(selected_icao) <= 5:
        track_df = filtered_df.sort_values(["icao24", "timestamp"])

        fig_tracks = px.line_mapbox(
            track_df,
            lat="latitude",
            lon="longitude",
            color="icao24",
            hover_name="icao24",
            hover_data=["timestamp", "altitude", "velocity"],
            height=650
        )

        fig_tracks.update_traces(line=dict(width=2))

        for trace in fig_tracks.data:
            fig_map.add_trace(trace)

    fig_map.update_layout(
        mapbox_style="open-street-map",
        margin=dict(l=0, r=0, t=0, b=0),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=0.01,
            xanchor="left",
            x=0.01
        )
    )

    st.plotly_chart(
        fig_map,
        use_container_width=True,
        config={"scrollZoom": True}
    )

    st.caption(
        "The map shows the latest known position of each aircraft. "
        "If up to 5 aircraft are selected, historical tracks are also displayed."
    )


# =========================
# QUANTITATIVE ANALYSIS
# =========================

with tab_quant:
    st.subheader("Quantitative analysis")

    col1, col2 = st.columns(2)

    with col1:
        country_counts = (
            filtered_df["origin_country"]
            .fillna("Unknown")
            .value_counts()
            .head(10)
            .reset_index()
        )

        country_counts.columns = ["Country", "Records"]

        fig_country = px.bar(
            country_counts,
            x="Records",
            y="Country",
            orientation="h",
            title="Top 10 countries by number of records"
        )

        fig_country.update_layout(
            yaxis=dict(autorange="reversed"),
            height=420
        )

        st.plotly_chart(fig_country, use_container_width=True)

    with col2:
        fig_alt = px.histogram(
            filtered_df,
            x="altitude",
            nbins=40,
            title="Altitude distribution",
            labels={"altitude": "Altitude [m]"}
        )

        fig_alt.update_layout(height=420)
        st.plotly_chart(fig_alt, use_container_width=True)

    col3, col4 = st.columns(2)

    with col3:
        fig_vel = px.histogram(
            filtered_df,
            x="velocity",
            nbins=40,
            title="Velocity distribution",
            labels={"velocity": "Velocity [m/s]"}
        )

        fig_vel.update_layout(height=420)
        st.plotly_chart(fig_vel, use_container_width=True)

    with col4:
        status_counts = (
            filtered_df["on_ground"]
            .map({0: "Airborne", 1: "On ground"})
            .fillna("Unknown")
            .value_counts()
            .reset_index()
        )

        status_counts.columns = ["Status", "Records"]

        fig_status = px.pie(
            status_counts,
            names="Status",
            values="Records",
            title="Flight status"
        )

        fig_status.update_layout(height=420)
        st.plotly_chart(fig_status, use_container_width=True)


# =========================
# TIME SERIES
# =========================

with tab_time:
    st.subheader("Time series analysis")

    time_granularity = st.selectbox(
        "Time aggregation",
        options=["2min", "5min", "15min", "1h"],
        index=2
    )

    ts_df = filtered_df.copy()
    ts_df = ts_df.set_index("timestamp")

    aircraft_over_time = (
        ts_df
        .groupby(pd.Grouper(freq=time_granularity))["icao24"]
        .nunique()
        .reset_index()
    )

    aircraft_over_time.columns = ["timestamp", "Aircraft count"]

    fig_count = px.line(
        aircraft_over_time,
        x="timestamp",
        y="Aircraft count",
        title="Number of unique aircraft over time"
    )

    st.plotly_chart(fig_count, use_container_width=True)

    if selected_icao:
        st.markdown("### Selected aircraft telemetry")

        selected_ts = filtered_df[
            filtered_df["icao24"].isin(selected_icao)
        ].sort_values("timestamp")

        col1, col2 = st.columns(2)

        with col1:
            fig_velocity = px.line(
                selected_ts,
                x="timestamp",
                y="velocity",
                color="icao24",
                title="Velocity over time",
                labels={"velocity": "Velocity [m/s]"}
            )

            st.plotly_chart(fig_velocity, use_container_width=True)

        with col2:
            fig_altitude = px.line(
                selected_ts,
                x="timestamp",
                y="altitude",
                color="icao24",
                title="Altitude over time",
                labels={"altitude": "Altitude [m]"}
            )

            st.plotly_chart(fig_altitude, use_container_width=True)

    else:
        st.info("Select one or more aircraft in the sidebar to display detailed velocity and altitude time series.")


# =========================
# RAW DATA
# =========================

with tab_data:
    st.subheader("Filtered database records")

    columns_to_show = [
        "icao24",
        "callsign",
        "timestamp",
        "origin_country",
        "latitude",
        "longitude",
        "altitude",
        "geo_altitude",
        "velocity",
        "heading",
        "vertical_rate",
        "on_ground",
        "category",
        "squawk"
    ]

    existing_columns = [
        col for col in columns_to_show
        if col in filtered_df.columns
    ]

    st.dataframe(
        filtered_df[existing_columns].sort_values("timestamp", ascending=False),
        use_container_width=True,
        height=550
    )