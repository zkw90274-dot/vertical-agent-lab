//! 设置视图：接入 `GET/PUT /api/settings`、`POST /api/settings/test`，以及只读的
//! 运行环境（知识库快照与一致性检查）。
//!
//! - 分组「模型连接」（base_url / model / api_key）与「计费与超时」（输入、输出
//!   单价与请求超时），字段回填自 `GET /api/settings`；API Key 使用掩码输入，
//!   从不回显真实 Key。
//! - 未保存保护：维护已保存基线，`is_dirty` / `has_unsaved_changes` 供集成层在
//!   切换视图或新对话前确认；「还原为已保存」丢弃草稿。
//! - 保存与「测试连接」在后台线程执行，字段错误（`errors`，含 `_form`）与成功/
//!   失败提示就地展示；保存成功后更新基线并触发 `on_saved` 回调。
//! - 运行环境只读展示 `Meta.knowledge_base` 与 `Meta.kb_check_command`，不提供
//!   上传、重建或删除。

use std::collections::BTreeMap;
use std::rc::Rc;
use std::sync::Arc;
use std::sync::mpsc::{self, TryRecvError};
use std::time::Duration;

use gpui_kit::base::TestTextExt as _;
use gpui_kit::component::button::{Button, ButtonVariants as _};
use gpui_kit::component::input::{Input, InputEvent, InputState};
use gpui_kit::component::{Disableable as _, Sizable as _, StyledExt as _, h_flex, v_flex};
use gpui_kit::prelude::FluentBuilder as _;
use gpui_kit::{
    AnyElement, App, AppContext as _, ClickEvent, Context, Entity, InteractiveElement as _,
    IntoElement, ParentElement as _, Render, Role, ScrollHandle, SharedString,
    StatefulInteractiveElement as _, Styled as _, Subscription, TestSupportExt as _, Window, div,
    px,
};

use crate::api::{
    ApiClient, KbCheck, KnowledgeBase, Meta, SaveSettingsResult, SettingsUpdate,
    SettingsView as SettingsData, TestSettingsResult,
};
use crate::ui::theme::{self, PaperPalette};

const POLL_INTERVAL: Duration = Duration::from_millis(25);
const PAGE_DESCRIPTION: &str = "本地模型连接与运行环境；配置写入本机 .env，API Key 不会回显。";
/// Placeholder of the API key input when a key is already stored.
const API_KEY_PLACEHOLDER_SET: &str = "已配置 · 留空保持不变";
/// Placeholder of the API key input when no key is stored.
const API_KEY_PLACEHOLDER_UNSET: &str = "未配置";
/// Field keys accepted by the backend `errors` map (besides `_form`).
const FIELD_KEYS: [&str; 6] = [
    "base_url",
    "model",
    "api_key",
    "input_price",
    "output_price",
    "timeout_s",
];

// ---------------------------------------------------------------------------
// Pure helpers (unit-tested)
// ---------------------------------------------------------------------------

/// One editable settings field.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Field {
    BaseUrl,
    Model,
    ApiKey,
    InputPrice,
    OutputPrice,
    TimeoutS,
}

impl Field {
    fn key(self) -> &'static str {
        match self {
            Field::BaseUrl => "base_url",
            Field::Model => "model",
            Field::ApiKey => "api_key",
            Field::InputPrice => "input_price",
            Field::OutputPrice => "output_price",
            Field::TimeoutS => "timeout_s",
        }
    }
}

/// Editable form values. Mirrors the web draft: the API key starts empty and is
/// never pre-filled from the server.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
struct SettingsDraft {
    base_url: String,
    model: String,
    api_key: String,
    input_price: String,
    output_price: String,
    timeout_s: String,
}

impl SettingsDraft {
    fn from_saved(saved: &SettingsData) -> Self {
        Self {
            base_url: saved.base_url.clone(),
            model: saved.model.clone(),
            api_key: String::new(),
            input_price: saved.input_price.clone(),
            output_price: saved.output_price.clone(),
            timeout_s: saved.timeout_s.clone(),
        }
    }

    fn get(&self, field: Field) -> &str {
        match field {
            Field::BaseUrl => &self.base_url,
            Field::Model => &self.model,
            Field::ApiKey => &self.api_key,
            Field::InputPrice => &self.input_price,
            Field::OutputPrice => &self.output_price,
            Field::TimeoutS => &self.timeout_s,
        }
    }

    fn set(&mut self, field: Field, value: String) {
        match field {
            Field::BaseUrl => self.base_url = value,
            Field::Model => self.model = value,
            Field::ApiKey => self.api_key = value,
            Field::InputPrice => self.input_price = value,
            Field::OutputPrice => self.output_price = value,
            Field::TimeoutS => self.timeout_s = value,
        }
    }

    /// Request body for `PUT /api/settings` and `POST /api/settings/test`.
    fn to_update(&self) -> SettingsUpdate {
        SettingsUpdate {
            base_url: Some(self.base_url.clone()),
            model: Some(self.model.clone()),
            api_key: Some(self.api_key.clone()),
            input_price: Some(self.input_price.clone()),
            output_price: Some(self.output_price.clone()),
            timeout_s: Some(self.timeout_s.clone()),
        }
    }
}

/// Placeholder for the masked API key input.
fn api_key_placeholder(api_key_set: bool) -> &'static str {
    if api_key_set {
        API_KEY_PLACEHOLDER_SET
    } else {
        API_KEY_PLACEHOLDER_UNSET
    }
}

/// Form-level error messages: `_form` first, then any error key the form does
/// not render next to a field.
fn form_level_errors(errors: &BTreeMap<String, String>) -> Vec<String> {
    let mut out = Vec::new();
    if let Some(message) = errors.get("_form") {
        out.push(message.clone());
    }
    for (key, message) in errors {
        if key != "_form" && !FIELD_KEYS.contains(&key.as_str()) {
            out.push(format!("{key}：{message}"));
        }
    }
    out
}

/// `built_at` timestamp → `YYYY-MM-DD HH:MM UTC` (same rule as the web UI);
/// `—` when unknown.
fn format_built_at(value: Option<&str>) -> String {
    let Some(raw) = value.map(str::trim).filter(|text| !text.is_empty()) else {
        return "—".to_string();
    };
    let spaced = raw.replace('T', " ");
    let without_tz = spaced
        .strip_suffix("+00:00")
        .or_else(|| spaced.strip_suffix('Z'))
        .unwrap_or(&spaced);
    let without_fraction = match without_tz.split_once('.') {
        Some((head, _)) => head,
        None => without_tz,
    };
    let stamp: String = without_fraction.chars().take(16).collect();
    if stamp.is_empty() {
        "—".to_string()
    } else {
        format!("{stamp} UTC")
    }
}

