# InvoiceHub third-party notices

InvoiceHub `1.2.0` is distributed under `AGPL-3.0-or-later`. The
following end-user runtime components, Tauri 2 / Rust desktop host crates, and
selected build components are included in, or used to build, the Windows and
macOS packages. Exact transitive runtime and build-tool inventories are recorded
in the hash locks (`requirements/*.lock`, `src-tauri/Cargo.lock`, and
`frontend/pnpm-lock.yaml`) and generated CycloneDX SBOMs; the license text
shipped by each upstream project remains authoritative.

| Component | Locked version | License | Upstream |
|---|---:|---|---|
| CPython | 3.14.6 | PSF-2.0 | <https://www.python.org/> |
| annotated-doc | 0.0.5 | MIT | <https://github.com/fastapi/annotated-doc> |
| annotated-types | 0.8.0 | MIT | <https://github.com/annotated-types/annotated-types> |
| anyio | 4.14.2 | MIT | <https://github.com/agronholm/anyio> |
| certifi | 2026.7.22 | MPL-2.0 | <https://github.com/certifi/python-certifi> |
| click | 8.4.2 | BSD-3-Clause | <https://github.com/pallets/click> |
| colorama | 0.4.6 (Windows only) | BSD-3-Clause | <https://github.com/tartley/colorama> |
| et-xmlfile | 2.0.0 | MIT | <https://foss.heptapod.net/openpyxl/et_xmlfile> |
| FastAPI | 0.141.1 | MIT | <https://github.com/fastapi/fastapi> |
| h11 | 0.16.0 | MIT | <https://github.com/python-hyper/h11> |
| idna | 3.18 | BSD-3-Clause | <https://github.com/kjd/idna> |
| openpyxl | 3.1.5 | MIT | <https://foss.heptapod.net/openpyxl/openpyxl> |
| packaging | 26.2 | Apache-2.0 OR BSD-2-Clause | <https://github.com/pypa/packaging> |
| Pillow | 12.3.0 | MIT-CMU | <https://github.com/python-pillow/Pillow> |
| Pydantic | 2.13.4 | MIT | <https://github.com/pydantic/pydantic> |
| pydantic-core | 2.46.4 | MIT | <https://github.com/pydantic/pydantic-core> |
| PyMuPDF | 1.28.0 | AGPL-3.0-or-later OR commercial | <https://github.com/pymupdf/PyMuPDF> |
| Starlette | 1.3.1 | BSD-3-Clause | <https://github.com/Kludex/starlette> |
| typing-extensions | 4.16.0 | PSF-2.0 | <https://github.com/python/typing_extensions> |
| typing-inspection | 0.4.2 | MIT | <https://github.com/pydantic/typing-inspection> |
| Uvicorn | 0.52.1 | BSD-3-Clause | <https://github.com/encode/uvicorn> |
| watchdog | 6.0.0 (Windows only) | Apache-2.0 | <https://github.com/gorakhargosh/watchdog> |
| Vue (workspace bundle `web/static/app`) | 3.5.45 | MIT | <https://github.com/vuejs/core> |
| Vue Router (workspace bundle) | 5.4.0 | MIT | <https://github.com/vuejs/router> |
| Pinia (workspace bundle) | 4.1.0 | MIT | <https://github.com/vuejs/pinia> |
| Tauri (`tauri` / `tauri-build`) | 2.11.5 / 2.6.3 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/tauri> |
| tauri-plugin-single-instance | 2.4.3 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/plugins-workspace> |
| tauri-plugin-dialog | 2.7.2 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/plugins-workspace> |
| tauri-plugin-opener | 2.5.4 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/plugins-workspace> |
| tauri-plugin-updater | 2.10.1 | Apache-2.0 OR MIT | <https://github.com/tauri-apps/plugins-workspace> |
| serde_json | 1.0.151 | Apache-2.0 OR MIT | <https://github.com/serde-rs/json> |
| hmac / sha2 | 0.12.1 / 0.10.9 | Apache-2.0 OR MIT | <https://github.com/RustCrypto> |
| getrandom | 0.3.4 | Apache-2.0 OR MIT | <https://github.com/rust-random/getrandom> |
| png | 0.17.16 | Apache-2.0 OR MIT | <https://github.com/image-rs/image-png> |
| libc (Unix host) | 0.2.189 | Apache-2.0 OR MIT | <https://github.com/rust-lang/libc> |
| objc2 (macOS host) | 0.6.4 | MIT | <https://github.com/madsmtm/objc2> |
| objc2-app-kit (macOS host) | 0.3.2 | Zlib OR Apache-2.0 OR MIT | <https://github.com/madsmtm/objc2> |
| objc2-foundation (macOS host) | 0.3.2 | MIT | <https://github.com/madsmtm/objc2> |
| security-framework (macOS host) | 3.7.0 | MIT OR Apache-2.0 | <https://github.com/kornelski/rust-security-framework> |
| windows-sys (Windows host) | 0.61.2 | Apache-2.0 OR MIT | <https://github.com/microsoft/windows-rs> |
| Sparkle | 2.9.2 (macOS legacy reference host) | MIT | <https://github.com/sparkle-project/Sparkle> |
| python-build-standalone | 20260623 artifacts (macOS runtime) | project and bundled component licenses | <https://github.com/astral-sh/python-build-standalone> |
| Lucide (website, application power and appearance icons) | 1.8.0 selected nodes | ISC / MIT for Feather-derived icons | <https://github.com/lucide-icons/lucide> |
| Dela Gothic One (website, default application mark, desktop icon 04, `ink-pulse` skin) | vendored Latin subset | SIL Open Font License 1.1 | <https://github.com/google/fonts/tree/main/ofl/delagothicone> |
| ZCOOL KuaiLe (`ink-pulse` skin) | vendored UI subset | SIL Open Font License 1.1 | <https://github.com/google/fonts/tree/main/ofl/zcoolkuaile> |
| Nunito (`animal-island` skin) | vendored UI subset (3.602) | SIL Open Font License 1.1 | <https://github.com/googlefonts/nunito> |
| Zen Maru Gothic (`animal-island` skin) | vendored UI subset (1.002 / 1.001) | SIL Open Font License 1.1 | <https://github.com/googlefonts/zen-marugothic> |
| Noto Sans SC (`animal-island` skin) | vendored UI subset (2.004-H2) | SIL Open Font License 1.1 | <https://github.com/notofonts/noto-cjk> |

