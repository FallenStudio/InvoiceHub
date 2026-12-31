//! Bundled App icons and the narrow runtime surface used by Host RPC.

use std::error::Error;
use std::fmt;
use std::fs;
use std::io::Cursor;
use std::path::Path;
use std::sync::{mpsc, Mutex};
use std::time::{Duration, Instant};

use png::{BitDepth, ColorType, Decoder};
use serde_json::Value;
use tauri::{image::Image, tray::TrayIcon, AppHandle, Manager, Wry};

const MAIN_WINDOW_LABEL: &str = "main";
const STATE_FILE_NAME: &str = "app_icon_state.json";
const MAX_BADGE_COUNT: u32 = 9999;

const WEBSITE_ICON: &[u8] = include_bytes!("../../web/static/app-icon/website/icon_256.png");
const ORANGE_ICON: &[u8] = include_bytes!("../../web/static/app-icon/orange/icon_256.png");
const TEAL_ICON: &[u8] = include_bytes!("../../web/static/app-icon/teal/icon_256.png");
const VIOLET_ICON: &[u8] = include_bytes!("../../web/static/app-icon/violet/icon_256.png");

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AppIconId {
    Website,
    Orange,
    Teal,
    Violet,
}

impl AppIconId {
    pub const DEFAULT: Self = Self::Website;

    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "website" => Some(Self::Website),
            "orange" => Some(Self::Orange),
            "teal" => Some(Self::Teal),
            "violet" => Some(Self::Violet),
            _ => None,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Website => "website",
            Self::Orange => "orange",
            Self::Teal => "teal",
            Self::Violet => "violet",
        }
    }

    fn bytes(self) -> &'static [u8] {
        match self {
            Self::Website => WEBSITE_ICON,
            Self::Orange => ORANGE_ICON,
            Self::Teal => TEAL_ICON,
            Self::Violet => VIOLET_ICON,
        }
    }
}

#[derive(Debug)]
pub enum AppIconError {
    ImageUnavailable,
    TrayUnavailable,
    ApplyFailed,
}

impl fmt::Display for AppIconError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::ImageUnavailable => "bundled App icon is unavailable",
            Self::TrayUnavailable => "desktop tray icon is unavailable",
            Self::ApplyFailed => "desktop App icon update failed",
        })
    }
}

impl Error for AppIconError {}

pub fn load_selected(runtime_dir: &Path) -> AppIconId {
    let state_path = runtime_dir.join("local_state").join(STATE_FILE_NAME);
    let Ok(bytes) = fs::read(state_path) else {
        return AppIconId::DEFAULT;
    };
    let Ok(value) = serde_json::from_slice::<Value>(&bytes) else {
        return AppIconId::DEFAULT;
    };
    value
        .as_object()
        .and_then(|object| object.get("icon"))
        .and_then(Value::as_str)
        .and_then(AppIconId::parse)
        .unwrap_or(AppIconId::DEFAULT)
}

pub fn image_for(icon_id: AppIconId) -> Result<Image<'static>, AppIconError> {
    let decoder = Decoder::new(Cursor::new(icon_id.bytes()));
    let mut reader = decoder
        .read_info()
        .map_err(|_| AppIconError::ImageUnavailable)?;
    let mut rgba = vec![0; reader.output_buffer_size()];
    let output = reader
        .next_frame(&mut rgba)
        .map_err(|_| AppIconError::ImageUnavailable)?;
    // Only compile-time bundled 8-bit RGBA PNGs reach this boundary. Tauri's
    // native tray/window surfaces receive the decoded bytes, never arbitrary image input.
    if output.color_type != ColorType::Rgba || output.bit_depth != BitDepth::Eight {
        return Err(AppIconError::ImageUnavailable);
    }
    rgba.truncate(output.buffer_size());
    Ok(Image::new_owned(rgba, output.width, output.height))
}

