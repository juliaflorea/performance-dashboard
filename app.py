# -*- coding: utf-8 -*-
import dash
from dash import Dash, dcc, html
import plotly.graph_objs as go
from dash.dependencies import Input, Output, State
import random
import psutil
import webbrowser
from threading import Timer
import time

app = Dash(__name__)

# ---- create dictionary of lists used as time-series storage for all metrics----
data = {
    "timestamp": [],
    "cpu": [], # how much is the CPU used
    "memory": [], # how much RAM memory is used
    "response_time": [], # how much it takes for the systems to respond to a request
    "throughput": [], # how many requests the system can process
    "net_sent_mb": [], # how much data traffic is sent through the network
    "disk_read_mb": [], # how much data is read on the disk
    "node_count": [], # how many nodes/agents are simulated in the system
    "temperature": [], # system's temperature
    "battery": [] # system's battery
}

node_counter = 1  # how many nodes are active
high_cpu_streak = 0 # how many times in row the CPU was high
low_cpu_streak = 0

# ---- Function that compares two values to show trend ----
def compute_trend(current, previous):
    if previous is None:
        return "➖"
    if current > previous:
        return "▲"
    elif current < previous:
        return "▼"
    return "➖"

# ---- Function to predicts next values ----
# receives a list of revious values and continues only if it has at least 2 values to forcast the trend
def forecast_series(values):
    if len(values) < 2:
        return []
    diff = values[-1] - values[-2]
    return [values[-1] + diff * i for i in range(1, 6)]

# ---- Graph generator (outside callback) ----
def make_figure(x, y, title, y_label, color, forecast_values, future_ts):
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=x, y=y,
        mode="lines",
        line={"width": 3, "color": color},
        name="Current"
    ))
    if forecast_values:
        fig.add_trace(go.Scatter(
            x=future_ts,
            y=forecast_values,
            mode="lines",
            line={"dash": "dash"},
            name="Forecast"
        ))
    fig.update_layout(
        title=title,
        xaxis_title="Time",
        yaxis_title=y_label,
        template="plotly_white"
    )
    return fig

# ---- DASH LAYOUT ----
app.layout = html.Div([
    html.H1("Performance Monitoring Dashboard",
            style={"textAlign": "center", "marginBottom": "20px"}),

    html.Div([
        html.Label("Data Mode:", style={"fontWeight": "bold"}),
        dcc.Dropdown(
            id="mode-select",
            options=[
                {"label": "Simulated Data", "value": "sim"},
                {"label": "Real System Metrics", "value": "real"}
            ],
            value="sim",
            clearable=False,
            style={"width": "240px"}
        )
    ], style={"marginBottom": "15px"}),

    html.Div([
        html.Button("Start", id="start-btn", n_clicks=0),
        html.Button("Stop", id="stop-btn", n_clicks=0),
        html.Button("Pause/Resume", id="pause-btn", n_clicks=0),
    ], style={"display": "flex", "gap": "10px", "marginBottom": "15px"}),

    dcc.Store(id="pause-state", data=False),

    html.Div([
        html.Label("Custom Alert Thresholds", style={"fontWeight": "bold", "fontSize": "18px"}),
        html.Div([
            html.Div([html.Label("CPU (%)"), dcc.Input(id="cpu-threshold", type="number", value=85, style={"width": "80px"})]),
            html.Div([html.Label("Memory (%)"), dcc.Input(id="memory-threshold", type="number", value=90, style={"width": "80px"})]),
            html.Div([html.Label("Response Time (ms)"), dcc.Input(id="resp-threshold", type="number", value=1200, style={"width": "100px"})]),
            html.Div([html.Label("Throughput (req/s, LOW)"), dcc.Input(id="thr-threshold", type="number", value=20, style={"width": "80px"})]),
        ], style={"display": "flex", "gap": "25px"})
    ], style={"marginBottom": "20px"}),

    html.Div(id="alert-panel",
             style={"padding": "15px", "backgroundColor": "#f8d7da",
                    "color": "#721c24", "border": "1px solid #f5c6cb",
                    "borderRadius": "5px", "marginBottom": "20px",
                    "display": "none"}),

    html.Div(id="insights-panel",
             style={"padding": "15px", "backgroundColor": "#e8f4fc",
                    "color": "#084298", "border": "1px solid #b6d4fe",
                    "borderRadius": "5px", "marginBottom": "20px",
                    "display": "none"}),

    html.Div(id="kpi-row", className="kpi-container", children=[
        html.Div([html.H4("CPU Usage"), html.H2(id="cpu-kpi")], className="kpi-card"),
        html.Div([html.H4("Memory Usage"), html.H2(id="memory-kpi")], className="kpi-card"),
        html.Div([html.H4("Net Sent (MB)"), html.H2(id="net-kpi")], className="kpi-card"),
        html.Div([html.H4("Disk Read (MB)"), html.H2(id="disk-kpi")], className="kpi-card"),
        html.Div([html.H4("Nodes"), html.H2(id="node-kpi")], className="kpi-card"),
        html.Div([html.H4("Temperature"), html.H2(id="temp-kpi")], className="kpi-card"),
        html.Div([html.H4("Battery"), html.H2(id="battery-kpi")], className="kpi-card"),
    ], style={"display": "flex", "gap": "20px", "marginBottom": "20px"}),

    dcc.Interval(id="update-interval", interval=1000, n_intervals=0, disabled=True),

    html.Div(className="graph-grid", children=[
        html.Div(className="graph-card", children=[dcc.Graph(id="cpu-graph")]),
        html.Div(className="graph-card", children=[dcc.Graph(id="memory-graph")]),
        html.Div(className="graph-card", children=[dcc.Graph(id="response-time-graph")]),
        html.Div(className="graph-card", children=[dcc.Graph(id="throughput-graph")]),
        html.Div(className="graph-card", children=[dcc.Graph(id="heatmap-graph")]),
        html.Div(className="graph-card", children=[dcc.Graph(id="node-graph")]),
        html.Div(className="graph-card", children=[dcc.Graph(id="temperature-graph")]),
    ], style={"display": "grid", "gridTemplateColumns": "1fr 1fr", "gap": "20px"}),

], style={"padding": "20px"})