The bundled website includes the license texts at
`website/assets/LICENSE-lucide` and `website/assets/OFL-DelaGothicOne.txt`.
Both accompany the offline site in Windows and macOS packages.
The default application reuses this local font through the bundled website route.
Its power icon is vendored from `lucide-static@1.8.0/icons/power.svg`;
`web/static/icons/LICENSE-lucide` includes the ISC and Feather MIT notices.
The bundled decorative skins ship standalone SIL Open Font License 1.1 texts alongside
their vendored UI subsets at `web/static/skins/ink-pulse/fonts/OFL-DelaGothicOne.txt`,
`web/static/skins/ink-pulse/fonts/OFL-ZCOOLKuaiLe.txt`,
`web/static/skins/animal-island/fonts/OFL-Nunito.txt`,
`web/static/skins/animal-island/fonts/OFL-ZenMaruGothic.txt`, and
`web/static/skins/animal-island/fonts/OFL-NotoSansSC.txt`.

Release-only tools (`pytest`, `httpx2`, `pip-tools`, and `cyclonedx-bom`) are
not placed in the end-user runtime unless a package manifest explicitly lists
them. Their exact versions and hashes are recorded under `requirements/`.

PyMuPDF requires special attention: this release plan uses the AGPL route and
therefore requires complete corresponding source availability. A qualified
person must complete the legal and license review before public distribution;
this file is not legal advice.


## Optional OFD preview component

The development OFD preview component uses OFDRW 2.4.0 and a trimmed Java 21 runtime.
Its complete dependency coordinates, artifact hashes and runtime source are listed in
`tools/ofd-preview/dependencies.lock.json`, `tools/ofd-preview/toolchains.lock.json`
and [component notices](tools/ofd-preview/NOTICE.md). Retained iText libraries use the
AGPL licensing option; OFDRW's Apache-2.0 license does not cover all its dependencies.
Generated components include their own CycloneDX SBOM, notices and Java legal directory.
No fonts or invoice samples from customers are redistributed. Formal `1.2.0`
desktop packages embed the verified platform-matched OFD preview component.


## Public Tax Knowledge Sources & Educational Disclaimer

InvoiceHub's Tax Workbench, Tax Knowledge Base (`TAX-01` / `TAX-02`), Industry Tax Atlas,
Novice Growth guidance, and synthetic practice sandboxes reference or query the following
public official sources on demand (never sending company names, tax IDs, or invoice amounts):

| Public source | Official host / contract | Authority tier | Usage |
|---|---|---|---|
| State Taxation Administration Policy & Statute Repository | `fgk.chinatax.gov.cn` | A-level statute & regulations | Official tax laws, administrative regulations, and normative documents |
| 36 Provincial Unified Tax Knowledge Bases (public login-free portal) | `znhd.<province>.chinatax.gov.cn:8443` | B-level Q&A & guides | Regional tax Q&A, policy guidance, and procedural references by selected province |
| 12366 Taxpayer Service Platform & Monthly Tax Calendar | `12366.chinatax.gov.cn` | B-level service calendar & Q&A | Monthly filing deadline references and common taxpayer Q&A |
| Ministry of Finance / Central Government / National Laws Database | `mof.gov.cn` / `www.gov.cn` / `flk.npc.gov.cn` | A-level laws & accounting standards | Accounting standards (CAS / Small Enterprise AS) and statutory references |
| Public e-Tax Operation Guides & Blank Import Template Contracts | `pt:20260401` / `mx;20250501` (header schemas only) | Public format contracts | In-place filling of user-downloaded blank e-Tax templates; no official template binaries are bundled or redistributed |

**Educational & Self-Check Disclaimer（财税学习与辅助自查免责声明）**:

- All tax reference materials, tax rate matrices, accounting entry examples, three-tier novice
  explanations, external Agent notes, and synthetic practice sandboxes are provided **solely for
  learning, study, and internal pre-bookkeeping self-check assistance**.
- They do **not** constitute professional accounting, tax-agent, CPA, or legal advice, nor do
  they replace official rulings or individual guidance from the competent tax authority.
- A company's actual tax filing obligations, taxpayer classification, applicable tax/levy rates,
  and temporary tax incentives are governed exclusively by its active e-Tax **`税费种认定`**
  (Tax & Fee Registration) and currently effective A-level statutes.
- InvoiceHub does not provide tax-avoidance planning and never automatically executes formal
  invoice issuance, tax filing, amended returns, or tax payment. Users are solely responsible
  for verifying current official texts and for any filing or compliance decisions made in practice.
