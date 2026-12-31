"""Single source of truth for product and release identity."""

from __future__ import annotations

PRODUCT_NAME = "InvoiceHub"
PRODUCT_DISPLAY_NAME = "一站式发票汇总系统"
PRODUCT_VERSION = "1.2.0"
PYTHON_PACKAGE_VERSION = "1.2.0"
# Formal Windows and macOS artifacts embed exactly this runtime.  Development
# source mode remains compatible with any supported 3.14 patch release.
RELEASE_PYTHON_VERSION = "3.14.6"
RELEASE_TAG = f"v{PRODUCT_VERSION}"
UPDATE_CHANNEL = "stable"
MACOS_BUILD_NUMBER = "1"
API_CONTRACT_VERSION = "2026-08-02-release-update-v1"

WEBSITE_URL = "https://fallenstudio.github.io/InvoiceHub/"
SPONSOR_URL = f"{WEBSITE_URL}#sponsor"
# The bundled product site is independent of the remote update feed.
LOCAL_WEBSITE_PATH = "/website/"
DEVELOPER_NAME = "手冻僵的Fallen"
DEVELOPER_URL = "https://github.com/FallenStudio"
PUBLIC_SOURCE_URL = "https://github.com/FallenStudio/InvoiceHub"
RELEASES_URL = f"{PUBLIC_SOURCE_URL}/releases"
CHANGELOG_URL = f"{PUBLIC_SOURCE_URL}/blob/main/CHANGELOG.md"
PRIVACY_URL = f"{PUBLIC_SOURCE_URL}/blob/main/PRIVACY.md"
NOTICES_URL = f"{PUBLIC_SOURCE_URL}/blob/main/THIRD_PARTY_NOTICES.md"
# Feed hosting remains independent from an optional public website.
# Legacy v1.0.0 clients only accept ``windows-only`` or Sparkle-signed feeds at
# ``latest.json``; newer clients read ``manual.json`` for unsigned dual-platform
# manual downloads while release tooling keeps ``latest.json`` in lockstep for
# v1.0.0 Windows portable installs.
LEGACY_UPDATE_FEED_URL = f"https://fallenstudio.github.io/InvoiceHub/updates/{UPDATE_CHANNEL}/latest.json"
UPDATE_FEED_URL = f"https://fallenstudio.github.io/InvoiceHub/updates/{UPDATE_CHANNEL}/manual.json"

# Feed and artifact URLs are immutable release metadata, not user configuration.
UPDATE_ALLOWED_HOSTS = (
    "github.com",
    "fallenstudio.github.io",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
)

WINDOWS_PACKAGE_ID = "com.invoicehub.windows.x86_64.portable"
MACOS_DMG_PACKAGE_ID = "com.invoicehub.macos.arm64.dmg"
MACOS_SPARKLE_PACKAGE_ID = "com.invoicehub.macos.arm64.sparkle"
# Public preview installation identities are distinct from historical portable
# and internal-alpha artifacts, so receipts cannot be reused across channels.
WINDOWS_NSIS_PREVIEW_PACKAGE_ID = "com.invoicehub.windows.x86_64.nsis-preview"
MACOS_PUBLIC_PREVIEW_PACKAGE_ID = "com.invoicehub.macos.arm64.preview-dmg"
MACOS_SPARKLE_KEYCHAIN_ACCOUNT = "com.invoicehub.release"
TAURI_BUNDLE_IDENTIFIER = "com.invoicehub.desktop"