/// Summary line for the knowledge-base consistency check, e.g.
/// `通过（N 项，M 项提示）` or `未通过（K 项失败，M 项提示，共 N 项）`.
fn summarize_check(check: &KbCheck) -> String {
    let total = check.checks.len();
    let warns = check
        .checks
        .iter()
        .filter(|item| item.status == "warn")
        .count();
    let fails = check
        .checks
        .iter()
        .filter(|item| item.status == "fail")
        .count();
    if check.ok {
        format!("通过（{total} 项，{warns} 项提示）")
    } else {
        let fails = fails.max(1);
        format!("未通过（{fails} 项失败，{warns} 项提示，共 {total} 项）")
    }
}

/// Badge text + tone key for one check item status.
fn check_status_label(status: &str) -> &'static str {
    match status {
        "ok" | "pass" => "通过",
        "warn" | "warning" => "提示",
        "fail" | "error" => "失败",
        _ => "未知",
    }
}

fn pdf_dir_text(configured: bool) -> &'static str {
    if configured { "已配置" } else { "未配置" }
}

fn missing_pdfs_text(kb: &KnowledgeBase) -> String {
    if !kb.pdf_dir_configured {
        return "—（未配置 PDF 目录）".to_string();
    }
    match kb.missing_pdfs {
        Some(count) => count.to_string(),
        None => "—".to_string(),
    }
}

fn count_text(value: Option<u64>) -> String {
    match value {
        Some(value) => value.to_string(),
        None => "—".to_string(),
    }
}

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum StatusTone {
    Ok,
    Error,
}

#[derive(Debug, Clone)]
struct StatusMessage {
    tone: StatusTone,
    text: SharedString,
}

/// The six text inputs of the settings form (created lazily on first render,
/// because `InputState` needs a window).
#[derive(Clone)]
struct FieldInputs {
    base_url: Entity<InputState>,
    model: Entity<InputState>,
    api_key: Entity<InputState>,
    input_price: Entity<InputState>,
    output_price: Entity<InputState>,
    timeout_s: Entity<InputState>,
}

impl FieldInputs {
    fn get(&self, field: Field) -> &Entity<InputState> {
        match field {
            Field::BaseUrl => &self.base_url,
            Field::Model => &self.model,
            Field::ApiKey => &self.api_key,
            Field::InputPrice => &self.input_price,
            Field::OutputPrice => &self.output_price,
            Field::TimeoutS => &self.timeout_s,
        }
    }
}

/// Callback fired after settings were saved successfully (integration layer
/// refreshes `/api/meta` and status).
pub type SettingsSavedHandler = Rc<dyn Fn(&mut Window, &mut App)>;
/// Callback triggered by the optional appearance entry (integration layer
/// toggles the theme).
pub type ThemeToggleHandler = Rc<dyn Fn(&mut Window, &mut App)>;

/// 设置视图。
pub struct SettingsView {
    api: Option<Arc<ApiClient>>,
    /// Last loaded/saved settings (the dirty-check baseline).
    saved: Option<SettingsData>,
    draft: SettingsDraft,
    loaded: bool,
    loading: bool,
    reload_pending: bool,
    load_error: Option<String>,
    saving: bool,
    testing: bool,
    /// Draft values must be pushed into the input entities on the next render.
    needs_fill: bool,
    errors: BTreeMap<String, String>,
    status: Option<StatusMessage>,
    meta: Option<Meta>,
    inputs: Option<FieldInputs>,
    subs: Vec<Subscription>,
    on_saved: Option<SettingsSavedHandler>,
    on_toggle_theme: Option<ThemeToggleHandler>,
    /// Tracked scroll handle: a GPUI element only receives wheel events when
    /// its scroll offset is tracked by a handle.
    page_scroll: ScrollHandle,
}

// Integration surface for `app.rs`: wired once the shell composes the
// feature views; not every method is consumed by the current skeleton yet.
#[allow(dead_code)]
impl SettingsView {
    pub fn new(_cx: &mut Context<Self>) -> Self {
        Self {
            api: None,
            saved: None,
            draft: SettingsDraft::default(),
            loaded: false,
            loading: false,
            reload_pending: false,
            load_error: None,
            saving: false,
            testing: false,
            needs_fill: false,
            errors: BTreeMap::new(),
            status: None,
            meta: None,
            inputs: None,
            subs: Vec::new(),
            on_saved: None,
            on_toggle_theme: None,
            page_scroll: ScrollHandle::new(),
        }
    }

    // -- integration surface ------------------------------------------------

    /// Inject (or clear) the API client. A `Some` client triggers an automatic
    /// background load of `GET /api/settings`; `None` marks the backend as
    /// unavailable.
    pub fn set_api(&mut self, api: Option<Arc<ApiClient>>, cx: &mut Context<Self>) {
        let has_api = api.is_some();
        self.api = api;
        if has_api {
            self.refresh(cx);
        } else {
            self.loading = false;
            cx.notify();
        }
    }

    /// Supply the latest `/api/meta` (read-only runtime environment section).
    pub fn set_meta(&mut self, meta: Option<&Meta>, cx: &mut Context<Self>) {
        self.meta = meta.cloned();
        cx.notify();
    }

    /// Called after a successful save so the integration layer can refresh
    /// meta and the sidebar status.
    pub fn set_on_saved(&mut self, handler: Option<SettingsSavedHandler>) {
        self.on_saved = handler;
    }

    /// Optional theme toggle entry (the top bar already provides one).
    pub fn set_on_toggle_theme(&mut self, handler: Option<ThemeToggleHandler>) {
        self.on_toggle_theme = handler;
    }

    /// True when the form differs from the last loaded/saved baseline. Used by
    /// the integration layer before switching views or starting a new chat.
    pub fn has_unsaved_changes(&self, _cx: &App) -> bool {
        self.is_dirty()
    }

    /// Dirty check without needing an app context.
    pub fn is_dirty(&self) -> bool {
        self.saved
            .as_ref()
            .is_some_and(|saved| self.draft != SettingsDraft::from_saved(saved))
    }

    /// Discard unsaved edits and go back to the saved baseline.
    pub fn discard_changes(&mut self, _window: &mut Window, cx: &mut Context<Self>) {
        self.discard_changes_deferred(cx);
    }

