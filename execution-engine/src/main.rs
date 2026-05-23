use axum::{
    extract::{Path, State},
    http::StatusCode,
    response::Json,
    routing::{delete, get, post},
    Router,
};
use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use std::{
    collections::HashMap,
    env,
    net::SocketAddr,
    sync::{Arc, Mutex},
};
use uuid::Uuid;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Order {
    pub id: String,
    pub symbol: String,
    pub side: String,
    pub order_type: String,
    pub quantity: f64,
    pub price: Option<f64>,
    pub status: String,
    pub created_at: DateTime<Utc>,
    pub filled_at: Option<DateTime<Utc>>,
    pub sandbox: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Position {
    pub symbol: String,
    pub quantity: f64,
    pub avg_entry_price: f64,
    pub unrealized_pnl: f64,
    pub realized_pnl: f64,
}

#[derive(Debug, Deserialize)]
pub struct PlaceOrderRequest {
    pub symbol: String,
    pub side: String,
    pub order_type: String,
    pub quantity: f64,
    pub price: Option<f64>,
}

#[derive(Debug, Serialize)]
pub struct HealthResponse {
    pub status: String,
    pub sandbox: bool,
    pub version: String,
}

#[derive(Debug, Serialize)]
pub struct ErrorResponse {
    pub error: String,
}

type AppState = (Arc<Mutex<HashMap<String, Order>>>, bool);

#[tokio::main]
async fn main() {
    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| tracing_subscriber::EnvFilter::new("info")),
        )
        .init();

    let sandbox = env::var("EXCHANGE_SANDBOX")
        .unwrap_or_else(|_| "true".to_string())
        .to_lowercase()
        == "true";

    if !sandbox {
        tracing::error!("EXCHANGE_SANDBOX must be true — live trading not enabled");
        std::process::exit(1);
    }

    let port = env::var("PORT")
        .unwrap_or_else(|_| "8090".to_string())
        .parse::<u16>()
        .expect("PORT must be a valid u16");

    tracing::info!(port, sandbox, "execution-engine starting");

    let store: Arc<Mutex<HashMap<String, Order>>> = Arc::new(Mutex::new(HashMap::new()));
    let state: AppState = (store, sandbox);

    let app = Router::new()
        .route("/health", get(health))
        .route("/api/v1/orders", get(list_orders).post(place_order))
        .route("/api/v1/orders/:id", delete(cancel_order))
        .route("/api/v1/positions", get(list_positions))
        .with_state(state);

    let addr = SocketAddr::from(([0, 0, 0, 0], port));
    let listener = tokio::net::TcpListener::bind(addr).await.unwrap();
    tracing::info!(%addr, "listening");
    axum::serve(listener, app).await.unwrap();
}

async fn health(State((_, sandbox)): State<AppState>) -> Json<HealthResponse> {
    Json(HealthResponse {
        status: "healthy".to_string(),
        sandbox,
        version: env!("CARGO_PKG_VERSION").to_string(),
    })
}

async fn list_orders(State((store, _)): State<AppState>) -> Json<Vec<Order>> {
    let orders = store.lock().unwrap();
    let open: Vec<Order> = orders
        .values()
        .filter(|o| o.status == "open")
        .cloned()
        .collect();
    Json(open)
}

async fn place_order(
    State((store, sandbox)): State<AppState>,
    Json(req): Json<PlaceOrderRequest>,
) -> Result<Json<Order>, (StatusCode, Json<ErrorResponse>)> {
    if req.quantity <= 0.0 {
        return Err((
            StatusCode::BAD_REQUEST,
            Json(ErrorResponse {
                error: "quantity must be > 0".to_string(),
            }),
        ));
    }

    let order = Order {
        id: Uuid::new_v4().to_string(),
        symbol: req.symbol,
        side: req.side,
        order_type: req.order_type,
        quantity: req.quantity,
        price: req.price,
        status: "open".to_string(),
        created_at: Utc::now(),
        filled_at: None,
        sandbox,
    };

    tracing::info!(
        id = %order.id,
        symbol = %order.symbol,
        side = %order.side,
        quantity = order.quantity,
        "paper order placed"
    );

    store.lock().unwrap().insert(order.id.clone(), order.clone());
    Ok(Json(order))
}

async fn cancel_order(
    State((store, _)): State<AppState>,
    Path(id): Path<String>,
) -> Result<Json<Order>, (StatusCode, Json<ErrorResponse>)> {
    let mut orders = store.lock().unwrap();
    match orders.get_mut(&id) {
        Some(order) if order.status == "open" => {
            order.status = "cancelled".to_string();
            tracing::info!(id = %id, "order cancelled");
            Ok(Json(order.clone()))
        }
        Some(_) => Err((
            StatusCode::CONFLICT,
            Json(ErrorResponse {
                error: "order is not open".to_string(),
            }),
        )),
        None => Err((
            StatusCode::NOT_FOUND,
            Json(ErrorResponse {
                error: "order not found".to_string(),
            }),
        )),
    }
}

async fn list_positions(State(_): State<AppState>) -> Json<Vec<Position>> {
    Json(vec![])
}
