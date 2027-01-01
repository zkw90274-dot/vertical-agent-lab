//! Root view and application state.
//!
//! `XindianApp` is the window content view. It owns:
//! - the active view (`ViewId`) and theme preference/appearance;
//! - the API client and backend manager (`crate::api`), started on a worker
//!   thread and observed through an `mpsc` channel polled on the foreground;
//! - the feature views as entities, composed explicitly in [`Render::render`]:
//!   [`AskView`] (session B), [`EvalView`] / [`SettingsView`] / [`HistoryPanel`]
//!   (session C).
//!
//! Sessions B/C extend the placeholder views; they can reach the API through
//! [`XindianApp::api`] and persist preferences through
//! [`XindianApp::update_preferences`].

use std::rc::Rc;
use std::sync::Arc;
use std::sync::mpsc::{self, Receiver, TryRecvError};
use std::time::Duration;

use gpui_kit::component::WindowExt as _;
use gpui_kit::component::h_flex;
use gpui_kit::component::v_flex;
use gpui_kit::{
    AppContext as _, ClickEvent, Context, Entity, InteractiveElement as _, IntoElement, KeyBinding,
    ParentElement as _, Render, Styled as _, Subscription, Window, WindowAppearance, actions, div,
};

use crate::api::{
    ApiClient, BackendManager, BackendReport, BackendTarget, ClientConfig, HistoryItem, Meta,
};
use crate::state::{Appearance, Preferences, PreferencesStore, ThemePreference};
use crate::ui::ask::AskView;
use crate::ui::eval::EvalView;
use crate::ui::history::HistoryPanel;
use crate::ui::settings::SettingsView;
use crate::ui::shell::{
    self, ClickHandler, SidebarProps, SidebarStatus, StatusTone, ViewId, ViewSelectHandler,
};
use crate::ui::theme;

/// Window title (also shown in the OS title bar).
pub const WINDOW_TITLE: &str = "芯典 · 数据手册阅读台";

actions!(xindian, [NewChat]);

/// Global shortcut for starting a new chat (Ctrl+K / ⌘K).
pub fn new_chat_key_bindings() -> Vec<KeyBinding> {
    #[cfg(target_os = "macos")]
    const STROKE: &str = "cmd-k";
    #[cfg(not(target_os = "macos"))]
    const STROKE: &str = "ctrl-k";
    vec![KeyBinding::new(STROKE, NewChat, Some("Xindian"))]
}

const BOOTSTRAP_POLL_INTERVAL: Duration = Duration::from_millis(50);

enum BootstrapMessage {
    Ready(BackendReport),
    Failed(String),
}

enum MetaRefreshMessage {
    Meta(Meta),
    Failed,
}

#[derive(Clone, Copy)]
enum LeaveTarget {
    View(ViewId),
    NewChat,
}

/// Backend discovery state shown in the sidebar status area.
#[derive(Debug, Clone, PartialEq)]
pub enum ConnectionState {
    /// Probing the endpoint / starting the sidecar.
    Starting,
    /// `/api/meta` answered (existing service or one we started).
    Ready(BackendReport),
    /// Could not reach or start the local service.
    Failed(String),
}

/// Map a [`ConnectionState`] to sidebar status text (pure, unit-tested).
pub fn describe_status(connection: &ConnectionState) -> SidebarStatus {
    match connection {
        ConnectionState::Starting => SidebarStatus {
            tone: StatusTone::Pending,
            label: "正在检查本地服务…".into(),
            model: "模型 · —".into(),
            index: "本地索引 · 检查中".into(),
        },
        ConnectionState::Failed(message) => SidebarStatus {
            tone: StatusTone::Bad,
            label: "无法连接本地服务".into(),
            model: "模型 · —".into(),
            // The label already says "无法连接本地服务"; keep only the detail.
            index: truncate_chars(
                message
                    .strip_prefix("无法连接本地服务：")
                    .unwrap_or(message),
                48,
            )
            .into(),
        },
        ConnectionState::Ready(report) => {
            let meta = &report.meta;
            let (tone, label) = if !meta.config_ok {
                (StatusTone::Bad, "模型未配置")
            } else if !meta.index_ready {
                (StatusTone::Warn, "索引未构建")
            } else {
                (StatusTone::Ok, "就绪 · 本地索引")
            };
            let model = if meta.model.trim().is_empty() {
                "模型 · 未配置".to_string()
            } else {
                format!("模型 · {}", meta.model.trim())
            };
            let index = if meta.index_ready {
                match (meta.knowledge_base.documents, meta.knowledge_base.pages) {
                    (Some(documents), Some(pages)) => {
                        format!("本地索引 · {documents} 份文档 / {pages} 页")
                    }
                    (Some(documents), None) => format!("本地索引 · {documents} 份文档"),
                    _ => "本地索引 · 已就绪".to_string(),
                }
            } else {
                "本地索引 · 未构建".to_string()
            };
            SidebarStatus {
                tone,
                label: label.into(),
                model: model.into(),
                index: index.into(),
            }
        }
    }
}