    /// Discard unsaved edits without needing a window (used from App callbacks).
    pub fn discard_changes_deferred(&mut self, cx: &mut Context<Self>) {
        if let Some(saved) = &self.saved {
            self.draft = SettingsDraft::from_saved(saved);
        }
        self.errors.clear();
        self.status = None;
        self.needs_fill = true;
        cx.notify();
    }

    /// Reload `GET /api/settings` in the background.
    pub fn refresh(&mut self, cx: &mut Context<Self>) {
        let Some(api) = self.api.clone() else {
            cx.notify();
            return;
        };
        if self.loading {
            self.reload_pending = true;
            return;
        }
        self.loading = true;
        self.load_error = None;
        cx.notify();

        let (tx, rx) = mpsc::channel::<Result<SettingsData, crate::api::ApiError>>();
        let spawned = std::thread::Builder::new()
            .name("xindian-settings".to_string())
            .spawn(move || {
                let _ = tx.send(api.settings());
            });
        if let Err(err) = spawned {
            self.loading = false;
            self.load_error = Some(format!("无法启动后台线程：{err}"));
            cx.notify();
            return;
        }

        cx.spawn(async move |this, cx| {
            let outcome = loop {
                match rx.try_recv() {
                    Ok(value) => break Some(value),
                    Err(TryRecvError::Empty) => {
                        cx.background_executor().timer(POLL_INTERVAL).await;
                    }
                    Err(TryRecvError::Disconnected) => break None,
                }
            };
            let _ = this.update(cx, |this, cx| {
                this.loading = false;
                match outcome {
                    Some(Ok(data)) => {
                        this.apply_saved(data);
                        this.loaded = true;
                        this.load_error = None;
                        this.errors.clear();
                        this.status = None;
                    }
                    Some(Err(err)) => {
                        let message = err.user_message();
                        if this.saved.is_none() {
                            this.load_error = Some(message);
                        } else {
                            this.status = Some(StatusMessage {
                                tone: StatusTone::Error,
                                text: format!("刷新配置失败：{message}").into(),
                            });
                        }
                    }
                    None => {
                        if this.saved.is_none() {
                            this.load_error = Some("后台任务意外中断".to_string());
                        }
                    }
                }
                cx.notify();
                if this.reload_pending {
                    this.reload_pending = false;
                    this.refresh(cx);
                }
            });
        })
        .detach();
    }

    /// Last loaded/saved settings, if any.
    pub fn saved(&self) -> Option<&SettingsData> {
        self.saved.as_ref()
    }

    /// Latest request error (only while nothing is loaded yet).
    pub fn load_error(&self) -> Option<&str> {
        self.load_error.as_deref()
    }

    /// True while save / test is in flight.
    pub fn is_busy(&self) -> bool {
        self.saving || self.testing
    }

    fn apply_saved(&mut self, data: SettingsData) {
        self.draft = SettingsDraft::from_saved(&data);
        self.saved = Some(data);
        self.needs_fill = true;
    }

    // -- field editing ------------------------------------------------------

    fn on_field_changed(&mut self, field: Field, value: String, cx: &mut Context<Self>) {
        if self.draft.get(field) == value.as_str() {
            return;
        }
        self.draft.set(field, value);
        self.errors.remove(field.key());
        self.status = None;
        cx.notify();
    }

    /// Create the six input entities once and subscribe to their change events.
    fn ensure_inputs(&mut self, window: &mut Window, cx: &mut Context<Self>) -> FieldInputs {
        if let Some(inputs) = &self.inputs {
            return inputs.clone();
        }
        let base_url =
            cx.new(|cx| InputState::new(window, cx).placeholder("http://127.0.0.1:3424/v1"));
        let model = cx.new(|cx| InputState::new(window, cx).placeholder("例如 group/claude-chain"));
        let api_key = cx.new(|cx| {
            InputState::new(window, cx)
                .masked(true)
                .placeholder(API_KEY_PLACEHOLDER_UNSET)
        });
        let input_price = cx.new(|cx| InputState::new(window, cx).placeholder("0"));
        let output_price = cx.new(|cx| InputState::new(window, cx).placeholder("0"));
        let timeout_s = cx.new(|cx| InputState::new(window, cx).placeholder("30"));

        for (field, entity) in [
            (Field::BaseUrl, &base_url),
            (Field::Model, &model),
            (Field::ApiKey, &api_key),
            (Field::InputPrice, &input_price),
            (Field::OutputPrice, &output_price),
            (Field::TimeoutS, &timeout_s),
        ] {
            let sub = cx.subscribe(entity, move |this, entity, event: &InputEvent, cx| {
                if matches!(event, InputEvent::Change) {
                    let value = entity.read(cx).value().to_string();
                    this.on_field_changed(field, value, cx);
                }
            });
            self.subs.push(sub);
        }

        let inputs = FieldInputs {
            base_url,
            model,
            api_key,
            input_price,
            output_price,
            timeout_s,
        };
        self.inputs = Some(inputs.clone());
        inputs
    }

    /// Push the draft values (and the API key placeholder) into the inputs.
    /// Runs inside `render`, which is the place where a window is available.
    fn apply_fill(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let Some(inputs) = self.inputs.clone() else {
            return;
        };
        let draft = self.draft.clone();
        let key_placeholder =
            api_key_placeholder(self.saved.as_ref().is_some_and(|saved| saved.api_key_set));
        for field in [
            Field::BaseUrl,
            Field::Model,
            Field::InputPrice,
            Field::OutputPrice,
            Field::TimeoutS,
        ] {
            let value = draft.get(field).to_string();
            inputs
                .get(field)
                .update(cx, |state, cx| state.set_value(value, window, cx));
        }
        let value = draft.api_key.clone();
        inputs.api_key.update(cx, |state, cx| {
            state.set_value(value, window, cx);
            state.set_placeholder(key_placeholder, window, cx);
        });
        self.needs_fill = false;
    }

    // -- save / test --------------------------------------------------------

