//! ZM 印章生成器 —— Tauri 2 壳。
//!
//! 前端 = 构建期由 `scripts/build-target.sh` 从仓库根同步来的
//! `src-tauri/static/index.html`（即 `manage_console.html`，零依赖、内嵌完整 JS 引擎）。
//! 因此本壳不含任何业务逻辑：Rust 侧只负责创建窗口并加载静态前端。
//!
//! 唯一 UI 真源仍是仓库根的 `manage_console.html`，`static/` 只是构建产物副本，
//! 不纳入版本控制，以避免两侧分叉。

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
