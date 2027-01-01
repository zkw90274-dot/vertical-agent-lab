//! Blocking HTTP client for the local Python engine (`127.0.0.1`).
//!
//! The UI thread never performs network I/O directly: `ask_stream` runs the
//! POST + SSE read on a dedicated background thread and forwards events over
//! an `mpsc` channel. All other calls are short, synchronous JSON requests
//! meant to be issued from worker threads or quick UI actions.
//!
//! The client disables proxy discovery (`no_proxy`) so system proxy settings
//! can never reroute loopback traffic.

use std::io::Read as _;
use std::sync::mpsc::{self, Receiver, RecvTimeoutError, Sender, TryRecvError};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use reqwest::blocking::{Client, RequestBuilder, Response};
use reqwest::header::{ACCEPT, CONTENT_TYPE};
use serde::de::DeserializeOwned;

use super::models::{
    AskResult, AskStreamEvent, CancelResult, EnhanceResult, EvalOverview, HistoryItem, HistoryList,
    HistoryPatch, HistoryPatchResponse, Meta, OkResponse, PageContext, SaveSettingsResult,
    SettingsUpdate, SettingsView, TestSettingsResult,
};
use super::sse::SseParser;

/// Timeouts for the blocking client. Every value is configurable so tests and
/// slow local engines can tune them.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Timeouts {
    /// TCP connect timeout for regular JSON requests.
    pub connect: Duration,
    /// Whole-request timeout for regular JSON requests.
    pub request: Duration,
    /// Timeout for the quick `/api/meta` probe used by backend discovery.
    pub probe: Duration,
    /// TCP connect timeout for the streaming `/api/ask` request.
    pub stream_connect: Duration,
}

impl Default for Timeouts {
    fn default() -> Self {
        Self {
            connect: Duration::from_secs(2),
            request: Duration::from_secs(60),
            probe: Duration::from_millis(1500),
            stream_connect: Duration::from_secs(3),
        }
    }
}

/// Client configuration: base URL plus timeouts.
#[derive(Debug, Clone)]
pub struct ClientConfig {
    pub base_url: String,
    pub timeouts: Timeouts,
}

impl Default for ClientConfig {
    fn default() -> Self {
        Self::new(crate::api::DEFAULT_BASE_URL)
    }
}

impl ClientConfig {
    pub fn new(base_url: impl Into<String>) -> Self {
        Self {
            base_url: base_url.into().trim().trim_end_matches('/').to_string(),
            timeouts: Timeouts::default(),
        }
    }

    pub fn with_timeouts(mut self, timeouts: Timeouts) -> Self {
        self.timeouts = timeouts;
        self
    }
}

/// Errors surfaced by [`ApiClient`].
#[derive(Debug)]
pub enum ApiError {
    /// Transport / TLS / timeout error from `reqwest`.
    Http(reqwest::Error),
    /// I/O error while reading a response stream.
    Io(String),
    /// Non-2xx response with the backend's `detail` message parsed.
    Status { status: u16, message: String },
    /// 2xx response whose body could not be decoded as the expected model.
    Decode(String),
    /// Protocol violation (missing required field, bad URL, ...).
    Protocol(String),
}

impl ApiError {
    /// User-facing Chinese message suitable for a status bar or toast.
    pub fn user_message(&self) -> String {
        match self {
            ApiError::Http(err) => {
                if err.is_timeout() {
                    "请求超时，请确认本地服务是否正常".to_string()
                } else if err.is_connect() {
                    "无法连接本地服务，请确认芯典后端已启动".to_string()
                } else {
                    format!("网络请求失败：{err}")
                }
            }
            ApiError::Status { status, message } => {
                if matches!(status, 400 | 403 | 404 | 409 | 413 | 422) {
                    message.clone()
                } else {
                    format!("服务返回错误（{status}）：{message}")
                }
            }
            ApiError::Io(message) => format!("读取响应流失败：{message}"),
            ApiError::Decode(message) => format!("响应格式异常：{message}"),
            ApiError::Protocol(message) => message.clone(),
        }
    }

    /// True when the failure means "could not talk to the local engine".
    pub fn is_connection_failure(&self) -> bool {
        match self {
            ApiError::Http(err) => err.is_connect() || err.is_timeout() || err.is_request(),
            ApiError::Io(_) => true,
            _ => false,
        }
    }

    pub fn status(&self) -> Option<u16> {
        match self {
            ApiError::Status { status, .. } => Some(*status),
            _ => None,
        }
    }
}

impl std::fmt::Display for ApiError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.user_message())
    }
}

impl std::error::Error for ApiError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            ApiError::Http(err) => Some(err),
            _ => None,
        }
    }
}

/// Event forwarded from the SSE background thread to the UI.
#[derive(Debug, Clone, PartialEq)]
pub enum AskEvent {
    Phase {
        turn_id: String,
        seq: u64,
        phase: String,
        detail: String,
    },
    Result {
        turn_id: String,
        seq: u64,
        result: AskResult,
    },
    Error {
        turn_id: String,
        seq: u64,
        message: String,
        detail: String,
    },
    Cancelled {
        turn_id: String,
        seq: u64,
    },
    /// Local/network/protocol failure; no `turn_id` is associated.
    TransportError {
        message: String,
    },
    /// The stream ended (always the last event; after a terminal event it is
    /// informational, without a terminal event it means the stream dropped).
    Closed,
}

impl AskEvent {
    /// `result`, `error` and `cancelled` end a turn.
    pub fn is_terminal(&self) -> bool {
        matches!(
            self,
            AskEvent::Result { .. } | AskEvent::Error { .. } | AskEvent::Cancelled { .. }
        )
    }

    pub fn turn_id(&self) -> Option<&str> {
        match self {
            AskEvent::Phase { turn_id, .. }
            | AskEvent::Result { turn_id, .. }
            | AskEvent::Error { turn_id, .. }
            | AskEvent::Cancelled { turn_id, .. }
                if !turn_id.is_empty() =>
            {
                Some(turn_id)
            }
            _ => None,
        }
    }
}

