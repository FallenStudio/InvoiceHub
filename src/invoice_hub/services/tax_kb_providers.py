"""Pluggable online providers for the public tax knowledge base (TAX-01 K1).

Network I/O happens only for an explicit user search/open/probe. Every hop is checked
against a hard-coded official host allowlist and public-address resolution before any
connection, and outbound query text passes the no-PII guard first.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import ssl
import threading
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

import certifi

MAX_BODY = 2 * 1024 * 1024
MAX_REDIRECTS = 5
HOP_TIMEOUT = 8
USER_AGENT = "InvoiceHub-TaxKB/1"


@dataclass(frozen=True)
class OfficialSource:
    source_id: str
    host: str
    name: str
    authority_level: str


SOURCES = (
    OfficialSource("chinatax_fgk", "fgk.chinatax.gov.cn", "国家税务总局税收政策法规库", "A_STATUTE"),
    OfficialSource("chinatax_12366", "12366.chinatax.gov.cn", "12366 纳税服务平台", "B_OFFICIAL_QA"),
    OfficialSource("chinatax_www", "www.chinatax.gov.cn", "国家税务总局", "A_STATUTE"),
    OfficialSource("mof_szs", "szs.mof.gov.cn", "财政部税政司", "A_STATUTE"),
    OfficialSource("mof_www", "www.mof.gov.cn", "财政部", "A_STATUTE"),
    OfficialSource("gov_cn", "www.gov.cn", "中国政府网", "A_STATUTE"),
    OfficialSource("npc_flk", "flk.npc.gov.cn", "国家法律法规数据库", "A_STATUTE"),
)
SOURCE_BY_HOST = {source.host: source for source in SOURCES}
WHITELIST_HOSTS = frozenset(SOURCE_BY_HOST)


class ProviderError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class ProviderUnavailable(ProviderError):
    """Network, timeout or upstream failure: callers degrade to the cached subset."""


class UrlBlocked(ProviderError):
    """Allowlist/SSRF violation. Never retried and never degraded into a different host."""


class NotModified(Exception):
    pass


class QueryRejected(ValueError):
    def __init__(self, reasons: list[str]) -> None:
        super().__init__("查询词包含企业身份或业务数据")
        self.reasons = reasons


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: bytes = b""
    url: str = ""


Transport = Callable[[str, dict[str, str]], Response]
Resolver = Callable[[str], Iterable[str]]


# ---- outbound no-PII guard -------------------------------------------------------------

_COMPANY_SUFFIXES = ("股份有限公司", "有限责任公司", "有限公司", "分公司", "合伙企业", "个体工商户", "公司")
_PII_PATTERNS = (
    ("统一社会信用代码或纳税人识别号", re.compile(r"(?<![0-9A-Z])(?=[0-9A-Z]{15,20}(?![0-9A-Z]))(?=[0-9A-Z]*\d)[0-9A-Z]{15,20}", re.I)),
    ("发票号码或长数字编号", re.compile(r"\d{8,}")),
    ("业务金额", re.compile(r"[¥￥]\s*\d|\d+\.\d{2}(?!\d)|\d{5,}(?:\.\d+)?\s*元")),
)


def company_name_variants(names: Iterable[str]) -> list[str]:
    variants = set()
    for name in names:
        compact = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(name or ""))).casefold()
        if len(compact) < 4:
            continue
        variants.add(compact)
        for suffix in _COMPANY_SUFFIXES:
            if compact.endswith(suffix) and len(compact) - len(suffix) >= 4:
                variants.add(compact[: -len(suffix)])
                break
    return sorted(variants, key=len, reverse=True)


def check_outbound_query(text: str, company_names: Iterable[str]) -> None:
    """Refuse (not strip) a query carrying registered company names, tax ids, invoice numbers or amounts.

    Reasons name the category only; the matched value is never echoed back or logged.
    """
    normalized = unicodedata.normalize("NFKC", text or "")
    compact = re.sub(r"\s+", "", normalized).casefold()
    reasons = [label for label, pattern in _PII_PATTERNS if pattern.search(normalized)]
    if any(variant in compact for variant in company_name_variants(company_names)):
        reasons.insert(0, "已登记公司名称")
    if reasons:
        raise QueryRejected(reasons)


# ---- URL allowlist and SSRF checks -----------------------------------------------------

def validate_url(url: str) -> str:
    """Return the canonical URL (lower-case host, no fragment) or raise ``UrlBlocked``."""
    try:
        parts = urlsplit(str(url).strip())
        port = parts.port
    except ValueError:
        raise UrlBlocked("TAX_KB_URL_BLOCKED", "链接格式无效。") from None
    host = (parts.hostname or "").rstrip(".").lower()
    if parts.scheme != "https" or parts.username or parts.password or port not in (None, 443):
        raise UrlBlocked("TAX_KB_URL_BLOCKED", "只允许无凭据的 HTTPS 官方链接。")
    if host not in WHITELIST_HOSTS:
        raise UrlBlocked("TAX_KB_URL_BLOCKED", "目标不在官方域名白名单内。")
    return urlunsplit(("https", host, parts.path or "/", parts.query, ""))


def default_resolver(host: str) -> list[str]:
    return sorted({info[4][0] for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})


def check_public_resolution(host: str, resolver: Resolver) -> None:
    try:
        addresses = list(resolver(host))
    except OSError:
        raise ProviderUnavailable("TAX_KB_UPSTREAM_UNREACHABLE", "官方站点暂时无法解析。") from None
    # An allowlisted name that resolves to loopback/private space is treated as hostile (DNS rebinding, hosts file).
    if not addresses or not all(ipaddress.ip_address(address.split("%")[0]).is_global for address in addresses):
        raise UrlBlocked("TAX_KB_URL_BLOCKED", "官方域名解析到非公网地址，已阻断。")


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def https_transport(url: str, headers: dict[str, str]) -> Response:
    """One hop, never following redirects itself; the provider validates every Location."""
    opener = build_opener(_NoRedirect(), HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())))
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml", **headers})
    try:
        response = opener.open(request, timeout=HOP_TIMEOUT)
    except HTTPError as exc:
        response = exc
    except (URLError, OSError, ValueError):
        raise ProviderUnavailable("TAX_KB_UPSTREAM_UNREACHABLE", "官方站点暂时无法访问。") from None
    with response:
        body = response.read(MAX_BODY + 1)
        if len(body) > MAX_BODY:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_TOO_LARGE", "官方页面过大，已放弃读取。")
        return Response(response.code, {key.lower(): value for key, value in response.headers.items()}, body, url)


# ---- HTML -> plain Markdown ------------------------------------------------------------

_DROP = {"script", "style", "noscript", "template", "iframe", "object", "embed", "svg", "math", "form", "button", "select",
         "textarea", "head", "nav", "footer"}
_BLOCK = {"p", "div", "section", "article", "main", "table", "tr", "ul", "ol", "dl", "dd", "dt", "blockquote", "pre", "center", "br"}


class _Sanitizer(HTMLParser):
    """Keep text only. Tags, attributes and URLs are discarded, so no handler or script survives."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.drop_tag: str | None = None
        self.drop_depth = 0
        self.title: list[str] = []
        self.in_title = False
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._anchor: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.in_title = True
            return
        if self.drop_tag is not None:
            # Count only the dropped tag itself: unclosed <li>/<p> inside it must not swallow the rest of the page.
            self.drop_depth += tag == self.drop_tag
            return
        if tag in _DROP:
            self.drop_tag, self.drop_depth = tag, 1
            return
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.parts.append("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.parts.append("\n- ")
        elif tag in ("td", "th"):
            self.parts.append(" | ")
        elif tag in _BLOCK:
            self.parts.append("\n\n" if tag != "br" else "\n")
        elif tag == "a":
            self._href = dict(attrs).get("href")
            self._anchor = []

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
            return
        if self.drop_tag is not None:
            if tag == self.drop_tag:
                self.drop_depth -= 1
                if not self.drop_depth:
                    self.drop_tag = None
            return
        if tag in _BLOCK or tag.startswith("h") and tag[1:].isdigit():
            self.parts.append("\n\n")
        elif tag == "a" and self._href is not None:
            self.links.append((self._href, "".join(self._anchor).strip()))
            self._href = None

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)
            return
        if self.drop_tag is not None:
            return
        if self._href is not None:
            self._anchor.append(data)
        self.parts.append(re.sub(r"[ \t\r\f\v\n]+", " ", data))