fn truncate_chars(text: &str, max_chars: usize) -> String {
    let mut out: String = text.chars().take(max_chars).collect();
    if text.chars().count() > max_chars {
        out.push('…');
    }
    out
}

/// Root application view.
pub struct XindianApp {
    view: ViewId,
    appearance: Appearance,
    prefs: Preferences,
    prefs_store: PreferencesStore,
    client: Option<Arc<ApiClient>>,
    backend: Option<Arc<BackendManager>>,
    connection: ConnectionState,
    meta: Option<Meta>,
    // Feature views composed by `render`.
    history: Entity<HistoryPanel>,
    ask: Entity<AskView>,
    eval: Entity<EvalView>,
    settings: Entity<SettingsView>,
    _subscriptions: Vec<Subscription>,
}

// Accessors for feature modules (sessions B/C) are part of the app's
// integration surface and not all are consumed by the Phase 1 shell yet.
#[allow(dead_code)]
impl XindianApp {
    pub fn new(window: &mut Window, cx: &mut Context<Self>) -> Self {
        let prefs_store = PreferencesStore::with_default_path();
        let prefs = prefs_store.load();
        let system_is_dark = is_dark_appearance(window.appearance());
        let appearance = prefs.resolve_appearance(system_is_dark);
        theme::apply(appearance, cx);
        // Keep the platform title and the a11y window name in sync with the
        // title passed in WindowOptions.
        window.set_window_title(WINDOW_TITLE);

        let history = cx.new(|cx| HistoryPanel::new(cx));
        let ask = cx.new(|cx| AskView::new(cx));
        let eval = cx.new(|cx| EvalView::new(cx));
        let settings = cx.new(|cx| SettingsView::new(cx));

        let mut app = Self {
            view: ViewId::Ask,
            appearance,
            prefs,
            prefs_store,
            client: None,
            backend: None,
            connection: ConnectionState::Starting,
            meta: None,
            history,
            ask,
            eval,
            settings,
            _subscriptions: Vec::new(),
        };
        cx.bind_keys(crate::ui::enhance::key_bindings());
        cx.bind_keys(new_chat_key_bindings());
        app.wire_feature_callbacks(window, cx);
        app.start_backend(window, cx);
        app.register_window_hooks(window, cx);
        app
    }

    fn wire_feature_callbacks(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let weak = cx.entity().downgrade();

        // Restore the persisted draft into the composer (does not fire the callback).
        let draft = self.prefs.draft.clone();
        self.ask
            .update(cx, |ask, cx| ask.set_draft(&draft, window, cx));

        let weak_draft = weak.clone();
        self.ask.update(cx, |ask, cx| {
            ask.set_on_draft_changed(
                Some(Rc::new(move |text, _window, cx| {
                    let text = text.to_string();
                    let _ = weak_draft.update(cx, |app, cx| {
                        app.update_preferences(cx, |prefs| prefs.draft = text);
                    });
                })),
                cx,
            );
        });

        let weak_history = weak.clone();
        self.ask.update(cx, |ask, cx| {
            ask.set_on_history_changed(
                Some(Rc::new(move |_window, cx| {
                    let _ = weak_history.update(cx, |app, cx| {
                        app.history.update(cx, |panel, cx| panel.refresh(cx));
                    });
                })),
                cx,
            );
        });

        let weak_open = weak.clone();
        self.history.update(cx, |panel, _cx| {
            panel.set_on_open(Some(Rc::new(move |item, _window, cx| {
                let item = item.clone();
                let _ = weak_open.update(cx, |app, cx| app.open_history_item(&item, cx));
            })));
        });

        let weak_saved = weak.clone();
        let weak_theme = weak;
        self.settings.update(cx, |settings, _cx| {
            settings.set_on_saved(Some(Rc::new(move |_window, cx| {
                let _ = weak_saved.update(cx, |app, cx| app.on_settings_saved(cx));
            })));
            settings.set_on_toggle_theme(Some(Rc::new(move |_window, cx| {
                let _ = weak_theme.update(cx, |app, cx| app.toggle_theme(cx));
            })));
        });
    }