# ----------------------------------------------------------
# START / STOP CALLBACK
# ----------------------------------------------------------
@app.callback(
    Output("update-interval", "disabled"),
    [Input("start-btn", "n_clicks"),
     Input("stop-btn", "n_clicks")]
)
def start_stop(start_clicks, stop_clicks):
    return not (start_clicks > stop_clicks)


# ----------------------------------------------------------
# PAUSE / RESUME CALLBACK
# ----------------------------------------------------------
@app.callback(
    Output("pause-state", "data"),
    [Input("pause-btn", "n_clicks")],
    [State("pause-state", "data")]
)
def toggle_pause(n_clicks, paused):
    if n_clicks == 0:
        return paused
    return not paused


# ----------------------------------------------------------
# MAIN UPDATE CALLBACK
# ----------------------------------------------------------
@app.callback(
    [
        Output("cpu-graph", "figure"),
        Output("memory-graph", "figure"),
        Output("response-time-graph", "figure"),
        Output("throughput-graph", "figure"),
        Output("heatmap-graph", "figure"),
        Output("node-graph", "figure"),
        Output("temperature-graph", "figure"),
        Output("cpu-kpi", "children"),
        Output("memory-kpi", "children"),
        Output("net-kpi", "children"),
        Output("disk-kpi", "children"),
        Output("node-kpi", "children"),
        Output("temp-kpi", "children"),
        Output("battery-kpi", "children"),
    ],
    [Input("update-interval", "n_intervals"),
     Input("mode-select", "value"),
     Input("pause-state", "data")]
)
def update_dashboard(n, mode, paused):
    global node_counter, high_cpu_streak, low_cpu_streak

    if paused and len(data["cpu"]) > 0:
        return (dash.no_update,) * 14

    ts = time.strftime("%H:%M:%S")

    # --- Real or Simulated Metrics ---
    if mode == "real":
        try:
            cpu = psutil.cpu_percent(interval=None)
            memory = psutil.virtual_memory().percent
            net_io = psutil.net_io_counters()
            disk_io = psutil.disk_io_counters()
            net_sent_mb = (net_io.bytes_sent / (1024*1024)) if net_io else 0
            disk_read_mb = (disk_io.read_bytes / (1024*1024)) if disk_io else 0
            response = random.randint(100,1500)
            throughput = random.randint(10,200)
            temperature = random.uniform(40,75)
            battery_info = psutil.sensors_battery()
            battery = battery_info.percent if battery_info else random.uniform(50,100)
        except:
            cpu = random.uniform(20,90)
            memory = random.uniform(30,95)
            net_sent_mb = random.uniform(0.0,5.0)
            disk_read_mb = random.uniform(0.0,5.0)
            response = random.randint(100,1500)
            throughput = random.randint(10,200)
            temperature = random.uniform(40,75)
            battery = random.uniform(50,100)
    else:
        cpu = random.uniform(20,90)
        memory = random.uniform(30,95)
        net_sent_mb = random.uniform(0.0,5.0)
        disk_read_mb = random.uniform(0.0,5.0)
        response = random.randint(100,1500)
        throughput = random.randint(10,200)
        temperature = random.uniform(40,75)
        battery = random.uniform(50,100)

    # --- AUTO-SCALING LOGIC ---

    # if CPU > 80 then it is overused
    if cpu > 80:
        high_cpu_streak += 1
        low_cpu_streak = 0
    elif cpu < 30:
        low_cpu_streak += 1
        high_cpu_streak = 0
    else:
        high_cpu_streak = 0
        low_cpu_streak = 0
    
    # if CPU is high 5 s in a row, then add a node
    if high_cpu_streak >= 5:
        node_counter += 1
        high_cpu_streak = 0
    if low_cpu_streak >= 5 and node_counter > 1:
        node_counter -= 1
        low_cpu_streak = 0

    # --- Append Data ---
    data["timestamp"].append(ts)
    data["cpu"].append(cpu)
    data["memory"].append(memory)
    data["response_time"].append(response)
    data["throughput"].append(throughput)
    data["net_sent_mb"].append(net_sent_mb)
    data["disk_read_mb"].append(disk_read_mb)
    data["temperature"].append(temperature)
    data["battery"].append(battery)
    data["node_count"].append(node_counter)

    # Trim to last 60
    for k in data:
        data[k] = data[k][-60:]

    # trends
    prev_cpu = data["cpu"][-2] if len(data["cpu"]) > 1 else None
    prev_memory = data["memory"][-2] if len(data["memory"]) > 1 else None
    cpu_trend = compute_trend(cpu, prev_cpu)
    memory_trend = compute_trend(memory, prev_memory)

    # forecast
    cpu_forecast = forecast_series(data["cpu"])
    memory_forecast = forecast_series(data["memory"])
    resp_forecast = forecast_series(data["response_time"])
    thr_forecast = forecast_series(data["throughput"])
    future_ts = [f"T+{i}s" for i in range(1, 6)]

    # --- Graphs ---
    cpu_fig = make_figure(data["timestamp"], data["cpu"], "CPU Utilization (%)", "CPU Usage (%)", "green", cpu_forecast, future_ts)
    memory_fig = make_figure(data["timestamp"], data["memory"], "Memory Usage (%)", "Memory Usage (%)", "green", memory_forecast, future_ts)
    resp_fig = make_figure(data["timestamp"], data["response_time"], "Response Time (ms)", "Milliseconds", "orange", resp_forecast, future_ts)
    thr_fig = make_figure(data["timestamp"], data["throughput"], "Throughput (requests/sec)", "Requests per Second", "blue", thr_forecast, future_ts)

    # --- Heatmap ---
    z = [data["cpu"], data["memory"], data["response_time"], data["throughput"]]
    y_labels = ["CPU Usage", "Memory Usage", "Response Time", "Throughput"]
    heatmap_fig = go.Figure(data=go.Heatmap(z=z, x=data["timestamp"], y=y_labels, colorscale="RdYlGn_r"))
    heatmap_fig.update_layout(title="System Metrics Heatmap")

    # --- Node Graph ---
    node_fig = go.Figure()
    node_fig.add_trace(go.Scatter(x=data["timestamp"], y=data["node_count"], mode="lines+markers", line={"width": 3, "color": "blue"}))
    node_fig.update_layout(title="Auto-Scaling: Node Count", template="plotly_white")

    # --- Temperature Graph ---
    temp_fig = go.Figure()
    temp_fig.add_trace(go.Scatter(x=data["timestamp"], y=data["temperature"], mode="lines", line={"width": 3, "color": "purple"}))
    temp_fig.update_layout(title="System Temperature", template="plotly_white")

    # --- KPIs ---
    cpu_kpi = f"{cpu:.1f}% {cpu_trend}"
    memory_kpi = f"{memory:.1f}% {memory_trend}"
    net_kpi = f"{net_sent_mb:.2f} MB"
    disk_kpi = f"{disk_read_mb:.2f} MB"
    node_kpi = f"{node_counter} nodes"
    temp_kpi = f"{temperature:.1f}°C"
    battery_kpi = f"{battery:.1f}%"

    return cpu_fig, memory_fig, resp_fig, thr_fig, heatmap_fig, node_fig, temp_fig, cpu_kpi, memory_kpi, net_kpi, disk_kpi, node_kpi, temp_kpi, battery_kpi