/// Handle to an in-flight `/api/ask` stream.
///
/// Events arrive on the channel until [`AskEvent::Closed`]; the background
/// reader thread exits after a terminal event (`result` / `error` /
/// `cancelled`) or on transport failure. Dropping the handle closes the
/// channel; the reader stops at the next event it tries to send or when the
/// connection ends.
pub struct AskStream {
    receiver: Receiver<AskEvent>,
    turn_id: Arc<Mutex<Option<String>>>,
}

impl AskStream {
    /// Block until the next event (or channel close).
    pub fn recv(&self) -> Result<AskEvent, mpsc::RecvError> {
        self.receiver.recv()
    }

    /// Block for at most `timeout` waiting for the next event.
    pub fn recv_timeout(&self, timeout: Duration) -> Result<AskEvent, RecvTimeoutError> {
        self.receiver.recv_timeout(timeout)
    }

    /// Non-blocking poll for the next event.
    pub fn try_recv(&self) -> Result<AskEvent, TryRecvError> {
        self.receiver.try_recv()
    }

    /// The `turn_id` learned from the first SSE event, once received.
    /// Needed for [`ApiClient::cancel_ask`].
    pub fn turn_id(&self) -> Option<String> {
        self.turn_id
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner())
            .clone()
    }
}

/// Blocking client for the local engine.
#[derive(Clone)]
pub struct ApiClient {
    config: ClientConfig,
    plain: Client,
    stream: Client,
}

impl ApiClient {
    pub fn new(config: ClientConfig) -> Result<Self, ApiError> {
        let base_url = config.base_url.trim().trim_end_matches('/').to_string();
        if !(base_url.starts_with("http://") || base_url.starts_with("https://")) {
            return Err(ApiError::Protocol(format!("无效的后端地址：{base_url}")));
        }
        let config = ClientConfig { base_url, ..config };
        let user_agent = format!("xindian-desktop/{}", env!("CARGO_PKG_VERSION"));
        let plain = Client::builder()
            .no_proxy()
            .connect_timeout(config.timeouts.connect)
            .timeout(config.timeouts.request)
            .redirect(reqwest::redirect::Policy::none())
            .user_agent(user_agent.clone())
            .build()
            .map_err(ApiError::Http)?;
        let stream = Client::builder()
            .no_proxy()
            .connect_timeout(config.timeouts.stream_connect)
            // No whole-request timeout: an LLM turn may take minutes; the
            // stream ends on its terminal event, on cancel, or on EOF.
            .timeout(None::<Duration>)
            .redirect(reqwest::redirect::Policy::none())
            .user_agent(user_agent)
            .build()
            .map_err(ApiError::Http)?;
        Ok(Self {
            config,
            plain,
            stream,
        })
    }

    pub fn config(&self) -> &ClientConfig {
        &self.config
    }

    pub fn base_url(&self) -> &str {
        &self.config.base_url
    }

    fn url(&self, path: &str) -> String {
        format!("{}{}", self.config.base_url, path)
    }

    /// Quick `/api/meta` probe bounded by [`Timeouts::probe`].
    pub fn probe(&self) -> Result<Meta, ApiError> {
        let rb = self
            .plain
            .get(self.url("/api/meta"))
            .timeout(self.config.timeouts.probe);
        send_json(rb)
    }

    /// `GET /api/meta`.
    pub fn meta(&self) -> Result<Meta, ApiError> {
        send_json(self.plain.get(self.url("/api/meta")))
    }

    /// `GET /api/history`.
    pub fn history(&self) -> Result<Vec<HistoryItem>, ApiError> {
        let list: HistoryList = send_json(self.plain.get(self.url("/api/history")))?;
        Ok(list.items)
    }

    /// `PATCH /api/history/{id}` — rename and/or pin. Returns the updated item.
    pub fn update_history(&self, id: &str, patch: &HistoryPatch) -> Result<HistoryItem, ApiError> {
        let url = self.url(&format!("/api/history/{}", encode_path_segment(id)));
        let response: HistoryPatchResponse = send_json(self.plain.patch(url).json(patch))?;
        response
            .item
            .ok_or_else(|| ApiError::Protocol("更新历史记录的响应缺少 item 字段".to_string()))
    }

    /// `DELETE /api/history/{id}`.
    pub fn delete_history(&self, id: &str) -> Result<(), ApiError> {
        let url = self.url(&format!("/api/history/{}", encode_path_segment(id)));
        let _: OkResponse = send_json(self.plain.delete(url))?;
        Ok(())
    }

    /// `DELETE /api/history` — clear all history entries.
    pub fn clear_history(&self) -> Result<(), ApiError> {
        let _: OkResponse = send_json(self.plain.delete(self.url("/api/history")))?;
        Ok(())
    }

    /// `GET /api/eval`.
    pub fn eval(&self) -> Result<EvalOverview, ApiError> {
        send_json(self.plain.get(self.url("/api/eval")))
    }

    /// `GET /api/settings`.
    pub fn settings(&self) -> Result<SettingsView, ApiError> {
        send_json(self.plain.get(self.url("/api/settings")))
    }

    /// `PUT /api/settings`.
    pub fn save_settings(&self, update: &SettingsUpdate) -> Result<SaveSettingsResult, ApiError> {
        send_json(self.plain.put(self.url("/api/settings")).json(update))
    }

    /// `POST /api/settings/test`. `None` tests the currently saved settings;
    /// otherwise the provided form values are tested (an empty JSON object is
    /// still sent because the endpoint requires a body).
    pub fn test_settings(
        &self,
        update: Option<&SettingsUpdate>,
    ) -> Result<TestSettingsResult, ApiError> {
        let body = match update {
            Some(update) => {
                serde_json::to_value(update).map_err(|err| ApiError::Decode(err.to_string()))?
            }
            None => serde_json::json!({}),
        };
        send_json(self.plain.post(self.url("/api/settings/test")).json(&body))
    }