    // -- accessors for feature modules (sessions B/C) -----------------------

    /// The shared API client, once the backend session has been initialised.
    pub fn api(&self) -> Option<&Arc<ApiClient>> {
        self.client.as_ref()
    }

    /// The backend lifecycle manager (initially only probes; may own a
    /// sidecar this process started).
    pub fn backend(&self) -> Option<&Arc<BackendManager>> {
        self.backend.as_ref()
    }

    pub fn connection(&self) -> &ConnectionState {
        &self.connection
    }

    /// Latest `/api/meta` payload, if the backend answered.
    pub fn meta(&self) -> Option<&Meta> {
        self.meta.as_ref()
    }

    pub fn active_view(&self) -> ViewId {
        self.view
    }

    pub fn appearance(&self) -> Appearance {
        self.appearance
    }

    pub fn preferences(&self) -> &Preferences {
        &self.prefs
    }

    pub fn ask_view(&self) -> &Entity<AskView> {
        &self.ask
    }

    pub fn eval_view(&self) -> &Entity<EvalView> {
        &self.eval
    }

    pub fn settings_view(&self) -> &Entity<SettingsView> {
        &self.settings
    }

    pub fn history_panel(&self) -> &Entity<HistoryPanel> {
        &self.history
    }

    // -- actions ------------------------------------------------------------

    pub fn select_view(&mut self, view: ViewId, cx: &mut Context<Self>) {
        if self.view != view {
            self.view = view;
            cx.notify();
        }
        if view == ViewId::Eval {
            self.eval.update(cx, |eval, cx| eval.refresh(cx));
        }
    }

    /// Navigate from the shell, confirming before discarding unsaved settings.
    pub fn request_select_view(
        &mut self,
        view: ViewId,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        if self.view == ViewId::Settings
            && view != ViewId::Settings
            && self.settings.read(cx).has_unsaved_changes(cx)
        {
            self.confirm_leave_settings(LeaveTarget::View(view), window, cx);
            return;
        }
        self.select_view(view, cx);
    }

    /// 「新对话」from the shell: reset the thread and clear the draft.
    pub fn request_new_chat(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.view == ViewId::Settings && self.settings.read(cx).has_unsaved_changes(cx) {
            self.confirm_leave_settings(LeaveTarget::NewChat, window, cx);
            return;
        }
        self.perform_new_chat(window, cx);
    }

    fn perform_new_chat(&mut self, _window: &mut Window, cx: &mut Context<Self>) {
        self.view = ViewId::Ask;
        self.ask.update(cx, |ask, cx| ask.reset_thread_deferred(cx));
        if !self.prefs.draft.is_empty() {
            self.prefs.draft.clear();
            let _ = self.prefs_store.save(&self.prefs);
        }
        cx.notify();
    }

    fn confirm_leave_settings(
        &mut self,
        target: LeaveTarget,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        let weak = cx.entity().downgrade();
        window.open_alert_dialog(cx, move |alert, _window, _cx| {
            let weak_ok = weak.clone();
            alert
                .title("有未保存的修改")
                .description("设置页有未保存的修改，离开将放弃这些修改。")
                .ok_text("放弃修改")
                .cancel_text("继续编辑")
                .show_cancel(true)
                .on_ok(move |_, _window, cx| {
                    let _ = weak_ok.update(cx, |app, cx| {
                        app.settings
                            .update(cx, |settings, cx| settings.discard_changes_deferred(cx));
                        match target {
                            LeaveTarget::View(view) => app.select_view(view, cx),
                            LeaveTarget::NewChat => {
                                app.view = ViewId::Ask;
                                app.ask.update(cx, |ask, cx| ask.reset_thread_deferred(cx));
                                app.prefs.draft.clear();
                                let _ = app.prefs_store.save(&app.prefs);
                                cx.notify();
                            }
                        }
                    });
                    true
                })
        });
    }