fn glyph_5x7(ch: char) -> [u8; 7] {
    match ch {
        '0' => [
            0b01110, 0b10001, 0b10011, 0b10101, 0b11001, 0b10001, 0b01110,
        ],
        '1' => [
            0b00100, 0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110,
        ],
        '2' => [
            0b01110, 0b10001, 0b00001, 0b00110, 0b01000, 0b10000, 0b11111,
        ],
        '3' => [
            0b11110, 0b00001, 0b00001, 0b01110, 0b00001, 0b00001, 0b11110,
        ],
        '4' => [
            0b00010, 0b00110, 0b01010, 0b10010, 0b11111, 0b00010, 0b00010,
        ],
        '5' => [
            0b11111, 0b10000, 0b11110, 0b00001, 0b00001, 0b10001, 0b01110,
        ],
        '6' => [
            0b01110, 0b10000, 0b10000, 0b11110, 0b10001, 0b10001, 0b01110,
        ],
        '7' => [
            0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b01000, 0b01000,
        ],
        '8' => [
            0b01110, 0b10001, 0b10001, 0b01110, 0b10001, 0b10001, 0b01110,
        ],
        '9' => [
            0b01110, 0b10001, 0b10001, 0b01111, 0b00001, 0b00001, 0b01110,
        ],
        '+' => [
            0b00000, 0b00100, 0b00100, 0b11111, 0b00100, 0b00100, 0b00000,
        ],
        _ => [0; 7],
    }
}

fn blend_pixel(rgba: &mut [u8], width: usize, height: usize, x: i32, y: i32, src: [u8; 4]) {
    if x < 0 || y < 0 || x as usize >= width || y as usize >= height || src[3] == 0 {
        return;
    }
    let idx = (y as usize * width + x as usize) * 4;
    let sa = src[3] as f32 / 255.0;
    let da = rgba[idx + 3] as f32 / 255.0;
    let out_a = sa + da * (1.0 - sa);
    if out_a <= 0.0 {
        return;
    }
    for channel in 0..3 {
        let sc = src[channel] as f32 / 255.0;
        let dc = rgba[idx + channel] as f32 / 255.0;
        let out_c = (sc * sa + dc * da * (1.0 - sa)) / out_a;
        rgba[idx + channel] = (out_c * 255.0).round().clamp(0.0, 255.0) as u8;
    }
    rgba[idx + 3] = (out_a * 255.0).round().clamp(0.0, 255.0) as u8;
}

pub fn format_badge_label(unread_count: u32) -> Option<String> {
    if unread_count == 0 {
        None
    } else if unread_count > 99 {
        Some("99+".to_string())
    } else {
        Some(unread_count.to_string())
    }
}