    fn save(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.saving || self.testing {
            return;
        }
        let Some(api) = self.api.clone() else {
            self.status = Some(StatusMessage {
                tone: StatusTone::Error,
                text: "本地服务未连接，无法保存".into(),
            });
            cx.notify();
            return;
        };
        if self.saved.is_none() || !self.is_dirty() {
            return;
        }
        let draft = self.draft.clone();
        let update = draft.to_update();
        self.saving = true;
        self.errors.clear();
        self.status = None;
        cx.notify();

        let (tx, rx) = mpsc::channel::<Result<SaveSettingsResult, crate::api::ApiError>>();
        let spawned = std::thread::Builder::new()
            .name("xindian-settings-save".to_string())
            .spawn(move || {
                let _ = tx.send(api.save_settings(&update));
            });
        if let Err(err) = spawned {
            self.saving = false;
            self.status = Some(StatusMessage {
                tone: StatusTone::Error,
                text: format!("保存失败：无法启动后台线程：{err}").into(),
            });
            cx.notify();
            return;
        }

        cx.spawn_in(window, async move |this, window| {
            let outcome = loop {
                match rx.try_recv() {
                    Ok(value) => break Some(value),
                    Err(TryRecvError::Empty) => {
                        window.background_executor().timer(POLL_INTERVAL).await;
                    }
                    Err(TryRecvError::Disconnected) => break None,
                }
            };
            let _ = this.update_in(window, |this, window, cx| {
                this.saving = false;
                match outcome {
                    Some(Ok(result)) if result.ok => {
                        let next = result.settings.unwrap_or_else(|| {
                            let previous = this.saved.clone().unwrap_or_default();
                            SettingsData {
                                config_ok: true,
                                config_error: None,
                                base_url: draft.base_url.trim().to_string(),
                                model: draft.model.trim().to_string(),
                                api_key_set: previous.api_key_set
                                    || !draft.api_key.trim().is_empty(),
                                input_price: draft.input_price.trim().to_string(),
                                output_price: draft.output_price.trim().to_string(),
                                timeout_s: draft.timeout_s.trim().to_string(),
                            }
                        });
                        this.apply_saved(next);
                        this.errors.clear();
                        this.status = Some(StatusMessage {
                            tone: StatusTone::Ok,
                            text: "已保存，配置已生效".into(),
                        });
                        cx.notify();
                        if let Some(handler) = this.on_saved.clone() {
                            handler(window, cx);
                        }
                    }
                    Some(Ok(result)) => {
                        this.errors = result.errors;
                        if this.errors.is_empty() {
                            this.errors
                                .insert("_form".to_string(), "保存失败，请检查表单".to_string());
                        }
                        this.status = Some(StatusMessage {
                            tone: StatusTone::Error,
                            text: "保存失败，请修正表单中的错误".into(),
                        });
                        cx.notify();
                    }
                    Some(Err(err)) => {
                        this.status = Some(StatusMessage {
                            tone: StatusTone::Error,
                            text: format!("保存失败：{}", err.user_message()).into(),
                        });
                        cx.notify();
                    }
                    None => {
                        this.status = Some(StatusMessage {
                            tone: StatusTone::Error,
                            text: "保存失败：后台任务意外中断".into(),
                        });
                        cx.notify();
                    }
                }
            });
        })
        .detach();
    }

    fn test_connection(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.saving || self.testing {
            return;
        }
        let Some(api) = self.api.clone() else {
            self.status = Some(StatusMessage {
                tone: StatusTone::Error,
                text: "本地服务未连接，无法测试连接".into(),
            });
            cx.notify();
            return;
        };
        if self.saved.is_none() {
            return;
        }
        // Dirty form → test exactly what the user typed. Clean form → test the
        // stored settings (empty body); the backend decides whether a blank
        // key may reuse the stored key (same-origin rule).
        let update = self.is_dirty().then(|| self.draft.to_update());
        self.testing = true;
        self.errors.clear();
        self.status = None;
        cx.notify();

        let (tx, rx) = mpsc::channel::<Result<TestSettingsResult, crate::api::ApiError>>();
        let spawned = std::thread::Builder::new()
            .name("xindian-settings-test".to_string())
            .spawn(move || {
                let _ = tx.send(api.test_settings(update.as_ref()));
            });
        if let Err(err) = spawned {
            self.testing = false;
            self.status = Some(StatusMessage {
                tone: StatusTone::Error,
                text: format!("测试连接失败：无法启动后台线程：{err}").into(),
            });
            cx.notify();
            return;
        }

        cx.spawn_in(window, async move |this, window| {
            let outcome = loop {
                match rx.try_recv() {
                    Ok(value) => break Some(value),
                    Err(TryRecvError::Empty) => {
                        window.background_executor().timer(POLL_INTERVAL).await;
                    }
                    Err(TryRecvError::Disconnected) => break None,
                }
            };
            let _ = this.update_in(window, |this, _window, cx| {
                this.testing = false;
                match outcome {
                    Some(Ok(result)) => {
                        let text = if result.message.trim().is_empty() {
                            if result.ok {
                                "连接成功".to_string()
                            } else {
                                "连接失败".to_string()
                            }
                        } else {
                            result.message
                        };
                        this.errors = result.errors;
                        this.status = Some(StatusMessage {
                            tone: if result.ok {
                                StatusTone::Ok
                            } else {
                                StatusTone::Error
                            },
                            text: text.into(),
                        });
                    }
                    Some(Err(err)) => {
                        this.status = Some(StatusMessage {
                            tone: StatusTone::Error,
                            text: format!("测试连接失败：{}", err.user_message()).into(),
                        });
                    }
                    None => {
                        this.status = Some(StatusMessage {
                            tone: StatusTone::Error,
                            text: "测试连接失败：后台任务意外中断".into(),
                        });
                    }
                }
                cx.notify();
            });
        })
        .detach();
    }

    // -- rendering ----------------------------------------------------------