    /// Open a history entry in the ask view without calling the model.
    pub fn open_history_item(&mut self, item: &HistoryItem, cx: &mut Context<Self>) {
        self.view = ViewId::Ask;
        self.ask
            .update(cx, |ask, cx| ask.open_history_item_deferred(item, cx));
        if !self.prefs.draft.is_empty() {
            self.prefs.draft.clear();
            let _ = self.prefs_store.save(&self.prefs);
        }
        cx.notify();
    }

    fn on_settings_saved(&mut self, cx: &mut Context<Self>) {
        self.history.update(cx, |panel, cx| panel.refresh(cx));
        let Some(client) = self.client.clone() else {
            return;
        };
        let (tx, rx) = mpsc::channel::<MetaRefreshMessage>();
        let spawned = std::thread::Builder::new()
            .name("xindian-meta-refresh".to_string())
            .spawn(move || match client.meta() {
                Ok(meta) => {
                    let _ = tx.send(MetaRefreshMessage::Meta(meta));
                }
                Err(_) => {
                    let _ = tx.send(MetaRefreshMessage::Failed);
                }
            });
        if spawned.is_err() {
            return;
        }
        cx.spawn(async move |this, cx| {
            loop {
                match rx.try_recv() {
                    Ok(MetaRefreshMessage::Meta(meta)) => {
                        let _ = this.update(cx, |app, cx| app.apply_meta(meta, cx));
                        break;
                    }
                    Ok(MetaRefreshMessage::Failed) => break,
                    Err(TryRecvError::Empty) => {
                        cx.background_executor()
                            .timer(BOOTSTRAP_POLL_INTERVAL)
                            .await;
                    }
                    Err(TryRecvError::Disconnected) => break,
                }
            }
        })
        .detach();
    }

    fn apply_meta(&mut self, meta: Meta, cx: &mut Context<Self>) {
        self.meta = Some(meta.clone());
        if let ConnectionState::Ready(report) = &mut self.connection {
            report.meta = meta.clone();
        }
        self.ask.update(cx, |ask, cx| ask.set_meta(Some(&meta), cx));
        self.settings
            .update(cx, |settings, cx| settings.set_meta(Some(&meta), cx));
        cx.notify();
    }

    /// 「新对话」: kept for tests/back-compat without a window handle.
    #[allow(dead_code)]
    pub fn start_new_chat(&mut self, cx: &mut Context<Self>) {
        self.view = ViewId::Ask;
        if !self.prefs.draft.is_empty() {
            self.prefs.draft.clear();
            let _ = self.prefs_store.save(&self.prefs);
        }
        cx.notify();
    }

    /// Toggle between the concrete light/dark appearance and persist the
    /// manual choice.
    pub fn toggle_theme(&mut self, cx: &mut Context<Self>) {
        let next = self.appearance.toggled();
        self.appearance = next;
        self.prefs.theme = next.preference();
        let _ = self.prefs_store.save(&self.prefs);
        theme::apply(next, cx);
        cx.notify();
    }

    /// Persist an update to the user preferences (theme, draft, ...).
    pub fn update_preferences(
        &mut self,
        cx: &mut Context<Self>,
        update: impl FnOnce(&mut Preferences),
    ) {
        update(&mut self.prefs);
        let _ = self.prefs_store.save(&self.prefs);
        cx.notify();
    }

    // -- backend bootstrap --------------------------------------------------

    fn start_backend(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let target = BackendTarget::from_env();
        let client = match ApiClient::new(ClientConfig::new(target.base_url())) {
            Ok(client) => Arc::new(client),
            Err(err) => {
                self.connection = ConnectionState::Failed(format!(
                    "无法初始化网络客户端：{}",
                    err.user_message()
                ));
                return;
            }
        };
        let manager = Arc::new(BackendManager::new(target));
        self.client = Some(Arc::clone(&client));
        self.backend = Some(Arc::clone(&manager));

        let (tx, rx) = mpsc::channel::<BootstrapMessage>();
        let spawn_result = std::thread::Builder::new()
            .name("xindian-backend".to_string())
            .spawn(move || {
                let message = match manager.ensure_ready(&client) {
                    Ok(report) => BootstrapMessage::Ready(report),
                    Err(err) => BootstrapMessage::Failed(err.to_string()),
                };
                let _ = tx.send(message);
            });
        if let Err(err) = spawn_result {
            self.connection = ConnectionState::Failed(format!("无法启动本地服务探测线程：{err}"));
            return;
        }
        self.poll_bootstrap(rx, window, cx);
    }