pub fn image_for_with_badge(
    icon_id: AppIconId,
    unread_count: u32,
) -> Result<Image<'static>, AppIconError> {
    let base = image_for(icon_id)?;
    let Some(label) = format_badge_label(unread_count) else {
        return Ok(base);
    };
    let width = base.width() as usize;
    let height = base.height() as usize;
    let mut rgba = base.rgba().to_vec();

    let (radius, span_x, scale): (f32, f32, i32) = match label.len() {
        1 => (68.0, 0.0, 10),
        2 => (74.0, 0.0, 9),
        _ => (68.0, 18.0, 8),
    };
    let margin = 6.0_f32;
    let cy = radius + margin;
    let cx_right = width as f32 - radius - margin;
    let cx_left = cx_right - span_x * 2.0;
    let center_x = (cx_left + cx_right) * 0.5;
    let border_width = 7.0_f32;
    let inner_radius = radius - border_width;

    let min_x = ((cx_left - radius - 2.0).floor() as i32).max(0);
    let max_x = ((cx_right + radius + 2.0).ceil() as i32).min(width as i32 - 1);
    let min_y = ((cy - radius - 2.0).floor() as i32).max(0);
    let max_y = ((cy + radius + 2.0).ceil() as i32).min(height as i32 - 1);

    for py in min_y..=max_y {
        for px in min_x..=max_x {
            let fx = px as f32 + 0.5;
            let fy = py as f32 + 0.5;
            let clamped_x = fx.clamp(cx_left, cx_right);
            let dx = fx - clamped_x;
            let dy = fy - cy;
            let dist = (dx * dx + dy * dy).sqrt();
            if dist <= radius + 1.0 {
                let outer_alpha = (radius + 0.5 - dist).clamp(0.0, 1.0);
                if outer_alpha > 0.0 {
                    if dist <= inner_radius {
                        blend_pixel(&mut rgba, width, height, px, py, [229, 57, 53, 255]);
                    } else {
                        let inner_mix = (inner_radius + 0.5 - dist).clamp(0.0, 1.0);
                        let r = (229.0 * inner_mix + 255.0 * (1.0 - inner_mix)).round() as u8;
                        let g = (57.0 * inner_mix + 255.0 * (1.0 - inner_mix)).round() as u8;
                        let b = (53.0 * inner_mix + 255.0 * (1.0 - inner_mix)).round() as u8;
                        let a = (outer_alpha * 255.0).round() as u8;
                        blend_pixel(&mut rgba, width, height, px, py, [r, g, b, a]);
                    }
                }
            }
        }
    }

    let chars: Vec<char> = label.chars().collect();
    let char_w = 5 * scale;
    let char_h = 7 * scale;
    let gap = scale;
    let total_w = chars.len() as i32 * char_w + (chars.len() as i32 - 1) * gap;
    let start_x = (center_x - total_w as f32 * 0.5).round() as i32;
    let start_y = (cy - char_h as f32 * 0.5).round() as i32;

    for (char_idx, ch) in chars.into_iter().enumerate() {
        let rows = glyph_5x7(ch);
        let ox = start_x + char_idx as i32 * (char_w + gap);
        for (row_idx, bits) in rows.iter().enumerate() {
            for col_idx in 0..5 {
                if (bits >> (4 - col_idx)) & 1 == 1 {
                    let bx = ox + col_idx * scale;
                    let by = start_y + row_idx as i32 * scale;
                    for dy in 0..scale {
                        for dx in 0..scale {
                            blend_pixel(
                                &mut rgba,
                                width,
                                height,
                                bx + dx,
                                by + dy,
                                [255, 255, 255, 255],
                            );
                        }
                    }
                }
            }
        }
    }

    Ok(Image::new_owned(rgba, base.width(), base.height()))
}

// RPCs enqueue work before taking this lock. Holding it on a worker while
// waiting for a reveal or popup on the UI thread would deadlock both threads.
pub struct AppIconState(Mutex<Frame>);

struct Frame {
    current_icon: AppIconId,
    unread_count: u32,
    #[cfg(not(windows))]
    image: Image<'static>,
    tray: Image<'static>,
    #[cfg(windows)]
    handles: Option<win::Handles>,
    #[cfg(windows)]
    pending: Option<win::Handles>,
}

pub enum Change {
    Select(AppIconId),
    Badge(u32),
    Restore,
}

impl AppIconState {
    pub fn new(icon: AppIconId) -> Result<Self, AppIconError> {
        Ok(Self(Mutex::new(Frame::new(icon, 0)?)))
    }

    pub fn tray_image(&self) -> Result<Image<'static>, AppIconError> {
        Ok(self
            .0
            .lock()
            .map_err(|_| AppIconError::ApplyFailed)?
            .tray
            .clone())
    }

    #[cfg(windows)]
    pub fn release_handles(&self) {
        // Only on final Exit, never a cancellable ExitRequested or hide.
        if let Ok(mut frame) = self.0.lock() {
            frame.handles = None;
            frame.pending = None;
        }
    }

    fn update(
        &self,
        change: Change,
        deadline: Instant,
        mut render: impl FnMut(&Frame) -> Result<(), AppIconError>,
    ) -> Result<(), AppIconError> {
        let mut previous = self.0.lock().map_err(|_| AppIconError::ApplyFailed)?;
        if Instant::now() >= deadline {
            return Err(AppIconError::ApplyFailed);
        }
        // If rollback itself failed, restore every surface before allocating
        // another pair. This bounds retention even during a long shell outage.
        #[cfg(windows)]
        if previous.pending.is_some() && !matches!(change, Change::Restore) {
            render(&previous)?;
            previous.pending = None;
        }
        // Python persists only after our acknowledgement. A badge arriving
        // in that gap must inherit the committed in-memory selection.
        let next = match change {
            Change::Select(id) => Frame::new(id, previous.unread_count)?,
            Change::Badge(n) => Frame::new(previous.current_icon, n.min(MAX_BADGE_COUNT))?,
            Change::Restore => return render(&previous),
        };
        if Instant::now() >= deadline {
            return Err(AppIconError::ApplyFailed);
        }
        let applied = render(&next);
        if applied.is_err() || Instant::now() >= deadline {
            if render(&previous).is_err() {
                // A window may still refer to the attempted pair until the
                // next successful full refresh. Never free a borrowed HICON.
                #[cfg(windows)]
                {
                    previous.pending = next.handles;
                }
                eprintln!("InvoiceHub could not restore all icon surfaces");
            }
            return Err(AppIconError::ApplyFailed);
        }
        *previous = next;
        Ok(())
    }
}

