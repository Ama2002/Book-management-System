
import dash
from dash import dcc, html, Input, Output, State, callback_context, dash_table
import dash_bootstrap_components as dbc
import plotly.graph_objs as go
import pandas as pd
import threading
import time
import json
from datetime import datetime
import queue

from simulation import BookstoreModel, run_bookstore_simulation
from message_bus import MessageType

class BookstoreDashboard:

    def __init__(self):
        # Use a light Bootstrap theme for a clean, light dashboard
        self.app = dash.Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP])
        self.model = None
        self.simulation_thread = None
        self.simulation_queue = queue.Queue()
        self.is_running = False
        self.auto_refresh = True  # Enable auto-refresh by default

        self.setup_layout()
        self.setup_callbacks()
    
    def setup_layout(self):
        # Build a modern responsive layout with a top navbar, left sidebar and main content
        self.app.layout = dbc.Container([
            # Top navigation
            dbc.Navbar([
                dbc.Container([
                    html.Div([
                        html.H4("Bookstore Simulation", style={"margin": 0, "color": "#00e3a3"}),
                        html.Small("Multi-Agent Simulation Dashboard", style={"color": "#bfc7cb"})
                    ]),
                    dbc.NavbarToggler(id="navbar-toggler"),
                    dbc.Collapse(
                        dbc.Nav([], className="ms-auto", navbar=True),
                        id="navbar-collapse",
                        navbar=True
                    )
                ])
            ], color="#0b2a33", dark=True, className="mb-3"),

            dbc.Row([
                # Sidebar
                dbc.Col([
                    dbc.Card([
                        dbc.CardHeader(html.H5("Simulation Controls", className="mb-0")),
                        dbc.CardBody([
                            dbc.Label("Number of Customers"),
                            dbc.Input(id="num-customers", type="number", value=10, min=1, max=200, className="mb-2"),
                            dbc.Label("Number of Employees"),
                            dbc.Input(id="num-employees", type="number", value=3, min=1, max=50, className="mb-2"),
                            dbc.Label("Simulation Steps"),
                            dbc.Input(id="sim-steps", type="number", value=100, min=1, max=5000, className="mb-3"),

                            dbc.Row([
                                dbc.Col(dbc.Button("\u25b6 Start", id="start-btn", color="success", className="w-100 mb-2")),
                                dbc.Col(dbc.Button("\u23f8 Pause", id="pause-btn", color="warning", className="w-100 mb-2"))
                            ], className="g-1 mb-2"),

                            dbc.Row([
                                dbc.Col(dbc.Button("\u23f9 Stop", id="stop-btn", color="danger", className="w-100 mb-2")),
                                dbc.Col(dbc.Button("\ud83d\udd04 Reset", id="reset-btn", color="secondary", className="w-100 mb-2"))
                            ], className="g-1 mb-3"),

                            dbc.Checklist(
                                options=[{"label": "Auto refresh", "value": 1}],
                                value=[1],
                                id="auto-refresh",
                                switch=True,
                                className="mb-3",
                            ),

                            dbc.Alert(id="status-alert", children="Ready to start simulation", color="info"),
                        ])
                    ], className="mb-3"),

                    dbc.Card([
                        dbc.CardHeader(html.H6("Message Log")),
                        dbc.CardBody(html.Div(id="message-log", style={"height": "360px", "overflowY": "auto"}))
                    ], className="mb-3"),

                    dbc.Card([
                        dbc.CardHeader(html.H6("Quick Actions")),
                        dbc.CardBody([
                            dbc.Button("Export Summary", id="export-summary", color="info", className="w-100 mb-2"),
                            dbc.Button("Inspect Ontology", id="inspect-ontology", color="light", className="w-100")
                        ])
                    ])

                ], width=3),

                # Main content
                dbc.Col([
                    dbc.Row([
                        dbc.Col(dbc.Card(dbc.CardBody([
                            html.H6("Total Sales", className="text-muted"),
                            html.H3(id="total-sales", children="$0.00", className="text-success")
                        ])), width=4),
                        dbc.Col(dbc.Card(dbc.CardBody([
                            html.H6("Books Sold", className="text-muted"),
                            html.H3(id="books-sold", children="0", className="text-primary")
                        ])), width=4),
                        dbc.Col(dbc.Card(dbc.CardBody([
                            html.H6("Simulation Steps", className="text-muted"),
                            html.H3(id="step-count", children="0")
                        ])), width=4)
                    ], className="mb-3"),

                    dbc.Row([
                        dbc.Col(dbc.Card(dbc.CardBody([
                            html.H6("Sales Over Time", className="mb-2"),
                            dcc.Graph(id="sales-graph", figure={})
                        ])), width=7),

                        dbc.Col(dbc.Card(dbc.CardBody([
                            html.H6("Inventory Status", className="mb-2"),
                            dcc.Graph(id="inventory-graph", figure={})
                        ])), width=5)
                    ], className="mb-3"),

                    dbc.Row([
                        dbc.Col(dbc.Card(dbc.CardBody([
                            html.H6("Customer Details"),
                            html.Div(id="customer-table")
                        ])), width=12)
                    ], className="mb-3"),

                    dbc.Row([
                        dbc.Col(dbc.Card(dbc.CardBody([
                            html.H6("Inventory"),
                            html.Div(id="inventory-table")
                        ])), width=12)
                    ])

                ], width=9)
            ]),

            # Hidden helper elements and interval
            html.Div(id="simulation-data", style={"display": "none"}),
            dcc.Interval(id="interval-component", interval=2000, n_intervals=0, disabled=False),
            # Download component for exporting summary
            dcc.Download(id="download-summary"),
            # Modal for ontology inspection
            dbc.Modal([
                dbc.ModalHeader(dbc.ModalTitle("Ontology Inspection")),
                dbc.ModalBody(html.Div(id="inspect-content")),
                dbc.ModalFooter(
                    dbc.Button("Close", id="close-inspect-modal", className="ms-auto")
                ),
            ], id="inspect-modal", is_open=False)

        ], fluid=True)

    def setup_callbacks(self):

        @self.app.callback(
            [Output("status-alert", "children"),
             Output("status-alert", "color"),
             Output("start-btn", "disabled"),
             Output("pause-btn", "disabled"),
             Output("stop-btn", "disabled")],
            [Input("start-btn", "n_clicks"),
             Input("pause-btn", "n_clicks"),
             Input("stop-btn", "n_clicks"),
             Input("reset-btn", "n_clicks")],
            [State("num-customers", "value"),
             State("num-employees", "value"),
             State("sim-steps", "value")]
        )
        def control_simulation(start_clicks, pause_clicks, stop_clicks, reset_clicks,
                             num_customers, num_employees, sim_steps):
            ctx = callback_context
            if not ctx.triggered:
                return "Ready to start simulation", "info", False, True, True
            
            button_id = ctx.triggered[0]["prop_id"].split(".")[0]
            
            if button_id == "start-btn":
                if not self.is_running:
                    self.start_simulation(num_customers, num_employees, sim_steps)
                    return "Simulation running...", "success", True, False, False
                else:
                    return "Simulation already running", "warning", True, False, False
            
            elif button_id == "pause-btn":
                if self.is_running:
                    self.pause_simulation()
                    return "Simulation paused", "warning", False, True, False
                else:
                    return "No simulation to pause", "warning", False, True, True
            
            elif button_id == "stop-btn":
                if self.is_running:
                    self.stop_simulation()
                    return "Simulation stopped", "danger", False, True, True
                else:
                    return "No simulation to stop", "info", False, True, True
            
            elif button_id == "reset-btn":
                self.reset_simulation()
                return "Simulation reset", "info", False, True, True
            
            return "Ready to start simulation", "info", False, True, True

        @self.app.callback(
            Output("interval-component", "disabled"),
            Input("auto-refresh", "value")
        )
        def toggle_auto_refresh(auto_refresh):
            self.auto_refresh = auto_refresh
            return not auto_refresh
        
        @self.app.callback(
            [Output("total-sales", "children"),
             Output("books-sold", "children"),
             Output("step-count", "children"),
             Output("sales-graph", "figure"),
             Output("inventory-graph", "figure"),
             Output("customer-table", "children"),
             Output("inventory-table", "children"),
             Output("message-log", "children")],
            [Input("interval-component", "n_intervals"),
             Input("start-btn", "n_clicks"),
             Input("stop-btn", "n_clicks")]
        )
        def update_dashboard(n_intervals, start_clicks, stop_clicks):
            if not self.model:
                empty_fig = go.Figure(); empty_fig.update_layout(template='plotly_white')
                return ("$0.00", "0", "0", empty_fig, empty_fig, html.P("No data"), html.P("No data"), [html.P("No messages yet")])

            try:
                # Get current data
                summary = self.model.get_simulation_summary()

                # Update metrics
                total_sales = f"${summary['financial_metrics']['total_sales']:.2f}"
                books_sold = str(summary['financial_metrics']['total_books_sold'])
                step_count = str(summary['simulation_info']['steps_completed'])

                # Sales figure (simple placeholder using datacollector if available)
                if hasattr(self.model, 'datacollector'):
                    model_data = self.model.datacollector.get_model_vars_dataframe()
                    if not model_data.empty:
                        try:
                            sales_series = model_data['Total Sales'].fillna(0)
                            sales_fig = go.Figure(data=[go.Scatter(y=sales_series, mode='lines+markers')])
                            sales_fig.update_layout(title='Sales Over Time', template='plotly_white')
                        except Exception:
                            sales_fig = go.Figure(); sales_fig.update_layout(title='Sales Over Time', template='plotly_dark')
                    else:
                        sales_fig = go.Figure(); sales_fig.update_layout(title='Sales Over Time', template='plotly_white')
                else:
                    sales_fig = go.Figure(); sales_fig.update_layout(title='Sales Over Time', template='plotly_white')

                # Inventory figure: bar chart of top books by stock
                book_data = summary['inventory_metrics'].get('book_details', [])
                if book_data:
                    titles = [b.get('title', 'Unknown') for b in book_data[:10]]
                    stocks = [b.get('current_stock', 0) for b in book_data[:10]]
                    inventory_fig = go.Figure(data=[go.Bar(x=titles, y=stocks)])
                    inventory_fig.update_layout(title='Top Books - Stock', template='plotly_white')
                else:
                    inventory_fig = go.Figure(); inventory_fig.update_layout(title='Inventory Status', template='plotly_white')

                # Create customer display
                customer_data = summary['customer_metrics'].get('customer_details', [])
                if customer_data:
                    customer_cards = []
                    for customer in customer_data:
                        satisfaction = customer.get('satisfaction', 0)
                        if satisfaction >= 0.8:
                            satisfaction_color = 'success'
                        elif satisfaction >= 0.6:
                            satisfaction_color = 'warning'
                        else:
                            satisfaction_color = 'danger'

                        budget = customer.get('budget', 0)
                        total_spent = customer.get('total_spent', 0)

                        card = dbc.Col([
                            dbc.Card([
                                dbc.CardBody([
                                    html.H6(customer.get('name', 'Unknown Customer'), className='card-title mb-2', style={'fontWeight': 'bold', 'fontSize': '14px'}),
                                    html.Div([
                                        html.Small(f"Budget: ${budget:.0f}", className='text-muted d-block'),
                                        html.Small(f"Spent: ${total_spent:.0f}", className='text-muted d-block'),
                                    ]),
                                    dbc.Badge(f"Satisfaction: {satisfaction:.1f}", color=satisfaction_color, className='w-100', style={'fontSize':'11px'})
                                ], style={'padding':'12px'})
                            ], style={'height':'120px','margin':'5px','borderRadius':'8px','border':'1px solid #e0e0e0'})
                        ], width=3, className='mb-2')

                        customer_cards.append(card)

                    customer_table = html.Div([html.H5('👥 Customer Details', className='mb-3'), dbc.Row(customer_cards, className='g-1')])
                else:
                    customer_table = html.Div([html.H5('👥 Customer Details', className='mb-3'), html.P('No customer data available', className='text-muted')])

                # Inventory display
                if book_data:
                    book_cards = []
                    for book in book_data:
                        stock = book.get('current_stock', 0)
                        stock_color = 'success' if stock > 5 else 'warning' if stock > 0 else 'danger'
                        card = dbc.Col([
                            dbc.Card([
                                dbc.CardBody([
                                    html.H6(book.get('title', 'Unknown Title'), className='card-title mb-2', style={'fontWeight':'bold','fontSize':'16px'}),
                                    html.P(f"by {book.get('author','Unknown')}", className='text-muted small mb-2'),
                                    dbc.Badge(book.get('genre',''), color='primary', className='mb-3'),
                                    html.H5(f"${book.get('price',0):.2f}", className='text-primary mb-3', style={'fontWeight':'bold'}),
                                    html.Div([dbc.Badge(f"{stock} units", color=stock_color, className='mb-2'), dbc.Progress(value=min(100,(stock/50)*100), color=stock_color, style={'height':'8px'})])
                                ], style={'padding':'20px'})
                            ], style={'height':'300px','margin':'10px','borderRadius':'10px','border':'1px solid #e0e0e0'})
                        ], width=4, className='mb-3')
                        book_cards.append(card)

                    inventory_table = html.Div([html.H5('📚 Book Inventory', className='mb-3'), dbc.Row(book_cards, className='g-3')])
                else:
                    inventory_table = html.Div([html.H5('📚 Book Inventory', className='mb-3'), html.P('No inventory data available', className='text-muted')])

                # Message log
                recent_messages = self.model.message_bus.get_message_history(limit=10) if hasattr(self.model, 'message_bus') else []
                message_elements = []
                for msg in recent_messages[-10:]:
                    timestamp = datetime.fromtimestamp(msg.timestamp).strftime('%H:%M:%S')
                    message_elements.append(html.P(f"[{timestamp}] {msg.sender_id}: {msg.message_type.value}", className='mb-1 small'))

                message_log = message_elements if message_elements else [html.P('No messages yet')]

                return (total_sales, books_sold, step_count, sales_fig, inventory_fig, customer_table, inventory_table, message_log)

            except Exception as e:
                print(f"Error updating dashboard: {e}")
                empty_fig = go.Figure(); empty_fig.update_layout(template='plotly_white')
                return ("Error", "Error", "Error", empty_fig, empty_fig, html.P('Error loading data'), html.P('Error loading data'), [html.P('Error loading messages')])

        
        @self.app.callback(
            Output("download-summary", "data"),
            Input("export-summary", "n_clicks"),
            prevent_initial_call=True
        )
        def export_summary(n_clicks):
            # Require a running or initialized model to export meaningful data
            if not self.model:
                return dash.no_update
            try:
                summary = self.model.get_simulation_summary()
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"simulation_summary_{timestamp}.json"
                return dict(content=json.dumps(summary, indent=2, default=str), filename=filename)
            except Exception as e:
                print(f"Error exporting summary: {e}")
                return dash.no_update

        @self.app.callback(
            [Output("inspect-modal", "is_open"), Output("inspect-content", "children")],
            [Input("inspect-ontology", "n_clicks"), Input("close-inspect-modal", "n_clicks")],
            State("inspect-modal", "is_open"),
            prevent_initial_call=True
        )
        def inspect_ontology(open_clicks, close_clicks, is_open):
            ctx = callback_context
            if not ctx.triggered:
                return is_open, dash.no_update
            button_id = ctx.triggered[0]["prop_id"].split(".")[0]

            if button_id == "inspect-ontology":
                # Build inspection content
                if not self.model or not getattr(self.model, 'ontology', None):
                    content = html.Div([
                        html.P("No active simulation. Start the simulation to inspect ontology.")
                    ])
                else:
                    onto = self.model.ontology
                    try:
                        books = onto.get_all_books()
                        customers = onto.get_all_customers()
                        employees = onto.get_all_employees()
                        inventory = onto.get_all_inventory()

                        # Prepare small preview list of books
                        preview = []
                        for b in books[:5]:
                            title = getattr(b, 'bookTitle', 'Unknown')
                            price = getattr(b, 'hasPrice', 0)
                            stock = 0
                            if hasattr(b, 'hasInventory') and b.hasInventory:
                                inv = b.hasInventory[0]
                                stock = getattr(inv, 'availableQuantity', 0)
                            preview.append(html.Li(f"{title} - ${price:.2f} (stock: {stock})"))

                        content = html.Div([
                            html.P(f"Books: {len(books)}"),
                            html.P(f"Customers: {len(customers)}"),
                            html.P(f"Employees: {len(employees)}"),
                            html.P(f"Inventory items: {len(inventory)}"),
                            html.Hr(),
                            html.H6("Sample Books"),
                            html.Ul(preview or [html.Li("No books found")])
                        ])
                    except Exception as e:
                        print(f"Error inspecting ontology: {e}")
                        content = html.Div([html.P("Failed to inspect ontology.")])

                return True, content

            # Close modal
            return False, dash.no_update
    
    def _create_top_performers_list(self, data, key, limit, is_currency=False):
        
        if not data:
            return html.P("No data available", style={"color": "#adb5bd"})
        
        sorted_data = sorted(data, key=lambda x: x.get(key, 0), reverse=True)[:limit]
        items = []
        
        for i, item in enumerate(sorted_data, 1):
            value = item.get(key, 0)
            name = item.get('name', item.get('title', f"Item {i}"))
            
            if is_currency:
                display_value = f"${value:.2f}"
            elif isinstance(value, float):
                display_value = f"{value:.2f}"
            else:
                display_value = str(value)
            
            items.append(
                html.P([
                    html.Strong(f"{i}. ", style={"color": "#f6e05e"}),
                    f"{name}: ",
                    html.Strong(display_value, style={"color": "#00bc8c"})
                ], style={"color": "#e9ecef", "margin": "5px 0"})
            )
        
        return items
    
    def _create_health_analysis(self, summary):
        
        # Calculate health scores
        efficiency_score = min(100, summary['employee_metrics'].get('average_efficiency', 5) * 10)
        popularity_score = min(100, summary['inventory_metrics'].get('average_popularity', 5) * 10)
        performance_score = min(100, summary['simulation_info'].get('steps_per_second', 1) * 10)
        
        overall_health = (efficiency_score + popularity_score + performance_score) / 3
        
        # Health indicators
        health_items = [
            ("Employee Efficiency", efficiency_score, "#3182ce"),
            ("Book Popularity", popularity_score, "#f6e05e"),
            ("System Performance", performance_score, "#17a2b8")
        ]
        
        health_display = []
        for name, score, color in health_items:
            health_display.append(
                dbc.Progress(
                    value=score,
                    label=f"{name}: {score:.1f}%",
                    color="success" if score >= 70 else "warning" if score >= 40 else "danger",
                    style={"margin": "5px 0"}
                )
            )
        
        # Overall status
        if overall_health >= 80:
            status_color = "#00bc8c"
            status_text = "🟢 EXCELLENT"
            status_desc = "System performing optimally"
        elif overall_health >= 60:
            status_color = "#f6e05e"
            status_text = "🟡 GOOD"
            status_desc = "System performing well"
        elif overall_health >= 40:
            status_color = "#fd7e14"
            status_text = "🟠 FAIR"
            status_desc = "Some areas need improvement"
        else:
            status_color = "#e74c3c"
            status_text = "🔴 POOR"
            status_desc = "System needs attention"
        
        return [
            html.H6(f"Overall Health: {overall_health:.1f}/100", 
                    style={"color": status_color, "fontSize": "1.2rem"}),
            html.P([
                html.Strong(status_text, style={"color": status_color}),
                f" - {status_desc}"
            ], style={"color": "#e9ecef"}),
            html.Div(health_display, className="mt-3")
        ]
    
    def _create_recommendations(self, summary):
        
        recommendations = []
        
        # Analyze and create recommendations
        efficiency = summary['employee_metrics'].get('average_efficiency', 5)
        turnover = summary['inventory_metrics'].get('inventory_turnover', 0)
        
        if efficiency < 5:
            recommendations.append("⚡ Enhance employee training and efficiency")
        
        if turnover < 0.3:
            recommendations.append("📦 Optimize inventory management")
        
        sales_per_step = summary['financial_metrics']['total_sales'] / summary['simulation_info']['steps_completed']
        if sales_per_step < 1:
            recommendations.append("💰 Focus on increasing sales conversion")
        
        if not recommendations:
            recommendations.append("✅ System is performing well across all metrics")
        
        rec_items = []
        for i, rec in enumerate(recommendations, 1):
            rec_items.append(
                html.P([
                    html.Strong(f"{i}. ", style={"color": "#f6e05e"}),
                    rec
                ], style={"color": "#e9ecef", "margin": "8px 0"})
            )
        
        return rec_items

    def start_simulation(self, num_customers, num_employees, sim_steps):
        
        def run_sim():
            try:
                self.model = BookstoreModel(
                    num_customers=num_customers,
                    num_employees=num_employees,
                    random_seed=42
                )
                self.is_running = True
                
                for step in range(sim_steps):
                    if not self.is_running:
                        break
                    
                    self.model.step()
                    time.sleep(0.1)  # Small delay for real-time feel
                
                self.is_running = False
                
            except Exception as e:
                print(f"Simulation error: {e}")
                self.is_running = False
        
        if not self.is_running:
            self.simulation_thread = threading.Thread(target=run_sim)
            self.simulation_thread.daemon = True
            self.simulation_thread.start()
    
    def pause_simulation(self):
        
        self.is_running = False
    
    def stop_simulation(self):
        
        self.is_running = False
        if self.model:
            self.model.cleanup()
    
    def reset_simulation(self):
        
        self.stop_simulation()
        self.model = None
    
    def run_server(self, debug=True, port=8050):
        
        print(f"🌐 Starting Bookstore Dashboard on http://localhost:{port}")
        self.app.run_server(debug=debug, port=port, host='0.0.0.0')

def create_dashboard():
    
    return BookstoreDashboard()

if __name__ == "__main__":
    dashboard = create_dashboard()
    dashboard.run_server(debug=True, port=8050)