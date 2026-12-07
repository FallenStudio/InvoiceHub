//! Bundled App icons and the narrow runtime surface used by Host RPC.

use std::error::Error;
use std::fmt;
use std::fs;
use std::io::Cursor;
use std::path::Path;
use std::sync::atomic::{AtomicU32, Ordering};

use png::{BitDepth, ColorType, Decoder};
use serde_json::Value;
use tauri::{image::Image, tray::TrayIcon, AppHandle, Manager, Wry};

const MAIN_WINDOW_LABEL: &str = "main";
const STATE_FILE_NAME: &str = "app_icon_state.json";
const MAX_BADGE_COUNT: u32 = 9999;

pub struct NotificationBadgeState(AtomicU32);

impl NotificationBadgeState {
    pub const fn new() -> Self {
        Self(AtomicU32::new(0))
    }

    pub fn get(&self) -> u32 {
        self.0.load(Ordering::Acquire)
    }

    pub fn set(&self, count: u32) {
        self.0.store(count.min(MAX_BADGE_COUNT), Ordering::Release);
    }
}

impl Default for NotificationBadgeState {
    fn default() -> Self {
        Self::new()
    }
}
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
        '0' => [0b01110, 0b10001, 0b10011, 0b10101, 0b11001, 0b10001, 0b01110],
        '1' => [0b00100, 0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110],
        '2' => [0b01110, 0b10001, 0b00001, 0b00110, 0b01000, 0b10000, 0b11111],
        '3' => [0b11110, 0b00001, 0b00001, 0b01110, 0b00001, 0b00001, 0b11110],
        '4' => [0b00010, 0b00110, 0b01010, 0b10010, 0b11111, 0b00010, 0b00010],
        '5' => [0b11111, 0b10000, 0b11110, 0b00001, 0b00001, 0b10001, 0b01110],
        '6' => [0b01110, 0b10000, 0b10000, 0b11110, 0b10001, 0b10001, 0b01110],
        '7' => [0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b01000, 0b01000],
        '8' => [0b01110, 0b10001, 0b10001, 0b01110, 0b10001, 0b10001, 0b01110],
        '9' => [0b01110, 0b10001, 0b10001, 0b01111, 0b00001, 0b00001, 0b01110],
        '+' => [0b00000, 0b00100, 0b00100, 0b11111, 0b00100, 0b00100, 0b00000],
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
                            blend_pixel(&mut rgba, width, height, bx + dx, by + dy, [255, 255, 255, 255]);
                        }
                    }
                }
            }
        }
    }

    Ok(Image::new_owned(rgba, base.width(), base.height()))
}

pub fn apply_badge(
    app: &AppHandle<Wry>,
    icon_id: AppIconId,
    unread_count: u32,
) -> Result<(), AppIconError> {
    let clamped = unread_count.min(MAX_BADGE_COUNT);
    if let Some(state) = app.try_state::<NotificationBadgeState>() {
        state.set(clamped);
    }
    let next_image = image_for_with_badge(icon_id, clamped)?;
    let tray = app
        .try_state::<TrayIcon>()
        .ok_or(AppIconError::TrayUnavailable)?;
    tray.set_icon(Some(next_image.clone()))
        .map_err(|_| AppIconError::ApplyFailed)?;
    let tooltip = if clamped > 99 {
        format!("InvoiceHub | PID {} (99+ 条未读通知)", std::process::id())
    } else if clamped > 0 {
        format!("InvoiceHub | PID {} ({} 条未读通知)", std::process::id(), clamped)
    } else {
        format!("InvoiceHub | PID {}", std::process::id())
    };
    let _ = tray.set_tooltip(Some(tooltip));
    if let Some(window) = app.get_webview_window(MAIN_WINDOW_LABEL) {
        let _ = window.set_icon(next_image);
    }
    Ok(())
}

pub fn apply(
    app: &AppHandle<Wry>,
    next_icon: AppIconId,
    previous_icon: AppIconId,
) -> Result<(), AppIconError> {
    let next_image = image_for(next_icon)?;
    let previous_image = image_for(previous_icon)?;
    let tray = app
        .try_state::<TrayIcon>()
        .ok_or(AppIconError::TrayUnavailable)?;
    tray.set_icon(Some(next_image.clone()))
        .map_err(|_| AppIconError::ApplyFailed)?;

    if let Some(window) = app.get_webview_window(MAIN_WINDOW_LABEL) {
        if window.set_icon(next_image).is_err() {
            // The runtime file still names the previous icon until Python receives success.
            // Restore the tray before rejecting so the two visible native surfaces stay aligned.
            let _ = tray.set_icon(Some(previous_image));
            return Err(AppIconError::ApplyFailed);
        }
    }
    let unread = app
        .try_state::<NotificationBadgeState>()
        .map(|state| state.get())
        .unwrap_or(0);
    if unread > 0 {
        let _ = apply_badge(app, next_icon, unread);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::{format_badge_label, image_for, image_for_with_badge, AppIconId};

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