def _escape_markup(text: str) -> str:
    # Decoded entities such as "&lt;script&gt;" become literal "<script>" text; re-escape so no renderer reads markup.
    return text.replace("<", "&lt;").replace(">", "&gt;")


def parse_html(html: str) -> tuple[str, str, list[tuple[str, str]]]:
    """Return (title, markdown, links). Markdown keeps only headings, paragraphs, list items and table cells."""
    parser = _Sanitizer()
    parser.feed(html)
    parser.close()
    lines = [re.sub(r" {2,}", " ", line).strip() for line in "".join(parser.parts).split("\n")]
    markdown = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    title = re.sub(r"\s+", " ", "".join(parser.title)).strip()
    return _escape_markup(title), _escape_markup(markdown), parser.links


_BRACKETS = str.maketrans({"[": "〔", "]": "〕", "［": "〔", "］": "〕", "【": "〔", "】": "〕", "(": "〔", ")": "〕", "（": "〔", "）": "〕",
                           "﹝": "〔", "﹞": "〕"})
DOC_NO_PATTERN = re.compile(
    r"((?:财政部|国家税务总局|税务总局|海关总署|国务院|国家发展改革委|人力资源社会保障部|全国人民代表大会常务委员会)[一-龥、 ]{0,30}?"
    r"(?:公告|令|通知)\s*〔?\s*\d{4}\s*〕?\s*年?\s*第\s*\d+\s*号"
    r"|[一-龥]{1,8}[〔\[［(（]\s*\d{4}\s*[〕\]］)）]\s*\d+\s*号)")