    /// `POST /api/enhance`.
    pub fn enhance(&self, draft: &str) -> Result<EnhanceResult, ApiError> {
        let body = serde_json::json!({ "draft": draft });
        send_json(self.plain.post(self.url("/api/enhance")).json(&body))
    }

    /// `GET /api/page?doc=..&page=..&quote=..`.
    pub fn page(&self, doc: &str, page: u32, quote: &str) -> Result<PageContext, ApiError> {
        let query = [
            ("doc", doc.to_string()),
            ("page", page.to_string()),
            ("quote", quote.to_string()),
        ];
        send_json(self.plain.get(self.url("/api/page")).query(&query))
    }

    /// `POST /api/ask/{turn_id}/cancel`.
    pub fn cancel_ask(&self, turn_id: &str) -> Result<CancelResult, ApiError> {
        let url = self.url(&format!("/api/ask/{}/cancel", encode_path_segment(turn_id)));
        send_json(self.plain.post(url))
    }

    /// `POST /api/ask` — starts the streaming request on a background thread
    /// and returns immediately. Events are delivered as [`AskEvent`]s ending
    /// with [`AskEvent::Closed`].
    pub fn ask_stream(&self, question: &str) -> AskStream {
        let (tx, rx) = mpsc::channel();
        let turn_id = Arc::new(Mutex::new(None));
        let url = self.url("/api/ask");
        let body = serde_json::json!({ "question": question }).to_string();
        let http = self.stream.clone();
        let turn_slot = Arc::clone(&turn_id);
        let spawned = std::thread::Builder::new()
            .name("xindian-ask-stream".to_string())
            .spawn(move || run_ask_stream(http, url, body, tx, turn_slot));
        if let Err(err) = spawned {
            let (tx, rx) = mpsc::channel();
            let _ = tx.send(AskEvent::TransportError {
                message: format!("无法启动流式读取线程：{err}"),
            });
            let _ = tx.send(AskEvent::Closed);
            return AskStream {
                receiver: rx,
                turn_id: Arc::new(Mutex::new(None)),
            };
        }
        AskStream {
            receiver: rx,
            turn_id,
        }
    }
}

fn run_ask_stream(
    http: Client,
    url: String,
    body: String,
    tx: Sender<AskEvent>,
    turn_id: Arc<Mutex<Option<String>>>,
) {
    let outcome: Result<(), ApiError> = (|| {
        let mut response = http
            .post(&url)
            .header(CONTENT_TYPE, "application/json")
            .header(ACCEPT, "text/event-stream")
            .body(body)
            .send()
            .map_err(ApiError::Http)?;
        let status = response.status();
        if !status.is_success() {
            let text = response.text().unwrap_or_default();
            return Err(ApiError::Status {
                status: status.as_u16(),
                message: parse_error_body(status.as_u16(), &text),
            });
        }

        let mut parser = SseParser::new();
        let mut buf = [0u8; 4096];
        let mut terminal = false;
        loop {
            let read = response
                .read(&mut buf)
                .map_err(|err| ApiError::Io(err.to_string()))?;
            if read == 0 {
                break;
            }
            for sse in parser.push(&buf[..read]) {
                terminal |= emit_sse(&sse.data, &tx, &turn_id);
                if terminal {
                    break;
                }
            }
            if terminal {
                break;
            }
        }
        if !terminal {
            // Lenient end-of-stream flush (server closed without final blank line).
            for sse in parser.finish() {
                terminal |= emit_sse(&sse.data, &tx, &turn_id);
                if terminal {
                    break;
                }
            }
        }
        Ok(())
    })();

    if let Err(err) = outcome {
        let _ = tx.send(AskEvent::TransportError {
            message: err.user_message(),
        });
    }
    let _ = tx.send(AskEvent::Closed);
}

/// Parse one SSE `data` payload, remember the first `turn_id` and forward the
/// mapped event. Returns `true` when the event is terminal.
fn emit_sse(data: &str, tx: &Sender<AskEvent>, turn_id: &Mutex<Option<String>>) -> bool {
    match AskStreamEvent::parse(data) {
        Ok(event) => {
            let tid = event.turn_id();
            if !tid.is_empty() {
                let mut slot = turn_id
                    .lock()
                    .unwrap_or_else(|poisoned| poisoned.into_inner());
                if slot.is_none() {
                    *slot = Some(tid.to_string());
                }
            }
            let terminal = event.is_terminal();
            if let Some(mapped) = map_stream_event(event) {
                let _ = tx.send(mapped);
            }
            terminal
        }
        Err(message) => {
            let _ = tx.send(AskEvent::TransportError { message });
            false
        }
    }
}

fn map_stream_event(event: AskStreamEvent) -> Option<AskEvent> {
    match event {
        AskStreamEvent::Phase {
            turn_id,
            seq,
            phase,
            detail,
        } => Some(AskEvent::Phase {
            turn_id,
            seq,
            phase,
            detail,
        }),
        AskStreamEvent::Result {
            turn_id,
            seq,
            result,
        } => Some(AskEvent::Result {
            turn_id,
            seq,
            result,
        }),
        AskStreamEvent::Error {
            turn_id,
            seq,
            message,
            detail,
        } => Some(AskEvent::Error {
            turn_id,
            seq,
            message,
            detail,
        }),
        AskStreamEvent::Cancelled { turn_id, seq } => Some(AskEvent::Cancelled { turn_id, seq }),
        AskStreamEvent::Unknown => None,
    }
}

fn send_json<T: DeserializeOwned>(rb: RequestBuilder) -> Result<T, ApiError> {
    let response: Response = rb.send().map_err(ApiError::Http)?;
    let status = response.status();
    let text = response.text().map_err(ApiError::Http)?;
    if !status.is_success() {
        return Err(ApiError::Status {
            status: status.as_u16(),
            message: parse_error_body(status.as_u16(), &text),
        });
    }
    serde_json::from_str::<T>(&text)
        .map_err(|err| ApiError::Decode(format!("{err}; 响应片段：{}", truncate_chars(&text, 240))))
}