# ----------------------------------------------------------
# ALERT PANEL CALLBACK
# ----------------------------------------------------------
@app.callback(
    [Output("alert-panel", "children"),
     Output("alert-panel", "style")],
    [Input("update-interval", "n_intervals"),
     Input("cpu-threshold", "value"),
     Input("memory-threshold", "value"),
     Input("resp-threshold", "value"),
     Input("thr-threshold", "value")]
)
def update_alerts(n, cpu_limit, memory_limit, resp_limit, thr_limit):
    if n == 0 or len(data["cpu"]) == 0:
        return "", {"display": "none"}

    # Ensure thresholds are numbers
    cpu_limit = cpu_limit if cpu_limit is not None else 85
    memory_limit = memory_limit if memory_limit is not None else 90
    resp_limit = resp_limit if resp_limit is not None else 1200
    thr_limit = thr_limit if thr_limit is not None else 20

    cpu = data["cpu"][-1]
    memory = data["memory"][-1]
    response = data["response_time"][-1]
    throughput = data["throughput"][-1]

    alerts = []
    if cpu > cpu_limit:
        alerts.append(f"⚠ High CPU Usage: {cpu:.1f}%")
    if memory > memory_limit:
        alerts.append(f"⚠ High Memory Usage: {memory:.1f}%")
    if response > resp_limit:
        alerts.append(f"⚠ Slow Response Time: {response} ms")
    if throughput < thr_limit:
        alerts.append(f"⚠ Low Throughput: {throughput} req/s")

    if alerts:
        return html.Ul([html.Li(a) for a in alerts]), {
            "padding": "15px",
            "backgroundColor": "#f8d7da",
            "color": "#721c24",
            "border": "1px solid #f5c6cb",
            "borderRadius": "5px",
            "marginBottom": "20px",
            "display": "block"
        }

    return "", {"display": "none"}