impl Frame {
    fn new(current_icon: AppIconId, unread_count: u32) -> Result<Self, AppIconError> {
        let image = image_for_with_badge(current_icon, unread_count)?;
        #[cfg(windows)]
        let tray = win::scaled(&image, false)?;
        #[cfg(not(windows))]
        let tray = resize(&image, 44, 44);
        Ok(Self {
            current_icon,
            unread_count,
            #[cfg(windows)]
            handles: Some(win::Handles::new(&image, &tray)?),
            #[cfg(windows)]
            pending: None,
            #[cfg(not(windows))]
            image,
            tray,
        })
    }

    fn window(&self, window: &tauri::WebviewWindow<Wry>) -> Result<(), AppIconError> {
        #[cfg(windows)]
        {
            self.handles
                .as_ref()
                .ok_or(AppIconError::ApplyFailed)?
                .install(window)
        }
        #[cfg(not(windows))]
        window
            .set_icon(self.image.clone())
            .map_err(|_| AppIconError::ApplyFailed)
    }

    fn render(&self, app: &AppHandle<Wry>) -> Result<(), AppIconError> {
        let tray = app
            .try_state::<TrayIcon>()
            .ok_or(AppIconError::TrayUnavailable)?;
        // Attempt all surfaces even during rollback if the shell is unavailable.
        let mut result = tray
            .set_icon(Some(self.tray.clone()))
            .map_err(|_| AppIconError::ApplyFailed);
        for (label, window) in app.webview_windows() {
            if label == MAIN_WINDOW_LABEL || label.starts_with("invoice-print-") {
                result = result.and(self.window(&window));
            }
        }
        #[cfg(target_os = "macos")]
        {
            result = result.and(set_dock_icon(&self.image));
        }
        result?;
        let mut tooltip = format!("InvoiceHub | PID {}", std::process::id());
        if let Some(label) = format_badge_label(self.unread_count) {
            tooltip.push_str(&format!(" ({label} 条未读通知)"));
        }
        let _ = tray.set_tooltip(Some(tooltip));
        Ok(())
    }
}

fn on_main(
    app: &AppHandle<Wry>,
    action: impl FnOnce(&AppIconState, Instant) -> Result<(), AppIconError> + Send + 'static,
) -> Result<(), AppIconError> {
    let deadline = Instant::now() + Duration::from_secs(5);
    let (tx, rx) = mpsc::sync_channel(1);
    let host = app.clone();
    app.run_on_main_thread(move || {
        let result = host
            .try_state::<AppIconState>()
            .ok_or(AppIconError::ApplyFailed)
            .and_then(|state| action(&state, deadline));
        let _ = tx.send(result);
    })
    .map_err(|_| AppIconError::ApplyFailed)?;
    rx.recv_timeout(deadline.saturating_duration_since(Instant::now()))
        .map_err(|_| AppIconError::ApplyFailed)?
}

pub fn apply(app: &AppHandle<Wry>, change: Change) -> Result<(), AppIconError> {
    let host = app.clone();
    on_main(app, move |state, deadline| {
        state.update(change, deadline, |frame| frame.render(&host))
    })
}