    fn render_form(
        &self,
        inputs: &FieldInputs,
        p: &PaperPalette,
        cx: &mut Context<Self>,
    ) -> AnyElement {
        let dirty = self.is_dirty();
        let busy = self.saving || self.testing;
        let can_edit = self.saved.is_some();

        let mut connection_fields = Vec::new();
        connection_fields.push(form_field(
            "base-url",
            "本地路由地址",
            "LLM_BASE_URL",
            Input::new(&inputs.base_url)
                .id("settings-base-url")
                .aria_label("本地路由地址")
                .w_full(),
            Some("OpenAI 兼容接口的基础地址，末尾带 /v1。"),
            self.errors.get("base_url").map(String::as_str),
            p,
        ));
        connection_fields.push(form_field(
            "model",
            "模型 / 路由组",
            "LLM_MODEL",
            Input::new(&inputs.model)
                .id("settings-model")
                .aria_label("模型 / 路由组")
                .w_full(),
            Some("用于问答与提示词增强的模型名称或路由组。"),
            self.errors.get("model").map(String::as_str),
            p,
        ));
        connection_fields.push(form_field(
            "api-key",
            "API Key",
            "LLM_API_KEY",
            Input::new(&inputs.api_key)
                .id("settings-api-key")
                .aria_label("API Key")
                .w_full(),
            Some("只保存在本机 .env，不会通过接口返回；留空表示保持现有 Key 不变。"),
            self.errors.get("api_key").map(String::as_str),
            p,
        ));

        let billing_fields = h_flex()
            .w_full()
            .gap_3()
            .flex_wrap()
            .items_start()
            .child(
                div().flex_1().min_w(px(180.)).child(form_field(
                    "input-price",
                    "输入单价",
                    "USD / 1M tokens",
                    Input::new(&inputs.input_price)
                        .id("settings-input-price")
                        .aria_label("输入单价")
                        .w_full(),
                    None,
                    self.errors.get("input_price").map(String::as_str),
                    p,
                )),
            )
            .child(
                div().flex_1().min_w(px(180.)).child(form_field(
                    "output-price",
                    "输出单价",
                    "USD / 1M tokens",
                    Input::new(&inputs.output_price)
                        .id("settings-output-price")
                        .aria_label("输出单价")
                        .w_full(),
                    None,
                    self.errors.get("output_price").map(String::as_str),
                    p,
                )),
            )
            .child(
                div().flex_1().min_w(px(180.)).child(form_field(
                    "timeout",
                    "请求超时",
                    "秒",
                    Input::new(&inputs.timeout_s)
                        .id("settings-timeout")
                        .aria_label("请求超时")
                        .w_full(),
                    None,
                    self.errors.get("timeout_s").map(String::as_str),
                    p,
                )),
            );

        let connection_card = section_card(
            "settings-connection",
            "模型连接",
            "配置本地网关地址、模型与 API Key；保存后立即生效。",
            p,
            v_flex().w_full().gap_4().children(connection_fields),
        );
        let billing_card = section_card(
            "settings-billing",
            "计费与超时",
            "可选：用于成本估算与单次请求超时，不影响检索与引用校验口径。",
            p,
            billing_fields,
        );

        let status = self
            .status
            .clone()
            .map(|status| status_banner("settings-status", status, p));

        let action_bar = v_flex()
            .id("settings-actions")
            .w_full()
            .gap_3()
            .child(
                h_flex()
                    .w_full()
                    .items_center()
                    .gap_2()
                    .flex_wrap()
                    .child(
                        Button::new("settings-save")
                            .primary()
                            .small()
                            .label("保存")
                            .loading(self.saving)
                            .disabled(!dirty || busy || self.api.is_none() || !can_edit)
                            .on_click(cx.listener(|this, _: &ClickEvent, window, cx| {
                                this.save(window, cx)
                            })),
                    )
                    .child(
                        Button::new("settings-test")
                            .outline()
                            .small()
                            .label("测试连接")
                            .loading(self.testing)
                            .disabled(busy || self.api.is_none() || !can_edit)
                            .on_click(cx.listener(|this, _: &ClickEvent, window, cx| {
                                this.test_connection(window, cx)
                            })),
                    )
                    .child(
                        Button::new("settings-reset")
                            .ghost()
                            .small()
                            .label("还原为已保存")
                            .disabled(!dirty || busy)
                            .on_click(cx.listener(|this, _: &ClickEvent, window, cx| {
                                this.discard_changes(window, cx)
                            })),
                    )
                    .child(div().flex_1())
                    .when(dirty, |el| {
                        el.child(
                            div()
                                .id("settings-dirty")
                                .role(Role::Label)
                                .aria_label("有未保存修改")
                                .test_support()
                                .text_xs()
                                .font_medium()
                                .text_color(p.amber)
                                .child("有未保存修改")
                                .test_text("有未保存修改"),
                        )
                    }),
            )
            .when_some(status, |el, status| el.child(status));

        let mut sections: Vec<AnyElement> = Vec::new();

        if let Some(saved) = &self.saved {
            if !saved.config_ok {
                let reason = saved
                    .config_error
                    .clone()
                    .filter(|text| !text.trim().is_empty())
                    .unwrap_or_else(|| "模型配置不可用，请检查 .env".to_string());
                sections.push(
                    div()
                        .id("settings-config-warning")
                        .role(Role::Label)
                        .aria_label(reason.clone())
                        .test_support()
                        .w_full()
                        .px_4()
                        .py_3()
                        .rounded(px(10.))
                        .bg(p.amber_soft)
                        .text_xs()
                        .text_color(p.amber)
                        .child(reason.clone())
                        .test_text(reason)
                        .into_any_element(),
                );
            }
        }

        let form_errors = form_level_errors(&self.errors);
        if !form_errors.is_empty() {
            sections.push(
                v_flex()
                    .id("settings-form-errors")
                    .w_full()
                    .gap_1()
                    .px_4()
                    .py_3()
                    .rounded(px(10.))
                    .bg(p.red_soft)
                    .children(form_errors.into_iter().enumerate().map(|(index, message)| {
                        div()
                            .id(SharedString::from(format!("settings-form-error-{index}")))
                            .role(Role::Label)
                            .aria_label(message.clone())
                            .test_support()
                            .text_xs()
                            .text_color(p.red)
                            .child(message.clone())
                            .test_text(message)
                    }))
                    .into_any_element(),
            );
        }

        sections.push(connection_card);
        sections.push(billing_card);
        sections.push(action_bar.into_any_element());

        v_flex()
            .id("settings-form")
            .w_full()
            .gap_4()
            .children(sections)
            .into_any_element()
    }