/// Extract a readable message from a FastAPI error body.
///
/// Handles `{"detail": "文本"}`, `{"detail": [{"msg": "...", ...}]}` (Pydantic
/// validation errors) and falls back to the raw body (truncated).
pub(crate) fn parse_error_body(status: u16, body: &str) -> String {
    let trimmed = body.trim();
    if let Ok(value) = serde_json::from_str::<serde_json::Value>(trimmed) {
        if let Some(detail) = value.get("detail") {
            if let Some(text) = detail.as_str() {
                if !text.trim().is_empty() {
                    return text.trim().to_string();
                }
            } else if let Some(items) = detail.as_array() {
                let messages: Vec<String> = items
                    .iter()
                    .filter_map(|item| {
                        let msg = item.get("msg").and_then(|m| m.as_str())?;
                        let location = item
                            .get("loc")
                            .and_then(|l| l.as_array())
                            .map(|parts| {
                                parts
                                    .iter()
                                    .filter_map(|p| p.as_str())
                                    .collect::<Vec<_>>()
                                    .join(".")
                            })
                            .unwrap_or_default();
                        if location.is_empty() {
                            Some(msg.to_string())
                        } else {
                            Some(format!("{location}: {msg}"))
                        }
                    })
                    .collect();
                if !messages.is_empty() {
                    return messages.join("；");
                }
            } else if !detail.is_null() {
                return detail.to_string();
            }
        }
        if let Some(message) = value.get("message").and_then(|m| m.as_str()) {
            if !message.trim().is_empty() {
                return message.trim().to_string();
            }
        }
    }
    if trimmed.is_empty() {
        format!("HTTP {status}")
    } else {
        format!("HTTP {status}：{}", truncate_chars(trimmed, 240))
    }
}

fn truncate_chars(text: &str, max_chars: usize) -> String {
    let mut out: String = text.chars().take(max_chars).collect();
    if text.chars().count() > max_chars {
        out.push('…');
    }
    out
}