    fn poll_bootstrap(
        &mut self,
        rx: Receiver<BootstrapMessage>,
        window: &mut Window,
        cx: &mut Context<Self>,
    ) {
        cx.spawn_in(window, async move |this, window| {
            loop {
                match rx.try_recv() {
                    Ok(message) => {
                        let _ = this
                            .update_in(window, |app, _window, cx| app.on_bootstrap(message, cx));
                        break;
                    }
                    Err(TryRecvError::Empty) => {
                        window
                            .background_executor()
                            .timer(BOOTSTRAP_POLL_INTERVAL)
                            .await;
                    }
                    Err(TryRecvError::Disconnected) => {
                        let _ = this.update_in(window, |app, _window, cx| {
                            app.on_bootstrap(
                                BootstrapMessage::Failed("本地服务探测线程意外结束".to_string()),
                                cx,
                            );
                        });
                        break;
                    }
                }
            }
        })
        .detach();
    }

    fn on_bootstrap(&mut self, message: BootstrapMessage, cx: &mut Context<Self>) {
        match message {
            BootstrapMessage::Ready(report) => {
                let meta = report.meta.clone();
                self.meta = Some(meta.clone());
                self.connection = ConnectionState::Ready(report);
                let api = self.client.clone();
                self.ask.update(cx, |ask, cx| {
                    ask.set_api(api.clone(), cx);
                    ask.set_meta(Some(&meta), cx);
                });
                self.history
                    .update(cx, |panel, cx| panel.set_api(api.clone(), cx));
                self.eval
                    .update(cx, |eval, cx| eval.set_api(api.clone(), cx));
                self.settings.update(cx, |settings, cx| {
                    settings.set_api(api, cx);
                    settings.set_meta(Some(&meta), cx);
                });
            }
            BootstrapMessage::Failed(message) => {
                self.connection = ConnectionState::Failed(message);
                self.ask.update(cx, |ask, cx| {
                    ask.set_api(None, cx);
                    ask.set_meta(None, cx);
                });
                self.history.update(cx, |panel, cx| panel.set_api(None, cx));
                self.eval.update(cx, |eval, cx| eval.set_api(None, cx));
                self.settings.update(cx, |settings, cx| {
                    settings.set_api(None, cx);
                    settings.set_meta(None, cx);
                });
            }
        }
        cx.notify();
    }

    fn register_window_hooks(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        // Follow OS appearance changes while the preference is "System".
        let entity = cx.entity().downgrade();
        let appearance_sub = window.observe_window_appearance(move |window, cx| {
            let system_is_dark = is_dark_appearance(window.appearance());
            let _ = entity.update(cx, |app, cx| {
                if app.prefs.theme != ThemePreference::System {
                    return;
                }
                let appearance = app.prefs.resolve_appearance(system_is_dark);
                if appearance != app.appearance {
                    app.appearance = appearance;
                    theme::apply(appearance, cx);
                    cx.notify();
                }
            });
        });
        self._subscriptions.push(appearance_sub);

        // Stop only the sidecar this process started, when the app quits.
        let backend = self.backend.clone();
        let quit_sub = cx.on_app_quit(move |_app, _cx| {
            if let Some(manager) = &backend {
                manager.stop();
            }
            async {}
        });
        self._subscriptions.push(quit_sub);

        // Closing the only window quits the app.
        let close_sub = cx.on_window_closed(|cx, _window_id| cx.quit());
        self._subscriptions.push(close_sub);
    }
}

fn is_dark_appearance(appearance: WindowAppearance) -> bool {
    matches!(
        appearance,
        WindowAppearance::Dark | WindowAppearance::VibrantDark
    )
}