    fn render_runtime(&self, p: &PaperPalette) -> AnyElement {
        let body: AnyElement = match &self.meta {
            None => div()
                .id("runtime-waiting")
                .role(Role::Label)
                .aria_label("运行环境信息尚未加载（等待本地服务就绪）。")
                .test_support()
                .text_sm()
                .text_color(p.ink_3)
                .child("运行环境信息尚未加载（等待本地服务就绪）。")
                .test_text("运行环境信息尚未加载（等待本地服务就绪）。")
                .into_any_element(),
            Some(meta) => {
                let kb = &meta.knowledge_base;
                let mut blocks: Vec<AnyElement> = Vec::new();

                // -- knowledge base snapshot --------------------------------
                let snapshot: AnyElement = if kb.available {
                    let mut rows: Vec<AnyElement> = vec![
                        kv_row("文档", count_text(kb.documents), p),
                        kv_row("页数", count_text(kb.pages), p),
                        kv_row("分块", count_text(kb.chunks), p),
                        kv_row("构建时间", format_built_at(kb.built_at.as_deref()), p),
                        kv_row(
                            "PDF 目录",
                            pdf_dir_text(kb.pdf_dir_configured).to_string(),
                            p,
                        ),
                        kv_row("缺失 PDF", missing_pdfs_text(kb), p),
                    ];
                    if let Some(manifest) = kb.manifest_documents {
                        rows.push(kv_row("清单文档", manifest.to_string(), p));
                    }
                    v_flex()
                        .id("settings-kb-snapshot")
                        .w_full()
                        .gap_1p5()
                        .children(rows)
                        .into_any_element()
                } else {
                    let reason = if kb.reason.trim().is_empty() {
                        "知识库尚未构建".to_string()
                    } else {
                        kb.reason.clone()
                    };
                    let text = format!("知识库不可用：{reason}");
                    div()
                        .id("settings-kb-unavailable")
                        .role(Role::Label)
                        .aria_label(text.clone())
                        .test_support()
                        .text_xs()
                        .text_color(p.amber)
                        .child(text.clone())
                        .test_text(text)
                        .into_any_element()
                };
                blocks.push(
                    v_flex()
                        .w_full()
                        .gap_2()
                        .child(sub_heading("知识库快照", "settings-kb-heading", p))
                        .child(snapshot)
                        .into_any_element(),
                );

                // -- consistency check ---------------------------------------
                blocks.push(self.render_kb_check(&kb.check, p));

                // -- command hints -------------------------------------------
                let mut hints: Vec<AnyElement> = Vec::new();
                if !meta.kb_check_command.trim().is_empty() {
                    hints.push(command_row("一致性检查命令", &meta.kb_check_command, p));
                }
                if !meta.index_path_hint.trim().is_empty() {
                    hints.push(command_row("索引构建提示", &meta.index_path_hint, p));
                }
                if !hints.is_empty() {
                    blocks.push(
                        v_flex()
                            .id("settings-kb-commands")
                            .w_full()
                            .gap_2()
                            .child(sub_heading(
                                "命令提示（在仓库根目录运行）",
                                "settings-commands-heading",
                                p,
                            ))
                            .children(hints)
                            .into_any_element(),
                    );
                }

                v_flex()
                    .w_full()
                    .gap_4()
                    .children(blocks)
                    .into_any_element()
            }
        };

        section_card(
            "settings-runtime",
            "运行环境",
            "只读：知识库快照与一致性检查状态（不提供上传、重建或删除）。",
            p,
            body,
        )
    }

    fn render_kb_check(&self, check: &KbCheck, p: &PaperPalette) -> AnyElement {
        let summary = summarize_check(check);
        let summary_color = if check.ok { p.green } else { p.red };
        let summary_bg = if check.ok { p.green_soft } else { p.red_soft };
        let mode = if check.deep {
            "深度检查"
        } else {
            "快速检查"
        };
        let checked_at = format_built_at(Some(check.checked_at.as_str()));
        let meta_line = if checked_at == "—" {
            mode.to_string()
        } else {
            format!("{mode} · 检查于 {checked_at}")
        };

        let items: Vec<AnyElement> = check
            .checks
            .iter()
            .enumerate()
            .map(|(index, item)| {
                let label = check_status_label(&item.status);
                let (bg, fg) = match item.status.as_str() {
                    "ok" | "pass" => (p.green_soft, p.green),
                    "warn" | "warning" => (p.amber_soft, p.amber),
                    "fail" | "error" => (p.red_soft, p.red),
                    _ => (p.surface_2, p.ink_3),
                };
                let aria = format!("{label} {}：{}", item.name, item.detail);
                h_flex()
                    .id(SharedString::from(format!("settings-kb-check-{index}")))
                    .role(Role::Label)
                    .aria_label(aria)
                    .test_support()
                    .w_full()
                    .gap_2()
                    .items_start()
                    .py_0p5()
                    .child(
                        div()
                            .flex_shrink_0()
                            .px_1p5()
                            .rounded(px(6.))
                            .bg(bg)
                            .text_xs()
                            .font_medium()
                            .text_color(fg)
                            .child(label)
                            .test_text(label),
                    )
                    .child(
                        div()
                            .flex_shrink_0()
                            .text_xs()
                            .font_medium()
                            .text_color(p.ink)
                            .child(item.name.clone())
                            .test_text(item.name.clone()),
                    )
                    .child(
                        div()
                            .flex_1()
                            .min_w_0()
                            .text_xs()
                            .text_color(p.ink_3)
                            .child(item.detail.clone())
                            .test_text(item.detail.clone()),
                    )
                    .into_any_element()
            })
            .collect();

        v_flex()
            .id("settings-kb-check")
            .w_full()
            .gap_2()
            .child(sub_heading("一致性检查", "settings-kb-check-heading", p))
            .child(
                h_flex()
                    .w_full()
                    .gap_2()
                    .items_center()
                    .flex_wrap()
                    .child(
                        div()
                            .id("settings-kb-check-summary")
                            .role(Role::Label)
                            .aria_label(summary.clone())
                            .test_support()
                            .px_2()
                            .py_0p5()
                            .rounded(px(6.))
                            .bg(summary_bg)
                            .text_xs()
                            .font_medium()
                            .text_color(summary_color)
                            .child(summary.clone())
                            .test_text(summary),
                    )
                    .child(
                        div()
                            .text_xs()
                            .text_color(p.ink_3)
                            .child(meta_line.clone())
                            .test_text(meta_line),
                    ),
            )
            .when(!check.checks.is_empty(), |el| el.children(items))
            .when(check.checks.is_empty(), |el| {
                el.child(
                    div()
                        .text_xs()
                        .text_color(p.ink_3)
                        .child("没有检查项。")
                        .test_text("没有检查项。"),
                )
            })
            .into_any_element()
    }
}

/// `label : value` row of the read-only runtime snapshot.
fn kv_row(label: &'static str, value: String, p: &PaperPalette) -> AnyElement {
    h_flex()
        .id(SharedString::from(format!(
            "settings-kv-{}",
            label.replace(' ', "-")
        )))
        .role(Role::Label)
        .aria_label(format!("{label}：{value}"))
        .test_support()
        .w_full()
        .gap_3()
        .items_center()
        .child(
            div()
                .w(px(120.))
                .flex_shrink_0()
                .text_xs()
                .text_color(p.ink_3)
                .child(label),
        )
        .child(
            div()
                .flex_1()
                .text_xs()
                .font_medium()
                .text_color(p.ink)
                .child(value.clone())
                .test_text(value),
        )
        .into_any_element()
}