pub fn restore_window(window: &tauri::WebviewWindow<Wry>) -> Result<(), AppIconError> {
    let target = window.clone();
    on_main(window.app_handle(), move |state, deadline| {
        state.update(Change::Restore, deadline, |frame| {
            let result = frame.window(&target);
            #[cfg(target_os = "macos")]
            {
                // tao's macOS window.set_icon is a no-op; re-apply the application icon so
                // Dock and the Cmd+Tab switcher stay aligned when restoring from hidden/tray.
                result.and(set_dock_icon(&frame.image))
            }
            #[cfg(not(target_os = "macos"))]
            {
                result
            }
        })
    })
}

// Area averaging in premultiplied alpha keeps transparent edges clean even
// when a 256px source covers many source pixels per menu-bar pixel.
fn resize(source: &Image<'_>, width: u32, height: u32) -> Image<'static> {
    let mut out = Vec::with_capacity((width * height * 4) as usize);
    let sx = source.width() as f64 / width as f64;
    let sy = source.height() as f64 / height as f64;
    for y in 0..height {
        let (top, bottom) = (y as f64 * sy, (y + 1) as f64 * sy);
        for x in 0..width {
            let (left, right) = (x as f64 * sx, (x + 1) as f64 * sx);
            let mut rgb = [0.0; 3];
            let mut alpha = 0.0;
            for j in top as u32..(bottom.ceil() as u32).min(source.height()) {
                let dy = bottom.min((j + 1) as f64) - top.max(j as f64);
                for i in left as u32..(right.ceil() as u32).min(source.width()) {
                    let dx = right.min((i + 1) as f64) - left.max(i as f64);
                    let index = ((j * source.width() + i) * 4) as usize;
                    let pixel = &source.rgba()[index..index + 4];
                    let weight = dx * dy * pixel[3] as f64;
                    alpha += weight;
                    for k in 0..3 {
                        rgb[k] += weight * pixel[k] as f64;
                    }
                }
            }
            out.extend(rgb.map(|v| (v / alpha.max(f64::EPSILON)).round() as u8));
            out.push((alpha / (sx * sy)).round() as u8);
        }
    }
    Image::new_owned(out, width, height)
}

#[cfg(any(target_os = "macos", windows))]
fn encode_png(image: &Image<'_>) -> Result<Vec<u8>, AppIconError> {
    let mut bytes = Vec::new();
    let mut encoder = png::Encoder::new(&mut bytes, image.width(), image.height());
    encoder.set_color(ColorType::Rgba);
    encoder.set_depth(BitDepth::Eight);
    encoder.set_compression(png::Compression::Fast);
    let mut writer = encoder
        .write_header()
        .map_err(|_| AppIconError::ImageUnavailable)?;
    writer
        .write_image_data(image.rgba())
        .map_err(|_| AppIconError::ImageUnavailable)?;
    writer
        .finish()
        .map_err(|_| AppIconError::ImageUnavailable)?;
    Ok(bytes)
}

#[cfg(target_os = "macos")]
fn set_dock_icon(image: &Image<'_>) -> Result<(), AppIconError> {
    use objc2::{AnyThread, MainThreadMarker};
    use objc2_app_kit::{NSApplication, NSImage};
    use objc2_foundation::NSData;

    let main = MainThreadMarker::new().ok_or(AppIconError::ApplyFailed)?;
    let data = NSData::with_bytes(&encode_png(image)?);
    let icon =
        NSImage::initWithData(NSImage::alloc(), &data).ok_or(AppIconError::ImageUnavailable)?;
    let app = NSApplication::sharedApplication(main);
    // SAFETY: AppKit is on the main thread; the decoded image lives through
    // the setter and redraw. No signed bundle resources are modified.
    unsafe {
        app.setApplicationIconImage(Some(&icon));
    }
    app.dockTile().display();
    Ok(())
}

#[cfg(windows)]
mod win {
    use super::*;
    use windows_sys::Win32::UI::WindowsAndMessaging::*;

    pub(super) fn scaled(image: &Image<'_>, large: bool) -> Result<Image<'static>, AppIconError> {
        let (cx, cy) = if large {
            (SM_CXICON, SM_CYICON)
        } else {
            (SM_CXSMICON, SM_CYSMICON)
        };
        let (w, h) = unsafe { (GetSystemMetrics(cx), GetSystemMetrics(cy)) };
        if w <= 0 || h <= 0 {
            return Err(AppIconError::ImageUnavailable);
        }
        // Alt+Tab and modern Windows Taskbar display icons larger than 100%-DPI SM_CXICON (32px).
        // Floor large HICON at 64px (capped at 256px) while keeping small icons at exact SM_CXSMICON.
        let (target_w, target_h) = if large {
            ((w as u32).clamp(64, 256), (h as u32).clamp(64, 256))
        } else {
            (w as u32, h as u32)
        };
        Ok(resize(image, target_w, target_h))
    }

    // Own only our private (non-LR_SHARED) handles, never the previous
    // WM_SETICON / class values, which may belong to Tauri or the system.
    struct OwnedIcon(isize);
    impl OwnedIcon {
        fn new(image: &Image<'_>) -> Result<Self, AppIconError> {
            let png = encode_png(image)?;
            // RT_ICON accepts PNG on supported Windows. Make the resource DWORD-aligned.
            let mut aligned = vec![0u32; png.len().div_ceil(4)];
            let icon = unsafe {
                std::ptr::copy_nonoverlapping(png.as_ptr(), aligned.as_mut_ptr().cast(), png.len());
                CreateIconFromResourceEx(
                    aligned.as_ptr().cast(),
                    png.len() as u32,
                    1,
                    0x00030000,
                    image.width() as i32,
                    image.height() as i32,
                    LR_DEFAULTCOLOR,
                )
            };
            if icon.is_null() {
                return Err(AppIconError::ImageUnavailable);
            }
            Ok(Self(icon as isize))
        }
    }

    impl Drop for OwnedIcon {
        fn drop(&mut self) {
            unsafe {
                DestroyIcon(self.0 as HICON);
            }
        }
    }

    pub(super) struct Handles {
        big: OwnedIcon,
        small: OwnedIcon,
    }
    impl Handles {
        pub(super) fn new(base: &Image<'_>, small: &Image<'_>) -> Result<Self, AppIconError> {
            Ok(Self {
                big: OwnedIcon::new(&scaled(base, true)?)?,
                small: OwnedIcon::new(small)?,
            })
        }

        pub(super) fn install(
            &self,
            window: &tauri::WebviewWindow<Wry>,
        ) -> Result<(), AppIconError> {
            let hwnd = window.hwnd().map_err(|_| AppIconError::ApplyFailed)?.0;
            // HWND and class borrow this pair. The main thread switches every
            // live window before retiring the previous frame.
            for (kind, slot, icon) in [
                (ICON_BIG, GCLP_HICON, self.big.0),
                (ICON_SMALL, GCLP_HICONSM, self.small.0),
            ] {
                unsafe {
                    SetClassLongPtrW(hwnd, slot, icon);
                    SendMessageW(hwnd, WM_SETICON, kind as usize, icon);
                    if GetClassLongPtrW(hwnd, slot) != icon as usize
                        || SendMessageW(hwnd, WM_GETICON, kind as usize, 0) != icon
                    {
                        return Err(AppIconError::ApplyFailed);
                    }
                }
            }
            unsafe {
                // Force DWM/Shell (Taskbar and Alt+Tab switcher) to refresh cached icons.
                SetWindowPos(
                    hwnd,
                    std::ptr::null_mut(),
                    0,
                    0,
                    0,
                    0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
                );
                // If the window has a separate root owner, mirror WM_SETICON onto it without
                // mutating foreign class longs so Alt+Tab never falls back to a stale owner icon.
                let root_owner = GetAncestor(hwnd, GA_ROOTOWNER);
                if !root_owner.is_null() && root_owner != hwnd {
                    SendMessageW(root_owner, WM_SETICON, ICON_BIG as usize, self.big.0);
                    SendMessageW(root_owner, WM_SETICON, ICON_SMALL as usize, self.small.0);
                    SetWindowPos(
                        root_owner,
                        std::ptr::null_mut(),
                        0,
                        0,
                        0,
                        0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
                    );
                }
            }
            Ok(())
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn area_filter_preserves_alpha_without_transparent_bleed() {
        let src = Image::new_owned(vec![255, 0, 0, 255, 0, 0, 255, 0], 2, 1);
        assert_eq!(resize(&src, 1, 1).rgba(), &[255, 0, 0, 128]);
        let tray = resize(&image_for(AppIconId::Teal).unwrap(), 44, 44);
        assert_eq!(tray.rgba().len(), 44 * 44 * 4);
    }

    #[test]
    fn updates_serialize_and_reject_late_or_failed_changes() {
        let state = AppIconState::new(AppIconId::Website).unwrap();
        let deadline = Instant::now() + Duration::from_secs(5);
        std::thread::scope(|scope| {
            for change in [Change::Badge(7), Change::Select(AppIconId::Orange)] {
                scope.spawn(|| state.update(change, deadline, |_| Ok(())).unwrap());
            }
        });
        let mut calls = Vec::new();
        let result = state.update(Change::Select(AppIconId::Teal), deadline, |frame| {
            calls.push((frame.current_icon, frame.unread_count));
            if calls.len() == 1 {
                Err(AppIconError::ApplyFailed)
            } else {
                Ok(())
            }
        });
        assert!(result.is_err());
        assert_eq!(calls, [(AppIconId::Teal, 7), (AppIconId::Orange, 7)]);
        assert!(state
            .update(Change::Badge(0), Instant::now(), |_| panic!("expired"))
            .is_err());
        let frame = state.0.lock().unwrap();
        assert_eq!(
            (frame.current_icon, frame.unread_count),
            (AppIconId::Orange, 7)
        );
    }

    #[test]
    fn bundled_icons_decode_to_owned_rgba() {
        for icon_id in [
            AppIconId::Website,
            AppIconId::Orange,
            AppIconId::Teal,
            AppIconId::Violet,
        ] {
            let image = image_for(icon_id).expect("bundled icon decodes");
            assert_eq!((image.width(), image.height()), (256, 256));
            assert_eq!(image.rgba().len(), 256 * 256 * 4);
        }
    }

    #[test]
    fn notification_badge_hides_at_zero_and_caps_above_99() {
        assert_eq!(format_badge_label(0), None);
        assert_eq!(format_badge_label(5), Some("5".to_string()));
        assert_eq!(format_badge_label(99), Some("99".to_string()));
        assert_eq!(format_badge_label(100), Some("99+".to_string()));
        assert_eq!(format_badge_label(999), Some("99+".to_string()));

        let base = image_for(AppIconId::Website).expect("base icon");
        let zero = image_for_with_badge(AppIconId::Website, 0).expect("zero badge");
        assert_eq!(base.rgba(), zero.rgba());

        let five = image_for_with_badge(AppIconId::Website, 5).expect("five badge");
        assert_ne!(base.rgba(), five.rgba());

        let hundred = image_for_with_badge(AppIconId::Website, 100).expect("100 badge");
        let five_hundred = image_for_with_badge(AppIconId::Website, 500).expect("500 badge");
        assert_eq!(hundred.rgba(), five_hundred.rgba());

        // Top-right corner region must contain the red circle and white digits.
        let mut has_red = false;
        let mut has_white = false;
        for y in 16..140 {
            for x in 120..248 {
                let idx = (y * 256 + x) * 4;
                let r = five.rgba()[idx];
                let g = five.rgba()[idx + 1];
                let b = five.rgba()[idx + 2];
                if r >= 220 && g <= 65 && b <= 65 {
                    has_red = true;
                }
                if r >= 250 && g >= 250 && b >= 250 {
                    has_white = true;
                }
            }
        }
        assert!(has_red && has_white);
    }
}