def normalize_doc_no(value: str) -> str:
    text = unicodedata.normalize("NFKC", value or "").translate(_BRACKETS)
    return re.sub(r"\s+", "", text)


def extract_doc_no(text: str) -> str | None:
    match = DOC_NO_PATTERN.search(unicodedata.normalize("NFKC", text or "").translate(_BRACKETS))
    return re.sub(r"\s+", " ", match.group(1)).strip() if match else None


def extract_publish_date(text: str) -> str | None:
    match = re.search(r"(?:发布日期|发文日期|成文日期|发布时间)[:：\s]*(\d{4})[-年/.](\d{1,2})[-月/.](\d{1,2})", text or "")
    if not match:
        return None
    year, month, day = (int(part) for part in match.groups())
    return f"{year:04d}-{month:02d}-{day:02d}" if 1 <= month <= 12 and 1 <= day <= 31 else None


def decode_body(response: Response) -> str:
    charset = None
    match = re.search(r"charset=([\w-]+)", response.headers.get("content-type", ""), re.I)
    if match:
        charset = match.group(1)
    else:
        meta = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", response.body[:4096], re.I)
        charset = meta.group(1).decode("ascii") if meta else None
    for candidate in (charset, "utf-8", "gb18030"):
        if not candidate:
            continue
        try:
            return response.body.decode(candidate)
        except (LookupError, UnicodeDecodeError):
            continue
    return response.body.decode("utf-8", errors="replace")


# ---- providers -------------------------------------------------------------------------

class TaxKnowledgeProvider(Protocol):
    name: str

    def search(self, query: str, filters: dict) -> list[dict]: ...

    def fetch_document(self, url: str, etag: str | None = None) -> dict: ...

    def check_source_health(self) -> dict[str, dict]: ...

    def search_configured(self) -> bool: ...