fn sub_heading(title: &'static str, id: &'static str, p: &PaperPalette) -> AnyElement {
    div()
        .id(id)
        .role(Role::Label)
        .aria_label(title)
        .test_support()
        .text_xs()
        .font_medium()
        .text_color(p.ink_2)
        .child(title)
        .test_text(title)
        .into_any_element()
}

fn command_row(label: &'static str, command: &str, p: &PaperPalette) -> AnyElement {
    v_flex()
        .id(SharedString::from(format!("settings-cmd-{}", label)))
        .w_full()
        .gap_1()
        .child(div().text_xs().text_color(p.ink_3).child(label))
        .child(
            div()
                .w_full()
                .px_3()
                .py_2()
                .rounded(px(8.))
                .bg(p.surface_2)
                .border_1()
                .border_color(p.line)
                .text_xs()
                .text_color(p.ink)
                .child(command.to_string())
                .test_text(command.to_string()),
        )
        .into_any_element()
}

fn form_field(
    id: &'static str,
    label: &'static str,
    env_name: &'static str,
    control: impl IntoElement,
    hint: Option<&'static str>,
    error: Option<&str>,
    p: &PaperPalette,
) -> AnyElement {
    v_flex()
        .id(SharedString::from(format!("settings-field-{id}")))
        .w_full()
        .gap_1p5()
        .child(
            h_flex()
                .gap_2()
                .items_center()
                .child(
                    div()
                        .text_xs()
                        .font_medium()
                        .text_color(p.ink)
                        .child(label)
                        .test_text(label),
                )
                .child(
                    div()
                        .text_xs()
                        .text_color(p.ink_3)
                        .child(env_name)
                        .test_text(env_name),
                ),
        )
        .child(control)
        .when_some(hint, |el, hint| {
            el.child(
                div()
                    .text_xs()
                    .text_color(p.ink_3)
                    .child(hint)
                    .test_text(hint),
            )
        })
        .when_some(error, |el, error| {
            el.child(
                div()
                    .id(SharedString::from(format!("settings-error-{id}")))
                    .role(Role::Label)
                    .aria_label(error.to_string())
                    .test_support()
                    .text_xs()
                    .text_color(p.red)
                    .child(error.to_string())
                    .test_text(error.to_string()),
            )
        })
        .into_any_element()
}

fn section_card(
    id: &'static str,
    title: &'static str,
    description: &'static str,
    p: &PaperPalette,
    body: impl IntoElement,
) -> AnyElement {
    v_flex()
        .id(id)
        .w_full()
        .gap_4()
        .p_5()
        .rounded(px(14.))
        .bg(p.surface)
        .border_1()
        .border_color(p.line)
        .child(
            v_flex()
                .gap_1()
                .child(
                    div()
                        .id(SharedString::from(format!("{id}-title")))
                        .role(Role::Label)
                        .aria_label(title)
                        .test_support()
                        .text_size(px(15.))
                        .font_bold()
                        .text_color(p.ink)
                        .child(title)
                        .test_text(title),
                )
                .child(
                    div()
                        .text_xs()
                        .text_color(p.ink_3)
                        .child(description)
                        .test_text(description),
                ),
        )
        .child(body)
        .into_any_element()
}

fn status_banner(id: &'static str, status: StatusMessage, p: &PaperPalette) -> AnyElement {
    let (bg, fg) = match status.tone {
        StatusTone::Ok => (p.green_soft, p.green),
        StatusTone::Error => (p.red_soft, p.red),
    };
    div()
        .id(id)
        .role(Role::Label)
        .aria_label(status.text.clone())
        .test_support()
        .w_full()
        .px_3()
        .py_2()
        .rounded(px(8.))
        .bg(bg)
        .text_xs()
        .font_medium()
        .text_color(fg)
        .child(status.text.clone())
        .test_text(status.text)
        .into_any_element()
}

fn page_head(p: &PaperPalette) -> AnyElement {
    v_flex()
        .gap_1()
        .child(
            div()
                .id("settings-page-title")
                .role(Role::Label)
                .aria_label("设置")
                .test_support()
                .text_size(px(22.))
                .font_bold()
                .text_color(p.ink)
                .child("设置")
                .test_text("设置"),
        )
        .child(
            div()
                .text_sm()
                .text_color(p.ink_2)
                .child(PAGE_DESCRIPTION)
                .test_text(PAGE_DESCRIPTION),
        )
        .into_any_element()
}

impl Render for SettingsView {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let p = theme::palette(theme::current_appearance(cx));
        let inputs = self.ensure_inputs(window, cx);
        if self.needs_fill {
            self.apply_fill(window, cx);
        }

        let form_area: AnyElement = if self.saved.is_some() {
            self.render_form(&inputs, &p, cx)
        } else if self.loading {
            text_block("settings-loading", "正在读取配置…", p.ink_3, &p)
        } else if let Some(error) = &self.load_error {
            let message = format!("无法读取配置：{error}");
            v_flex()
                .id("settings-load-error")
                .w_full()
                .gap_3()
                .items_start()
                .p_5()
                .rounded(px(14.))
                .bg(p.surface)
                .border_1()
                .border_color(p.line)
                .child(text_block("settings-load-error-text", &message, p.red, &p))
                .child(
                    Button::new("settings-retry")
                        .small()
                        .label("重试")
                        .on_click(
                            cx.listener(|this, _: &ClickEvent, _window, cx| this.refresh(cx)),
                        ),
                )
                .into_any_element()
        } else if self.api.is_none() && !self.loaded {
            text_block("settings-loading", "正在连接本地服务…", p.ink_3, &p)
        } else {
            text_block("settings-loading", "正在读取配置…", p.ink_3, &p)
        };

        let appearance = self.on_toggle_theme.as_ref().map(|_| {
            section_card(
                "settings-appearance",
                "外观",
                "明暗主题可在顶栏切换，也可在这里切换。",
                &p,
                h_flex().w_full().child(
                    Button::new("settings-toggle-theme")
                        .outline()
                        .small()
                        .label("切换明暗主题")
                        .on_click(cx.listener(|this, _: &ClickEvent, window, cx| {
                            if let Some(handler) = this.on_toggle_theme.clone() {
                                handler(window, cx);
                            }
                        })),
                ),
            )
        });