impl Render for XindianApp {
    fn render(&mut self, _window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let p = theme::palette(self.appearance);

        let on_new_chat: ClickHandler = Rc::new(
            cx.listener(|this, _ev: &ClickEvent, window, cx| this.request_new_chat(window, cx)),
        );
        let on_toggle_theme: ClickHandler =
            Rc::new(cx.listener(|this, _ev: &ClickEvent, _window, cx| this.toggle_theme(cx)));
        let on_select_view: ViewSelectHandler =
            Rc::new(cx.listener(|this, view: &ViewId, window, cx| {
                this.request_select_view(*view, window, cx)
            }));

        let status = describe_status(&self.connection);

        // Main content is one of the feature views; sessions B/C replace the
        // placeholder entities with full implementations without touching the
        // shell composition below.
        let content = match self.view {
            ViewId::Ask => self.ask.clone().into_any_element(),
            ViewId::Eval => self.eval.clone().into_any_element(),
            ViewId::Settings => self.settings.clone().into_any_element(),
        };
        let history = self.history.clone().into_any_element();

        let sidebar = shell::render_sidebar(SidebarProps {
            active_view: self.view,
            appearance: self.appearance,
            status,
            history,
            on_new_chat,
            on_select_view,
        });
        let topbar = shell::render_topbar(self.view, self.appearance, on_toggle_theme);

        h_flex()
            .id("app-root")
            .key_context("Xindian")
            .on_action(
                cx.listener(|this, _: &NewChat, window, cx| this.request_new_chat(window, cx)),
            )
            .size_full()
            .bg(p.bg)
            .text_color(p.ink)
            .child(sidebar)
            .child(
                v_flex()
                    .flex_1()
                    .min_w_0()
                    .h_full()
                    .bg(p.bg)
                    .child(topbar)
                    .child(div().flex_1().min_h_0().child(content)),
            )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::api::BackendOrigin;

    fn report(meta: Meta) -> BackendReport {
        BackendReport {
            origin: BackendOrigin::External,
            target: BackendTarget::default(),
            pid: None,
            meta,
        }
    }

    #[test]
    fn starting_status_is_pending() {
        let status = describe_status(&ConnectionState::Starting);
        assert_eq!(status.tone, StatusTone::Pending);
        assert_eq!(status.label, "正在检查本地服务…");
        assert_eq!(status.model, "模型 · —");
    }

    #[test]
    fn failed_status_shows_bad_tone_and_reason() {
        let status = describe_status(&ConnectionState::Failed("连接被拒绝".to_string()));
        assert_eq!(status.tone, StatusTone::Bad);
        assert_eq!(status.label, "无法连接本地服务");
        assert_eq!(status.index, "连接被拒绝");

        let prefixed = describe_status(&ConnectionState::Failed(
            "无法连接本地服务：请求超时（http://127.0.0.1:8765）".to_string(),
        ));
        assert_eq!(prefixed.label, "无法连接本地服务");
        assert_eq!(prefixed.index, "请求超时（http://127.0.0.1:8765）");
    }

    #[test]
    fn ready_status_reflects_config_and_index() {
        let unconfigured = describe_status(&ConnectionState::Ready(report(Meta::default())));
        assert_eq!(unconfigured.tone, StatusTone::Bad);
        assert_eq!(unconfigured.label, "模型未配置");
        assert_eq!(unconfigured.model, "模型 · 未配置");
        assert_eq!(unconfigured.index, "本地索引 · 未构建");

        let no_index = describe_status(&ConnectionState::Ready(report(Meta {
            config_ok: true,
            model: "deepseek".into(),
            index_ready: false,
            ..Default::default()
        })));
        assert_eq!(no_index.tone, StatusTone::Warn);
        assert_eq!(no_index.label, "索引未构建");
        assert_eq!(no_index.model, "模型 · deepseek");

        let mut meta = Meta {
            config_ok: true,
            model: "deepseek".into(),
            index_ready: true,
            ..Default::default()
        };
        meta.knowledge_base.documents = Some(30);
        meta.knowledge_base.pages = Some(2527);
        let ready = describe_status(&ConnectionState::Ready(report(meta)));
        assert_eq!(ready.tone, StatusTone::Ok);
        assert_eq!(ready.label, "就绪 · 本地索引");
        assert_eq!(ready.model, "模型 · deepseek");
        assert_eq!(ready.index, "本地索引 · 30 份文档 / 2527 页");
    }

    #[test]
    fn failed_reason_is_truncated() {
        let long = "错".repeat(100);
        let status = describe_status(&ConnectionState::Failed(long));
        assert_eq!(status.index.chars().count(), 49);
        assert!(status.index.ends_with('…'));
    }
}