def classify(source: OfficialSource, title: str, doc_no: str | None) -> tuple[str, str]:
    """Conservative authority: A level only for a statute host page that carries a document number.

    A false A would let an interpretation back a computable rule; a false B only costs a manual review.
    """
    if source.authority_level == "B_OFFICIAL_QA":
        return "B_OFFICIAL_QA", "FAQ"
    if doc_no and "解读" not in title and "答记者问" not in title:
        return "A_STATUTE", "REGULATION"
    return "B_INTERPRETATION", "INTERPRETATION"


def _issuer(doc_no: str | None, source: OfficialSource) -> str:
    match = re.match(r"(.+?)(?:公告|令|通知)", doc_no or "")
    return match.group(1).strip() if match and "〔" not in match.group(1) else source.name


@dataclass
class OfficialWhitelistProvider:
    """Default provider: on-demand HTTPS reads of hard-coded official hosts only.

    ``search_endpoints`` maps a source id to a result-page URL template containing ``{q}``.
    It ships empty: official search pages change without notice and no adapter has been
    verified against live sites yet, so online search reports itself unconfigured instead of
    guessing. Opening a known document URL works without it.
    """

    transport: Transport = https_transport
    resolver: Resolver = default_resolver
    search_endpoints: dict[str, str] = field(default_factory=dict)
    query_guard: Callable[[str], None] = lambda _query: None
    name: str = "official_whitelist"
    max_parallel: int = 2

    def __post_init__(self) -> None:
        for source_id, template in self.search_endpoints.items():
            if source_id not in {source.source_id for source in SOURCES} or "{q}" not in template:
                raise ValueError("search endpoint must belong to an allowlisted source and contain {q}")
            validate_url(template.replace("{q}", "x"))
        self._slots = threading.BoundedSemaphore(self.max_parallel)

    def search_configured(self) -> bool:
        return bool(self.search_endpoints)

    def _hop(self, url: str, headers: dict[str, str]) -> Response:
        if not self._slots.acquire(blocking=False):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_BUSY", "官方站点请求过于频繁，请稍后再试。")
        result: dict = {}

        # DNS resolution ignores socket timeouts; a daemon worker bounds the total wall time per hop.
        def run():
            try:
                check_public_resolution(urlsplit(url).hostname or "", self.resolver)
                result["response"] = self.transport(url, headers)
            except Exception as exc:  # Re-raised below as a sanitized code; transport text may carry URLs.
                result["error"] = exc
            finally:
                self._slots.release()

        worker = threading.Thread(target=run, daemon=True, name="invoicehub-tax-kb")
        worker.start()
        worker.join(HOP_TIMEOUT + 2)
        if worker.is_alive():
            raise ProviderUnavailable("TAX_KB_UPSTREAM_TIMEOUT", "官方站点响应超时。")
        error = result.get("error")
        if isinstance(error, ProviderError):
            raise error
        if error is not None:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_UNREACHABLE", "官方站点暂时无法访问。")
        return result["response"]

    def _get(self, url: str, etag: str | None = None) -> Response:
        current = validate_url(url)
        headers = {"If-None-Match": etag} if etag else {}
        for _ in range(MAX_REDIRECTS + 1):
            response = self._hop(current, headers)
            if response.status in (301, 302, 303, 307, 308):
                location = response.headers.get("location")
                if not location:
                    raise ProviderUnavailable("TAX_KB_UPSTREAM_BAD_REDIRECT", "官方站点重定向无效。")
                # Each hop is re-validated: an allowlisted page must not bounce us to an internal or foreign host.
                current = validate_url(urljoin(current, location))
                continue
            if response.status == 304:
                raise NotModified()
            if response.status == 200:
                response.url = current
                return response
            if response.status in (404, 410):
                raise ProviderUnavailable("TAX_KB_UPSTREAM_NOT_FOUND", "官方页面不存在或已下线。")
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", f"官方站点返回 HTTP {response.status}。")
        raise UrlBlocked("TAX_KB_URL_BLOCKED", "重定向次数过多，已阻断。")

    def search(self, query: str, filters: dict) -> list[dict]:
        self.query_guard(query)
        if not self.search_endpoints:
            raise ProviderUnavailable("TAX_KB_ONLINE_SEARCH_UNCONFIGURED", "尚未配置已核验的官方在线检索入口。")
        results, failures = [], 0
        for source_id, template in self.search_endpoints.items():
            try:
                response = self._get(template.replace("{q}", quote(query)))
            except (ProviderUnavailable, UrlBlocked):
                failures += 1
                continue
            _title, _markdown, links = parse_html(decode_body(response))
            for href, text in links:
                try:
                    target = validate_url(urljoin(response.url, href))
                except UrlBlocked:
                    continue
                if len(text) < 4:
                    continue
                source = SOURCE_BY_HOST[urlsplit(target).hostname]
                doc_no = extract_doc_no(text)
                authority, source_type = classify(source, text, doc_no)
                results.append({"external_key": target, "raw_url": target, "title": _escape_markup(text)[:500],
                                "doc_no": doc_no, "authority_level": authority, "source_type": source_type, "source_id": source_id})
        if failures == len(self.search_endpoints):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_UNREACHABLE", "所有官方检索入口均不可达。")
        seen, unique = set(), []
        for item in results:
            if item["external_key"] not in seen:
                seen.add(item["external_key"])
                unique.append(item)
        return unique

    def fetch_document(self, url: str, etag: str | None = None) -> dict:
        response = self._get(url, etag)
        content_type = response.headers.get("content-type", "text/html").split(";")[0].strip().lower()
        if content_type not in ("text/html", "application/xhtml+xml", "text/plain"):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_UNSUPPORTED", "官方页面类型暂不支持解析。")
        title, markdown, _links = parse_html(decode_body(response))
        heading = re.search(r"^# (.+)$", markdown, re.M)
        title = (heading.group(1).strip() if heading else title) or "未命名官方页面"
        source = SOURCE_BY_HOST[urlsplit(response.url).hostname]
        doc_no = extract_doc_no(title + "\n" + markdown[:2000])
        authority, source_type = classify(source, title, doc_no)
        return {
            "external_key": response.url, "raw_url": response.url, "title": title[:500], "content_md": markdown,
            "authority_level": authority, "source_type": source_type, "doc_no": doc_no,
            "doc_no_norm": normalize_doc_no(doc_no) if doc_no else None, "issuer": _issuer(doc_no, source),
            "publish_date": extract_publish_date(markdown),
            # Effective dates/status and revision relations are never inferred from page prose.
            "effective_status": "UNKNOWN", "etag": response.headers.get("etag"), "relations": [], "source_id": source.source_id,
        }

    def check_source_health(self) -> dict[str, dict]:
        report = {}
        for source in SOURCES:
            try:
                self._get(f"https://{source.host}/")
                report[source.source_id] = {"ok": True, "error": ""}
            except (ProviderUnavailable, UrlBlocked, NotModified) as exc:
                report[source.source_id] = {"ok": isinstance(exc, NotModified), "error": getattr(exc, "code", "")}
        return report


class RemoteIndexProvider:
    """Reserved slot for a future lightweight public index (Phase K3); not wired by default."""

    name = "remote_index"

    def search_configured(self) -> bool:
        return False

    def search(self, query: str, filters: dict) -> list[dict]:
        raise ProviderUnavailable("TAX_KB_REMOTE_INDEX_UNCONFIGURED", "未配置远端索引。")

    def fetch_document(self, url: str, etag: str | None = None) -> dict:
        raise ProviderUnavailable("TAX_KB_REMOTE_INDEX_UNCONFIGURED", "未配置远端索引。")

    def check_source_health(self) -> dict[str, dict]:
        return {}