        v_flex().size_full().min_h_0().child(
            div()
                .id("settings-scroll")
                .size_full()
                .overflow_y_scroll()
                .track_scroll(&self.page_scroll)
                .child(
                    // `flex_none` keeps the content at its natural height so the
                    // scroll container has an overflow range to scroll.
                    v_flex()
                        .flex_none()
                        .w_full()
                        .max_w(px(920.))
                        .mx_auto()
                        .px_6()
                        .py_6()
                        .gap_5()
                        .child(page_head(&p))
                        .child(form_area)
                        .child(self.render_runtime(&p))
                        .when_some(appearance, |el, section| el.child(section)),
                ),
        )
    }
}

fn text_block(id: &'static str, text: &str, color: gpui_kit::Hsla, p: &PaperPalette) -> AnyElement {
    div()
        .id(id)
        .role(Role::Label)
        .aria_label(text.to_string())
        .test_support()
        .w_full()
        .px_4()
        .py_3()
        .rounded(px(10.))
        .bg(p.surface)
        .border_1()
        .border_color(p.line)
        .text_sm()
        .text_color(color)
        .child(text.to_string())
        .test_text(text.to_string())
        .into_any_element()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::api::KbCheckItem;

    fn saved_view() -> SettingsData {
        SettingsData {
            config_ok: true,
            config_error: None,
            base_url: "http://127.0.0.1:3424/v1".to_string(),
            model: "group/claude-chain".to_string(),
            api_key_set: true,
            input_price: "0".to_string(),
            output_price: "0".to_string(),
            timeout_s: "30".to_string(),
        }
    }

    #[test]
    fn draft_starts_clean_and_tracks_each_field() {
        let saved = saved_view();
        let baseline = SettingsDraft::from_saved(&saved);
        // The API key is never pre-filled.
        assert_eq!(baseline.api_key, "");
        assert_eq!(baseline.base_url, "http://127.0.0.1:3424/v1");

        let mut draft = baseline.clone();
        assert_eq!(draft, baseline);

        // Typing a new key marks the form dirty.
        draft.set(Field::ApiKey, "sk-test".to_string());
        assert_ne!(draft, baseline);

        // Restoring the exact text makes it clean again.
        draft.set(Field::ApiKey, String::new());
        assert_eq!(draft, baseline);

        for (field, value) in [
            (Field::BaseUrl, "http://127.0.0.1:9999/v1"),
            (Field::Model, "other"),
            (Field::InputPrice, "1.5"),
            (Field::OutputPrice, "2"),
            (Field::TimeoutS, "60"),
        ] {
            let mut draft = baseline.clone();
            draft.set(field, value.to_string());
            assert_ne!(draft, baseline, "field {:?} must mark dirty", field);
            assert_eq!(draft.get(field), value);
        }
    }

    #[test]
    fn update_carries_every_field_including_blank_key() {
        let draft = SettingsDraft {
            base_url: "http://127.0.0.1:3424/v1".to_string(),
            model: "m".to_string(),
            api_key: String::new(),
            input_price: "0".to_string(),
            output_price: "0".to_string(),
            timeout_s: "30".to_string(),
        };
        let update = draft.to_update();
        assert!(!update.is_empty());
        assert_eq!(update.api_key.as_deref(), Some(""));
        assert_eq!(update.base_url.as_deref(), Some("http://127.0.0.1:3424/v1"));
        assert_eq!(update.timeout_s.as_deref(), Some("30"));
    }

    #[test]
    fn api_key_placeholder_never_echoes_the_key() {
        assert_eq!(api_key_placeholder(true), "已配置 · 留空保持不变");
        assert_eq!(api_key_placeholder(false), "未配置");
    }

    #[test]
    fn form_level_errors_collects_form_and_unknown_keys() {
        let mut errors = BTreeMap::new();
        errors.insert("_form".to_string(), "保存失败：PermissionError".to_string());
        errors.insert("base_url".to_string(), "本地路由地址不能为空".to_string());
        errors.insert("extra".to_string(), "未知字段错误".to_string());
        let collected = form_level_errors(&errors);
        assert_eq!(
            collected,
            vec!["保存失败：PermissionError", "extra：未知字段错误"]
        );
        assert!(form_level_errors(&BTreeMap::new()).is_empty());
    }

    #[test]
    fn format_built_at_matches_web_shape() {
        assert_eq!(
            format_built_at(Some("2026-12-31T08:30:15.123456+00:00")),
            "2026-12-31 08:30 UTC"
        );
        assert_eq!(
            format_built_at(Some("2026-12-31T08:30:00Z")),
            "2026-12-31 08:30 UTC"
        );
        assert_eq!(format_built_at(Some("  ")), "—");
        assert_eq!(format_built_at(None), "—");
    }

    #[test]
    fn check_summary_and_status_labels() {
        let item = |status: &str| KbCheckItem {
            name: "n".to_string(),
            status: status.to_string(),
            detail: "d".to_string(),
        };
        let ok = KbCheck {
            ok: true,
            checked_at: String::new(),
            deep: true,
            checks: vec![item("ok"), item("ok"), item("warn")],
        };
        assert_eq!(summarize_check(&ok), "通过（3 项，1 项提示）");

        let failed = KbCheck {
            ok: false,
            checked_at: String::new(),
            deep: false,
            checks: vec![item("ok"), item("warn"), item("fail")],
        };
        assert_eq!(
            summarize_check(&failed),
            "未通过（1 项失败，1 项提示，共 3 项）"
        );

        // An `ok: false` check without explicit fail rows still reports one failure.
        let broken = KbCheck {
            ok: false,
            checked_at: String::new(),
            deep: false,
            checks: vec![item("ok")],
        };
        assert_eq!(
            summarize_check(&broken),
            "未通过（1 项失败，0 项提示，共 1 项）"
        );

        assert_eq!(check_status_label("ok"), "通过");
        assert_eq!(check_status_label("warn"), "提示");
        assert_eq!(check_status_label("fail"), "失败");
        assert_eq!(check_status_label("whatever"), "未知");
    }

    #[test]
    fn snapshot_texts_for_missing_pdf_and_counts() {
        let mut kb = KnowledgeBase::default();
        assert_eq!(pdf_dir_text(kb.pdf_dir_configured), "未配置");
        assert_eq!(missing_pdfs_text(&kb), "—（未配置 PDF 目录）");

        kb.pdf_dir_configured = true;
        assert_eq!(pdf_dir_text(true), "已配置");
        assert_eq!(missing_pdfs_text(&kb), "—");
        kb.missing_pdfs = Some(0);
        assert_eq!(missing_pdfs_text(&kb), "0");
        kb.missing_pdfs = Some(3);
        assert_eq!(missing_pdfs_text(&kb), "3");

        assert_eq!(count_text(Some(30)), "30");
        assert_eq!(count_text(None), "—");
    }
}