# ----------------------------------------------------------
# INSIGHTS PANEL CALLBACK
# ----------------------------------------------------------
@app.callback(
    [Output("insights-panel", "children"),
     Output("insights-panel", "style")],
    [Input("update-interval", "n_intervals")]
)
def update_insights(n):
    if n == 0 or len(data["cpu"]) < 5:
        return "", {"display": "none"}

    insights = []

    cpu_now, cpu_prev = data["cpu"][-1], data["cpu"][-5]
    cpu_change = cpu_now - cpu_prev
    if cpu_change > 5:
        insights.append(f"📈 CPU is trending upward (+{cpu_change:.1f}%).")
    elif cpu_change < -5:
        insights.append(f"📉 CPU is trending downward ({cpu_change:.1f}%).")
    else:
        insights.append("➖ CPU is stable.")

    mem_now, mem_prev = data["memory"][-1], data["memory"][-5]
    mem_change = mem_now - mem_prev
    if mem_change > 5:
        insights.append(f"📈 Memory usage increasing (+{mem_change:.1f}%).")
    elif mem_change < -5:
        insights.append(f"📉 Memory usage decreasing ({mem_change:.1f}%).")
    else:
        insights.append("➖ Memory usage stable.")

    resp_peaks = sum(1 for r in data["response_time"][-10:] if r > 1200)
    if resp_peaks > 0:
        insights.append(f"⚠ Detected {resp_peaks} response time spike(s) in last 10s.")
    else:
        insights.append("✔ No response time anomalies.")

    thr_now = data["throughput"][-1]
    thr_window = data["throughput"][-10:]
    thr_avg = sum(thr_window) / len(thr_window)
    if thr_now < thr_avg * 0.7:
        insights.append(f"⚠ Throughput dropped significantly (current {thr_now} req/s).")
    else:
        insights.append("✔ Throughput within expected range.")

    return html.Ul([html.Li(i) for i in insights]), {
        "padding": "15px",
        "backgroundColor": "#e8f4fc",
        "color": "#084298",
        "border": "1px solid #b6d4fe",
        "borderRadius": "5px",
        "marginBottom": "20px",
        "display": "block"
    }


# ----------------------------------------------------------
# AUTO-OPEN BROWSER & RUN APP
# ----------------------------------------------------------
if __name__ == "__main__":
    Timer(1, lambda: webbrowser.open("http://127.0.0.1:8050")).start()
    app.run(debug=True)
