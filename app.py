from datetime import time

import streamlit as st
import pandas as pd
from sqlalchemy import create_engine
import plotly.express as px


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
    df["callsign"] = df["callsign"].fillna("").str.strip()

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

    return pd.read_sql(query, engine)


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
# Regions
# =========================

REGIONS = {
    "Europe": {"lat": (35, 72), "lon": (-25, 45)},
    "North America": {"lat": (15, 75), "lon": (-170, -50)},
    "South America": {"lat": (-60, 15), "lon": (-90, -30)},
    "Asia": {"lat": (-10, 80), "lon": (45, 150)},
    "World": {"lat": (-90, 90), "lon": (-180, 180)},
}


# =========================
# Reset filters
# =========================

if st.sidebar.button("Reset filters"):
    st.session_state.clear()
    st.rerun()


# =========================
# Sidebar filters
# =========================

st.sidebar.header("Filters")

with st.sidebar.form("filters_form"):
    region = st.selectbox(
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

    if region_df.empty:
        st.warning("No flight data available for the selected region.")
        st.form_submit_button("Apply filters", disabled=True)
        st.stop()

    region_airports = airports_df[
        (airports_df["latitude"].between(lat_min, lat_max)) &
        (airports_df["longitude"].between(lon_min, lon_max))
    ].copy()

    min_date = region_df["timestamp"].min().date()
    max_date = region_df["timestamp"].max().date()

    date_range = st.date_input(
        "Date range",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date
    )

    time_range = st.slider(
        "Time of day",
        min_value=time(0, 0),
        max_value=time(23, 59),
        value=(time(0, 0), time(23, 59)),
        format="HH:mm"
    )

    countries = sorted(region_df["origin_country"].dropna().unique())

    selected_countries = st.multiselect(
        "Aircraft country of origin",
        options=countries
    )

    on_ground_filter = st.selectbox(
        "Flight status",
        options=["All", "Airborne", "On ground"]
    )

    altitude_range = st.slider(
        "Altitude range [m]",
        min_value=0,
        max_value=15000,
        value=(0, 15000),
        step=500
    )

    velocity_range = st.slider(
        "Velocity range [m/s]",
        min_value=0,
        max_value=350,
        value=(0, 350),
        step=10
    )

    # Pre-filter to limit aircraft list
    pre_filtered_df = region_df.copy()

    if isinstance(date_range, tuple) and len(date_range) == 2:
        start_date, end_date = date_range
    else:
        start_date, end_date = min_date, max_date

    pre_filtered_df = pre_filtered_df[
        (pre_filtered_df["timestamp"].dt.date >= start_date) &
        (pre_filtered_df["timestamp"].dt.date <= end_date) &
        (pre_filtered_df["timestamp"].dt.time >= time_range[0]) &
        (pre_filtered_df["timestamp"].dt.time <= time_range[1])
    ]

    if selected_countries:
        pre_filtered_df = pre_filtered_df[
            pre_filtered_df["origin_country"].isin(selected_countries)
        ]

    if on_ground_filter == "Airborne":
        pre_filtered_df = pre_filtered_df[pre_filtered_df["on_ground"] == 0]
    elif on_ground_filter == "On ground":
        pre_filtered_df = pre_filtered_df[pre_filtered_df["on_ground"] == 1]

    pre_filtered_df = pre_filtered_df[
        (pre_filtered_df["altitude"].between(*altitude_range)) &
        (pre_filtered_df["velocity"].between(*velocity_range))
    ]

    aircraft_labels_df = (
        pre_filtered_df[["icao24", "callsign"]]
        .drop_duplicates()
        .sort_values("icao24")
    )

    aircraft_options = {
        f"{row.icao24} | {row.callsign}" if row.callsign else row.icao24: row.icao24
        for row in aircraft_labels_df.itertuples()
    }

    selected_aircraft_labels = st.multiselect(
        "Aircraft ICAO24 / callsign",
        options=list(aircraft_options.keys())
    )

    airport_countries = sorted(region_airports["country"].dropna().unique())

    selected_airport_countries = st.multiselect(
        "Airport country",
        options=airport_countries
    )

    airport_types = sorted(region_airports["airport_type"].dropna().unique())

    selected_airport_types = st.multiselect(
        "Airport type",
        options=airport_types,
        default=[t for t in ["large_airport", "medium_airport"] if t in airport_types]
    )

    show_airports = st.checkbox(
        "Show airports on map",
        value=True
    )

    apply_filters = st.form_submit_button("Apply filters")


# =========================
# Apply filters
# =========================

filtered_df = pre_filtered_df.copy()

selected_icao = [
    aircraft_options[label]
    for label in selected_aircraft_labels
]

if selected_icao:
    filtered_df = filtered_df[filtered_df["icao24"].isin(selected_icao)]

filtered_airports = region_airports.copy()

if selected_airport_countries:
    filtered_airports = filtered_airports[
        filtered_airports["country"].isin(selected_airport_countries)
    ]

if selected_airport_types:
    filtered_airports = filtered_airports[
        filtered_airports["airport_type"].isin(selected_airport_types)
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
m3.metric("Aircraft countries", filtered_df["origin_country"].nunique())
m4.metric("Avg altitude", f"{filtered_df['altitude'].mean():.0f} m")
m5.metric("Avg velocity", f"{filtered_df['velocity'].mean():.1f} m/s")

st.divider()


# =========================
# Tabs
# =========================

tab_map, tab_quant, tab_time, tab_airports, tab_data = st.tabs([
    "Map",
    "Quantitative analysis",
    "Time series",
    "Airports",
    "Raw data"
])


# =========================
# Map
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
        hover_name="callsign",
        hover_data={
            "icao24": True,
            "origin_country": True,
            "altitude": ":.0f",
            "velocity": ":.1f",
            "heading": ":.1f",
            "timestamp": True,
            "latitude": False,
            "longitude": False,
        },
        zoom=3,
        height=650
    )

    fig_map.update_traces(
        marker=dict(size=8, color="#1f77b4"),
        name="Aircraft",
        showlegend=True
    )

    if show_airports and not filtered_airports.empty:
        airport_sample = filtered_airports.copy()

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
                "longitude": False,
            }
        )

        fig_airports.update_traces(
            marker=dict(size=7, opacity=0.75, color="#B388FF"),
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
            hover_name="callsign",
            hover_data=["icao24", "timestamp", "altitude", "velocity"],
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

    with st.expander("Aircraft visible on map"):
        aircraft_info = (
            latest_positions[["icao24", "callsign", "origin_country", "altitude", "velocity"]]
            .sort_values("icao24")
        )

        st.dataframe(
            aircraft_info,
            use_container_width=True,
            height=250
        )


# =========================
# Quantitative analysis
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
            title="Top 10 aircraft countries by number of records"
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
# Time series
# =========================

with tab_time:
    st.subheader("Time series analysis")

    time_granularity = st.selectbox(
        "Time aggregation",
        options=["1min", "5min", "15min", "1H"],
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
                color="callsign",
                title="Velocity over time",
                labels={"velocity": "Velocity [m/s]"}
            )

            st.plotly_chart(fig_velocity, use_container_width=True)

        with col2:
            fig_altitude = px.line(
                selected_ts,
                x="timestamp",
                y="altitude",
                color="callsign",
                title="Altitude over time",
                labels={"altitude": "Altitude [m]"}
            )

            st.plotly_chart(fig_altitude, use_container_width=True)

    else:
        st.info("Select one or more aircraft to display detailed velocity and altitude time series.")


# =========================
# Airports tab
# =========================

with tab_airports:
    st.subheader("Airport information")

    a1, a2, a3 = st.columns(3)

    a1.metric("Airports in selected region", len(filtered_airports))
    a2.metric("Airport countries", filtered_airports["country"].nunique())
    a3.metric("Avg elevation", f"{filtered_airports['elevation_ft'].mean():.0f} ft")

    col1, col2 = st.columns(2)

    with col1:
        airport_country_counts = (
            filtered_airports["country"]
            .fillna("Unknown")
            .value_counts()
            .head(10)
            .reset_index()
        )

        airport_country_counts.columns = ["Country", "Airports"]

        fig_airport_countries = px.bar(
            airport_country_counts,
            x="Airports",
            y="Country",
            orientation="h",
            title="Top 10 airport countries"
        )

        fig_airport_countries.update_layout(
            yaxis=dict(autorange="reversed"),
            height=420
        )

        st.plotly_chart(fig_airport_countries, use_container_width=True)

    with col2:
        fig_airport_types = px.histogram(
            filtered_airports,
            y="airport_type",
            title="Airport types"
        )

        fig_airport_types.update_layout(height=420)
        st.plotly_chart(fig_airport_types, use_container_width=True)

    st.dataframe(
        filtered_airports.sort_values(["country", "municipality", "name"]),
        use_container_width=True,
        height=400
    )


# =========================
# Raw data
# =========================

with tab_data:
    st.subheader("Filtered flight records")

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