/// Percent-encode one URL path segment (RFC 3986 unreserved characters kept).
pub(crate) fn encode_path_segment(segment: &str) -> String {
    let mut out = String::with_capacity(segment.len());
    for byte in segment.bytes() {
        match byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' => {
                out.push(byte as char);
            }
            other => {
                out.push('%');
                out.push_str(&format!("{other:02X}"));
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{self, Write as _};
    use std::net::{SocketAddr, TcpListener, TcpStream};
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::thread::{self, JoinHandle};
    use std::time::Instant;

    #[derive(Debug, Clone)]
    struct MockRequest {
        method: String,
        target: String,
        headers: Vec<(String, String)>,
        body: String,
    }

    impl MockRequest {
        fn header(&self, name: &str) -> Option<&str> {
            self.headers
                .iter()
                .find(|(key, _)| key == name)
                .map(|(_, value)| value.as_str())
        }
    }

    type Responder = dyn Fn(&MockRequest, &mut TcpStream) + Send + Sync + 'static;

    struct MockServer {
        addr: SocketAddr,
        base_url: String,
        stop: Arc<AtomicBool>,
        requests: Arc<Mutex<Vec<MockRequest>>>,
        handle: Option<JoinHandle<()>>,
    }

    impl MockServer {
        fn start(responder: impl Fn(&MockRequest, &mut TcpStream) + Send + Sync + 'static) -> Self {
            let listener = TcpListener::bind("127.0.0.1:0").expect("bind mock server");
            let addr = listener.local_addr().expect("mock addr");
            listener
                .set_nonblocking(true)
                .expect("nonblocking listener");
            let stop = Arc::new(AtomicBool::new(false));
            let requests = Arc::new(Mutex::new(Vec::new()));
            let stop_thread = Arc::clone(&stop);
            let requests_thread = Arc::clone(&requests);
            let responder: Arc<Responder> = Arc::new(responder);
            let handle = thread::spawn(move || {
                while !stop_thread.load(Ordering::Relaxed) {
                    match listener.accept() {
                        Ok((mut stream, _)) => {
                            let _ = stream.set_nonblocking(false);
                            let _ = stream.set_read_timeout(Some(Duration::from_secs(5)));
                            if let Some(request) = read_http_request(&mut stream) {
                                requests_thread
                                    .lock()
                                    .unwrap_or_else(|p| p.into_inner())
                                    .push(request.clone());
                                responder(&request, &mut stream);
                                let _ = stream.flush();
                            }
                        }
                        Err(err) if err.kind() == io::ErrorKind::WouldBlock => {
                            thread::sleep(Duration::from_millis(2));
                        }
                        Err(_) => break,
                    }
                }
            });
            Self {
                addr,
                base_url: format!("http://{addr}"),
                stop,
                requests,
                handle: Some(handle),
            }
        }

        fn base_url(&self) -> &str {
            &self.base_url
        }

        fn requests(&self) -> Vec<MockRequest> {
            self.requests
                .lock()
                .unwrap_or_else(|p| p.into_inner())
                .clone()
        }
    }

    impl Drop for MockServer {
        fn drop(&mut self) {
            self.stop.store(true, Ordering::Relaxed);
            // Wake the accept loop if it is about to block.
            let _ = TcpStream::connect(self.addr);
            if let Some(handle) = self.handle.take() {
                let _ = handle.join();
            }
        }
    }

    fn find_header_end(data: &[u8]) -> Option<usize> {
        data.windows(4).position(|window| window == b"\r\n\r\n")
    }

    fn read_http_request(stream: &mut TcpStream) -> Option<MockRequest> {
        let mut data = Vec::new();
        let mut buf = [0u8; 2048];
        let header_end = loop {
            if let Some(pos) = find_header_end(&data) {
                break pos;
            }
            let n = stream.read(&mut buf).ok()?;
            if n == 0 {
                return None;
            }
            data.extend_from_slice(&buf[..n]);
        };
        let head = String::from_utf8_lossy(&data[..header_end]).into_owned();
        let mut lines = head.split("\r\n");
        let mut first = lines.next()?.split_whitespace();
        let method = first.next()?.to_string();
        let target = first.next()?.to_string();
        let mut headers = Vec::new();
        let mut content_length = 0usize;
        for line in lines {
            if let Some((name, value)) = line.split_once(':') {
                let name = name.trim().to_ascii_lowercase();
                let value = value.trim().to_string();
                if name == "content-length" {
                    content_length = value.parse().unwrap_or(0);
                }
                headers.push((name, value));
            }
        }
        let mut body = data[header_end + 4..].to_vec();
        while body.len() < content_length {
            let n = stream.read(&mut buf).ok()?;
            if n == 0 {
                break;
            }
            body.extend_from_slice(&buf[..n]);
        }
        body.truncate(content_length.min(body.len()));
        Some(MockRequest {
            method,
            target,
            headers,
            body: String::from_utf8_lossy(&body).into_owned(),
        })
    }

    fn write_json(stream: &mut TcpStream, status: u16, body: &str) {
        let reason = match status {
            200 => "OK",
            400 => "Bad Request",
            403 => "Forbidden",
            404 => "Not Found",
            422 => "Unprocessable Entity",
            500 => "Internal Server Error",
            _ => "Status",
        };
        let head = format!(
            "HTTP/1.1 {status} {reason}\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
            body.len()
        );
        let _ = stream.write_all(head.as_bytes());
        let _ = stream.write_all(body.as_bytes());
    }

    fn write_sse_head(stream: &mut TcpStream) {
        let head = "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream; charset=utf-8\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n";
        let _ = stream.write_all(head.as_bytes());
        let _ = stream.flush();
    }

    fn test_client(base_url: &str) -> ApiClient {
        ApiClient::new(ClientConfig::new(base_url).with_timeouts(Timeouts {
            connect: Duration::from_millis(500),
            request: Duration::from_secs(3),
            probe: Duration::from_millis(300),
            stream_connect: Duration::from_millis(500),
        }))
        .expect("build test client")
    }

    fn collect_until_closed(stream: &AskStream) -> Vec<AskEvent> {
        let mut events = Vec::new();
        loop {
            match stream.recv_timeout(Duration::from_secs(5)) {
                Ok(AskEvent::Closed) => break,
                Ok(event) => events.push(event),
                Err(err) => panic!("stream ended unexpectedly: {err}; got {events:?}"),
            }
        }
        events
    }

    #[test]
    fn encode_path_segment_keeps_unreserved_and_escapes_reserved() {
        assert_eq!(encode_path_segment("abc-123_x.y~"), "abc-123_x.y~");
        assert_eq!(encode_path_segment("a/b c?d"), "a%2Fb%20c%3Fd");
        assert_eq!(encode_path_segment("芯"), "%E8%8A%AF");
    }

    #[test]
    fn parse_error_body_variants() {
        assert_eq!(
            parse_error_body(422, r#"{"detail":"问题不能为空"}"#),
            "问题不能为空"
        );
        assert_eq!(
            parse_error_body(
                422,
                r#"{"detail":[{"loc":["body","question"],"msg":"String should have at least 1 character"}]}"#
            ),
            "body.question: String should have at least 1 character"
        );
        assert_eq!(parse_error_body(404, ""), "HTTP 404");
        assert!(parse_error_body(500, "<html>boom</html>").contains("HTTP 500"));
        assert!(parse_error_body(403, r#"{"ok":false}"#).starts_with("HTTP 403"));
        assert_eq!(
            parse_error_body(502, r#"{"message":"提示词增强失败"}"#),
            "提示词增强失败"
        );
    }

    #[test]
    fn rejects_invalid_base_url() {
        let err = ApiClient::new(ClientConfig::new("127.0.0.1:8765"))
            .err()
            .unwrap();
        assert!(matches!(err, ApiError::Protocol(_)));
    }

    #[test]
    fn meta_and_probe_send_get_api_meta() {
        let server = MockServer::start(|req, stream| {
            assert_eq!(req.method, "GET");
            assert_eq!(req.target, "/api/meta");
            write_json(
                stream,
                200,
                r#"{"app":"芯典","tagline":"数据手册阅读台","model":"deepseek","config_ok":true,"index_ready":true}"#,
            );
        });
        let client = test_client(server.base_url());

        let meta = client.meta().expect("meta");
        assert_eq!(meta.app, "芯典");
        assert_eq!(meta.model, "deepseek");
        assert!(meta.config_ok && meta.index_ready);

        let probed = client.probe().expect("probe");
        assert_eq!(probed.tagline, "数据手册阅读台");

        let requests = server.requests();
        assert_eq!(requests.len(), 2);
        for request in &requests {
            assert_eq!(request.method, "GET");
            assert_eq!(request.target, "/api/meta");
            assert!(request.header("host").unwrap().starts_with("127.0.0.1:"));
        }
    }

    #[test]
    fn history_crud_uses_expected_methods_paths_and_bodies() {
        let server = MockServer::start(|req, stream| {
            match (req.method.as_str(), req.target.as_str()) {
                ("GET", "/api/history") => write_json(
                    stream,
                    200,
                    r#"{"items":[{"id":"h1","saved_at":"2026-12-31T00:00:00+00:00","question":"问题一","title":"","pinned":false,"result":{"state":"answered","answer":"答"}}]}"#,
                ),
                ("PATCH", "/api/history/h1") => write_json(
                    stream,
                    200,
                    r#"{"ok":true,"item":{"id":"h1","question":"问题一","title":"新标题","pinned":true,"result":{"state":"answered"}}}"#,
                ),
                ("DELETE", "/api/history/h1") => write_json(stream, 200, r#"{"ok":true}"#),
                ("DELETE", "/api/history") => write_json(stream, 200, r#"{"ok":true}"#),
                ("PATCH", "/api/history/a%2Fb%20c") => write_json(
                    stream,
                    200,
                    r#"{"ok":true,"item":{"id":"a/b c","question":"q"}}"#,
                ),
                other => write_json(
                    stream,
                    404,
                    &format!(r#"{{"detail":"unexpected {:?}"}}"#, other),
                ),
            }
        });
        let client = test_client(server.base_url());

        let items = client.history().expect("history");
        assert_eq!(items.len(), 1);
        assert_eq!(items[0].id, "h1");
        assert_eq!(items[0].display_title(), "问题一");
        assert_eq!(items[0].result.state, "answered");

        let updated = client
            .update_history(
                "h1",
                &HistoryPatch {
                    title: Some("新标题".into()),
                    pinned: Some(true),
                },
            )
            .expect("patch");
        assert_eq!(updated.title, "新标题");
        assert!(updated.pinned);

        client.delete_history("h1").expect("delete one");
        client.clear_history().expect("clear");
        let escaped = client
            .update_history(
                "a/b c",
                &HistoryPatch {
                    title: Some("t".into()),
                    pinned: None,
                },
            )
            .expect("escaped id");
        assert_eq!(escaped.id, "a/b c");

        let requests = server.requests();
        assert_eq!(requests.len(), 5);
        assert_eq!(
            (requests[0].method.as_str(), requests[0].target.as_str()),
            ("GET", "/api/history")
        );
        assert_eq!(requests[0].body, "");
        assert_eq!(
            (requests[1].method.as_str(), requests[1].target.as_str()),
            ("PATCH", "/api/history/h1")
        );
        assert!(
            requests[1]
                .header("content-type")
                .unwrap()
                .starts_with("application/json")
        );
        let patch_body: serde_json::Value = serde_json::from_str(&requests[1].body).unwrap();
        assert_eq!(
            patch_body,
            serde_json::json!({"title": "新标题", "pinned": true})
        );
        assert_eq!(
            (requests[2].method.as_str(), requests[2].target.as_str()),
            ("DELETE", "/api/history/h1")
        );
        assert_eq!(
            (requests[3].method.as_str(), requests[3].target.as_str()),
            ("DELETE", "/api/history")
        );
        assert_eq!(requests[4].target, "/api/history/a%2Fb%20c");
        let patched_again: serde_json::Value = serde_json::from_str(&requests[4].body).unwrap();
        assert_eq!(patched_again, serde_json::json!({"title": "t"}));
    }

    #[test]
    fn eval_settings_and_test_settings() {
        let server = MockServer::start(|req, stream| {
            match (req.method.as_str(), req.target.as_str()) {
                ("GET", "/api/eval") => write_json(
                    stream,
                    200,
                    r#"{"history":[{"label":"基线","short":"base","path":"p","model":"m","started_at":"t","all":{"n":120,"answer_accuracy":0.5},"by_type":{}}],"current":null,"types":[{"key":"simple","label":"单跳 simple"}]}"#,
                ),
                ("GET", "/api/settings") => write_json(
                    stream,
                    200,
                    r#"{"config_ok":true,"config_error":null,"base_url":"http://127.0.0.1:3424/v1","model":"m","api_key_set":true,"input_price":"0.15","output_price":"0.6","timeout_s":"30"}"#,
                ),
                ("PUT", "/api/settings") => write_json(
                    stream,
                    200,
                    r#"{"ok":true,"errors":{},"settings":{"config_ok":true,"base_url":"http://127.0.0.1:3424/v1","model":"m2","api_key_set":true,"input_price":"0.15","output_price":"0.6","timeout_s":"45"}}"#,
                ),
                ("POST", "/api/settings/test") => {
                    write_json(stream, 200, r#"{"ok":true,"message":"连接成功：模型可用"}"#)
                }
                other => write_json(
                    stream,
                    404,
                    &format!(r#"{{"detail":"unexpected {:?}"}}"#, other),
                ),
            }
        });
        let client = test_client(server.base_url());

        let eval = client.eval().expect("eval");
        assert_eq!(eval.history[0].all.n, 120.0);
        assert!(eval.current.is_none());

        let settings = client.settings().expect("settings");
        assert!(settings.api_key_set);
        assert_eq!(settings.base_url, "http://127.0.0.1:3424/v1");

        let update = SettingsUpdate {
            model: Some("m2".into()),
            timeout_s: Some("45".into()),
            ..Default::default()
        };
        let saved = client.save_settings(&update).expect("save");
        assert!(saved.ok);
        assert_eq!(saved.settings.unwrap().model, "m2");

        let tested = client.test_settings(Some(&update)).expect("test form");
        assert!(tested.ok);
        assert_eq!(tested.message, "连接成功：模型可用");

        let tested_saved = client.test_settings(None).expect("test saved");
        assert!(tested_saved.ok);

        let requests = server.requests();
        assert_eq!(requests.len(), 5);
        assert_eq!(requests[0].target, "/api/eval");
        assert_eq!(requests[1].target, "/api/settings");
        assert_eq!(requests[2].method, "PUT");
        let put_body: serde_json::Value = serde_json::from_str(&requests[2].body).unwrap();
        assert_eq!(
            put_body,
            serde_json::json!({"model": "m2", "timeout_s": "45"})
        );
        assert_eq!(requests[3].method, "POST");
        assert_eq!(requests[3].target, "/api/settings/test");
        let test_body: serde_json::Value = serde_json::from_str(&requests[3].body).unwrap();
        assert_eq!(
            test_body,
            serde_json::json!({"model": "m2", "timeout_s": "45"})
        );
        let empty_body: serde_json::Value = serde_json::from_str(&requests[4].body).unwrap();
        assert_eq!(empty_body, serde_json::json!({}));
    }

    #[test]
    fn enhance_page_and_cancel_requests() {
        let server = MockServer::start(|req, stream| {
            match (req.method.as_str(), req.target.split('?').next().unwrap()) {
                ("POST", "/api/enhance") => write_json(
                    stream,
                    200,
                    r#"{"original":"原问题","enhanced":"更明确的问题","notes":["补充型号"],"model":"m","latency_ms":12.5}"#,
                ),
                ("GET", "/api/page") => write_json(
                    stream,
                    200,
                    r#"{"doc":"STM32 WB.pdf","page":12,"found":true,"before":"前文","match":"引用片段","after":"后文","truncated_before":false,"truncated_after":true}"#,
                ),
                ("POST", "/api/ask/turn-42/cancel") => {
                    write_json(stream, 200, r#"{"ok":true,"cancelled":true}"#)
                }
                other => write_json(
                    stream,
                    404,
                    &format!(r#"{{"detail":"unexpected {:?}"}}"#, other),
                ),
            }
        });
        let client = test_client(server.base_url());

        let enhanced = client.enhance("原问题").expect("enhance");
        assert_eq!(enhanced.enhanced, "更明确的问题");
        assert_eq!(enhanced.notes, vec!["补充型号".to_string()]);

        let page = client.page("STM32 WB.pdf", 12, "引用&片段").expect("page");
        assert!(page.found);
        assert_eq!(page.quote, "引用片段");
        assert_eq!(page.page, 12);

        let cancelled = client.cancel_ask("turn-42").expect("cancel");
        assert!(cancelled.ok && cancelled.cancelled);

        let requests = server.requests();
        assert_eq!(requests.len(), 3);
        let enhance_body: serde_json::Value = serde_json::from_str(&requests[0].body).unwrap();
        assert_eq!(enhance_body, serde_json::json!({"draft": "原问题"}));
        assert_eq!(requests[0].target, "/api/enhance");

        let target = &requests[1].target;
        assert!(target.starts_with("/api/page?"), "{target}");
        assert!(target.contains("doc=STM32+WB.pdf"), "{target}");
        assert!(target.contains("page=12"), "{target}");
        assert!(
            target.contains("quote=%E5%BC%95%E7%94%A8%26%E7%89%87%E6%AE%B5"),
            "{target}"
        );

        assert_eq!(requests[2].method, "POST");
        assert_eq!(requests[2].target, "/api/ask/turn-42/cancel");
    }

    #[test]
    fn http_errors_surface_backend_detail() {
        let server = MockServer::start(|req, stream| {
            match req.target.split('?').next().unwrap_or("") {
                "/api/enhance" => write_json(
                    stream,
                    422,
                    r#"{"detail":[{"loc":["body","draft"],"msg":"String should have at least 1 character"}]}"#,
                ),
                "/api/page" => write_json(stream, 404, r#"{"detail":"未找到该页文本"}"#),
                _ => write_json(stream, 500, "internal failure"),
            }
        });
        let client = test_client(server.base_url());

        let err = client.enhance("").unwrap_err();
        assert_eq!(err.status(), Some(422));
        assert_eq!(
            err.user_message(),
            "body.draft: String should have at least 1 character"
        );
        assert!(!err.is_connection_failure());

        let err = client.page("nope.pdf", 1, "").unwrap_err();
        assert_eq!(err.status(), Some(404));
        assert_eq!(err.user_message(), "未找到该页文本");

        let err = client.settings().unwrap_err();
        assert_eq!(err.status(), Some(500));
        assert!(err.user_message().contains("500"), "{}", err.user_message());
    }

    #[test]
    fn ask_stream_emits_events_and_tracks_turn_id() {
        let server = MockServer::start(|req, stream| {
            assert_eq!(req.method, "POST");
            assert_eq!(req.target, "/api/ask");
            let body: serde_json::Value = serde_json::from_str(&req.body).unwrap();
            assert_eq!(body, serde_json::json!({"question": "HSE ESR 最大值？"}));
            assert!(req.header("accept").unwrap().contains("text/event-stream"));

            write_sse_head(stream);
            let chunks: Vec<Vec<u8>> = vec![
                ": keep-alive\r\n\r\n".as_bytes().to_vec(),
                b"data: {\"turn_id\":\"t1\",\"seq\":1,\"type\":\"phase\",\"phase\":\"retrieve\",\"detail\":\"\xe6\xa3\x80\xe7\xb4\xa2\"}\n\n".to_vec(),
                // Split a multi-byte event across writes.
                "data: {\"turn_id\":\"t1\",\"seq\":2,\"type\":\"phase\",\"phase\":\"generate\",\"detail\":\"正在生成回答…\"}\n\n".as_bytes().to_vec(),
                "data: {\"turn_id\":\"t1\",\"seq\":3,\"type\":\"phase\",\"phase\":\"verify\",\"detail\":\"\"}\n\n".as_bytes().to_vec(),
                "data: {\"turn_id\":\"t1\",\"seq\":4,\"type\":\"result\",\"result\":{\"state\":\"answered\",\"state_label\":\"已回答\",\"answer\":\"最大值 50 kΩ\",\"citations\":[{\"doc\":\"stm32wb.pdf\",\"page\":12,\"quote\":\"HSE ESR max 50\",\"source_id\":\"S1\"}]}}\n\n".as_bytes().to_vec(),
                // Event after the terminal one must not be forwarded.
                "data: {\"turn_id\":\"t1\",\"seq\":5,\"type\":\"phase\",\"phase\":\"late\"}\n\n".as_bytes().to_vec(),
            ];
            for chunk in chunks {
                let parts = chunk.len().max(2);
                for piece in chunk.chunks(parts / 2 + 1) {
                    if stream.write_all(piece).is_err() {
                        return;
                    }
                    let _ = stream.flush();
                    thread::sleep(Duration::from_millis(2));
                }
            }
        });
        let client = test_client(server.base_url());

        let stream = client.ask_stream("HSE ESR 最大值？");
        let events = collect_until_closed(&stream);

        assert_eq!(stream.turn_id().as_deref(), Some("t1"));
        assert_eq!(events.len(), 4, "{events:?}");
        match &events[0] {
            AskEvent::Phase {
                turn_id,
                seq,
                phase,
                detail,
            } => {
                assert_eq!(turn_id, "t1");
                assert_eq!(*seq, 1);
                assert_eq!(phase, "retrieve");
                assert_eq!(detail, "检索");
            }
            other => panic!("expected phase, got {other:?}"),
        }
        match &events[1] {
            AskEvent::Phase {
                seq, phase, detail, ..
            } => {
                assert_eq!(*seq, 2);
                assert_eq!(phase, "generate");
                assert_eq!(detail, "正在生成回答…");
            }
            other => panic!("expected phase, got {other:?}"),
        }
        assert!(matches!(&events[2], AskEvent::Phase { seq: 3, phase, .. } if phase == "verify"));
        match &events[3] {
            AskEvent::Result {
                turn_id,
                seq,
                result,
            } => {
                assert_eq!(turn_id, "t1");
                assert_eq!(*seq, 4);
                assert_eq!(result.state, "answered");
                assert_eq!(result.answer, "最大值 50 kΩ");
                assert_eq!(result.citations[0].source_id, "S1");
            }
            other => panic!("expected result, got {other:?}"),
        }
        assert!(!events.iter().any(|e| matches!(e, AskEvent::Closed)));
    }

    #[test]
    fn ask_stream_surfaces_cancelled_and_error_events() {
        // Cancelled stream.
        let server = MockServer::start(|_req, stream| {
            write_sse_head(stream);
            let _ = stream.write_all(b"data: {\"turn_id\":\"t2\",\"seq\":1,\"type\":\"phase\",\"phase\":\"generate\"}\n\n");
            let _ = stream.flush();
            thread::sleep(Duration::from_millis(10));
            let _ = stream
                .write_all(b"data: {\"turn_id\":\"t2\",\"seq\":2,\"type\":\"cancelled\"}\n\n");
            let _ = stream.flush();
        });
        let client = test_client(server.base_url());
        let stream = client.ask_stream("q");
        let events = collect_until_closed(&stream);
        assert_eq!(
            events,
            vec![
                AskEvent::Phase {
                    turn_id: "t2".into(),
                    seq: 1,
                    phase: "generate".into(),
                    detail: String::new(),
                },
                AskEvent::Cancelled {
                    turn_id: "t2".into(),
                    seq: 2,
                },
            ]
        );
        assert_eq!(stream.turn_id().as_deref(), Some("t2"));

        // Error event.
        let server = MockServer::start(|_req, stream| {
            write_sse_head(stream);
            let _ = stream.write_all(b"data: {\"turn_id\":\"t3\",\"seq\":1,\"type\":\"error\",\"message\":\"\xe6\xa8\xa1\xe5\x9e\x8b\xe8\xb0\x83\xe7\x94\xa8\xe5\xa4\xb1\xe8\xb4\xa5\",\"detail\":\"timeout\"}\n\n");
            let _ = stream.flush();
        });
        let client = test_client(server.base_url());
        let stream = client.ask_stream("q");
        let events = collect_until_closed(&stream);
        assert_eq!(
            events,
            vec![AskEvent::Error {
                turn_id: "t3".into(),
                seq: 1,
                message: "模型调用失败".into(),
                detail: "timeout".into(),
            }]
        );
    }

    #[test]
    fn ask_stream_reports_http_error_as_transport_error() {
        let server = MockServer::start(|_req, stream| {
            write_json(stream, 500, r#"{"detail":"服务暂不可用"}"#);
        });
        let client = test_client(server.base_url());
        let stream = client.ask_stream("q");
        let events = collect_until_closed(&stream);
        assert_eq!(events.len(), 1, "{events:?}");
        match &events[0] {
            AskEvent::TransportError { message } => {
                assert!(message.contains("服务暂不可用"), "{message}");
                assert!(message.contains("500"), "{message}");
            }
            other => panic!("expected transport error, got {other:?}"),
        }
        assert_eq!(stream.turn_id(), None);
    }

    #[test]
    fn ask_stream_reports_connection_failure_then_closes() {
        // Reserve a port and release it so connections are refused quickly.
        let listener = TcpListener::bind("127.0.0.1:0").expect("bind temp");
        let addr = listener.local_addr().unwrap();
        drop(listener);
        let client = test_client(&format!("http://{addr}"));
        let stream = client.ask_stream("q");
        let events = collect_until_closed(&stream);
        assert_eq!(events.len(), 1, "{events:?}");
        match &events[0] {
            AskEvent::TransportError { message } => {
                // Windows may retry SYN until the connect timeout, so either
                // the refusal or the timeout wording is acceptable here.
                assert!(
                    message.contains("无法连接本地服务") || message.contains("超时"),
                    "{message}"
                );
            }
            other => panic!("expected transport error, got {other:?}"),
        }
    }

    #[test]
    fn request_timeout_is_configurable() {
        let server = MockServer::start(|_req, stream| {
            thread::sleep(Duration::from_millis(300));
            write_json(stream, 200, r#"{"app":"芯典"}"#);
        });
        let client = ApiClient::new(
            ClientConfig::new(server.base_url()).with_timeouts(Timeouts {
                connect: Duration::from_millis(200),
                request: Duration::from_millis(80),
                probe: Duration::from_millis(60),
                stream_connect: Duration::from_millis(200),
            }),
        )
        .unwrap();

        let started = Instant::now();
        let err = client.meta().unwrap_err();
        assert!(
            matches!(err, ApiError::Http(ref e) if e.is_timeout()),
            "{err:?}"
        );
        assert!(err.is_connection_failure());
        assert!(err.user_message().contains("超时"));
        assert!(
            started.elapsed() < Duration::from_millis(290),
            "timeout not honoured"
        );
    }
}
