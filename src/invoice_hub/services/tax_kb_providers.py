"""Pluggable online providers for the public tax knowledge base (TAX-01 K1).

Network I/O happens only for an explicit user search/open/probe. Every hop is checked
against a hard-coded official host allowlist and public-address resolution before any
connection, and outbound query text passes the no-PII guard first.
"""
from __future__ import annotations

import base64
import ipaddress
import json
import re
import socket
import threading
import unicodedata
import zlib
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from html.parser import HTMLParser
from http.client import HTTPException
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from invoice_hub.services.tax_kb_catalog import (
    GUIDE_SOURCE,
    ZNHD_COLUMNS,
    attachments,
    catalog_nodes,
    guide_markdown,
    guide_matches,
)
from invoice_hub.services.tax_kb_http import TaxKbConnections, TaxKbHTTPSHandler

MAX_BODY = 2 * 1024 * 1024
MAX_REDIRECTS = 5
HOP_TIMEOUT = 8
USER_AGENT = "InvoiceHub-TaxKB/1"
ZNHD_NATIONAL_ZSQY = 12703
TAX_12366 = "https://12366.chinatax.gov.cn"
TAX_12366_DETAIL_PATHS = {"chinatax_12366_guide": "/bsznBLH/getOneBszn", "chinatax_12366_law": "/sscx/detail"}
ZNHD_FIELDS = tuple(ZNHD_COLUMNS.values())
FORM_PATH = "/sscx/bzdsDetail"


@dataclass(frozen=True)
class OfficialSearchPage:
    items: list[dict]
    total: int | None
    row_count: int


def _page_number(value: object) -> int | None:
    if type(value) is int and 0 <= value <= 2_147_483_647:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,9}", value):
        return int(value)
    return None


def _page_total(data: dict, page: int, size: int, count: int, *, znhd: bool) -> int | None:
    # Count the original rows before dropping unreadable links. Otherwise one
    # unsupported result could make the next official page unreachable.
    page_key, total_key = ("PageNumber", "Total") if znhd else ("cupage", "totalRow")
    current = _page_number(data.get(page_key))
    total = _page_number(data.get(total_key))
    offset = (page - 1) * size
    if (
        (current != page and (page > 1 or page_key in data))
        or (total is None and (page > 1 or total_key in data))
        or (znhd and "PageSize" in data and _page_number(data["PageSize"]) != size)
        or count > size
        or (total is not None and (page > 1 and offset >= total or count != max(0, min(size, total - offset))))
    ):
        raise ProviderUnavailable("TAX_KB_PAGE_MISMATCH", "官网返回的页码或条数有变化，请重新查询。")
    return total


@dataclass(frozen=True)
class OfficialSource:
    source_id: str
    host: str
    name: str
    authority_level: str
    port: int = 443
    probe_path: str = "/"


@dataclass(frozen=True)
class ZnhdProvince:
    slug: str
    region_code: str
    label: str
    zsqy_id: int
    ssjg_code: str


# Exact 36 provincial tax bureaus exposed on znhd.<slug>.chinatax.gov.cn:8443.
# Wildcard hosts are strictly forbidden; only these 36 exact hosts may use :8443.
# ssjg_code uses 12366's verified 9-digit unitcode (provinces.json: "1" + 6-digit code + "00");
# the earlier 11-digit codes silently returned empty lists on 12366 monthly calendar queries.
ZNHD_PROVINCES = (
    ZnhdProvince("beijing", "110000", "北京市", 12704, "111000000"),
    ZnhdProvince("tianjin", "120000", "天津市", 12709, "112000000"),
    ZnhdProvince("hebei", "130000", "河北省", 12710, "113000000"),
    ZnhdProvince("shanxi", "140000", "山西省", 12711, "114000000"),
    ZnhdProvince("neimenggu", "150000", "内蒙古自治区", 12712, "115000000"),
    ZnhdProvince("liaoning", "210000", "辽宁省", 12713, "121000000"),
    ZnhdProvince("dalian", "210200", "大连市", 12741, "121020000"),
    ZnhdProvince("jilin", "220000", "吉林省", 12714, "122000000"),
    ZnhdProvince("heilongjiang", "230000", "黑龙江省", 12715, "123000000"),
    ZnhdProvince("shanghai", "310000", "上海市", 12716, "131000000"),
    ZnhdProvince("jiangsu", "320000", "江苏省", 12717, "132000000"),
    ZnhdProvince("zhejiang", "330000", "浙江省", 12718, "133000000"),
    ZnhdProvince("ningbo", "330200", "宁波市", 12742, "133020000"),
    ZnhdProvince("anhui", "340000", "安徽省", 12719, "134000000"),
    ZnhdProvince("fujian", "350000", "福建省", 12720, "135000000"),
    ZnhdProvince("xiamen", "350200", "厦门市", 12743, "135020000"),
    ZnhdProvince("jiangxi", "360000", "江西省", 12721, "136000000"),
    ZnhdProvince("shandong", "370000", "山东省", 12722, "137000000"),
    ZnhdProvince("qingdao", "370200", "青岛市", 12744, "137020000"),
    ZnhdProvince("henan", "410000", "河南省", 12723, "141000000"),
    ZnhdProvince("hubei", "420000", "湖北省", 12724, "142000000"),
    ZnhdProvince("hunan", "430000", "湖南省", 12725, "143000000"),
    ZnhdProvince("guangdong", "440000", "广东省", 12726, "144000000"),
    ZnhdProvince("shenzhen", "440300", "深圳市", 12745, "144030000"),
    ZnhdProvince("guangxi", "450000", "广西壮族自治区", 12727, "145000000"),
    ZnhdProvince("hainan", "460000", "海南省", 12739, "146000000"),
    ZnhdProvince("chongqing", "500000", "重庆市", 12740, "150000000"),
    ZnhdProvince("sichuan", "510000", "四川省", 12728, "151000000"),
    ZnhdProvince("guizhou", "520000", "贵州省", 12729, "152000000"),
    ZnhdProvince("yunnan", "530000", "云南省", 12730, "153000000"),
    ZnhdProvince("xizang", "540000", "西藏自治区", 12731, "154000000"),
    ZnhdProvince("shaanxi", "610000", "陕西省", 12732, "161000000"),
    ZnhdProvince("gansu", "620000", "甘肃省", 12733, "162000000"),
    ZnhdProvince("qinghai", "630000", "青海省", 12734, "163000000"),
    ZnhdProvince("ningxia", "640000", "宁夏回族自治区", 12735, "164000000"),
    ZnhdProvince("xinjiang", "650000", "新疆维吾尔自治区", 12736, "165000000"),
)
ZNHD_BY_HOST = {f"znhd.{item.slug}.chinatax.gov.cn": item for item in ZNHD_PROVINCES}
ZNHD_HOSTS = frozenset(ZNHD_BY_HOST)
ZNHD_BY_REGION = {item.region_code: item for item in ZNHD_PROVINCES}

SOURCES = (
    OfficialSource("chinatax_fgk", "fgk.chinatax.gov.cn", "国家税务总局税收政策法规库", "A_STATUTE"),
    OfficialSource("chinatax_12366", "12366.chinatax.gov.cn", "12366 纳税服务平台", "B_OFFICIAL_QA"),
    OfficialSource(
        "chinatax_znhd",
        "znhd.jiangsu.chinatax.gov.cn",
        "国家税务总局统一税费知识库（36 省免登录）",
        "B_OFFICIAL_QA",
        port=8443,
        probe_path="/znhdzsknsrd/",
    ),
    OfficialSource("chinatax_www", "www.chinatax.gov.cn", "国家税务总局", "A_STATUTE"),
    OfficialSource("mof_szs", "szs.mof.gov.cn", "财政部税政司", "A_STATUTE"),
    OfficialSource("mof_www", "www.mof.gov.cn", "财政部", "A_STATUTE"),
    OfficialSource("gov_cn", "www.gov.cn", "中国政府网", "A_STATUTE"),
    OfficialSource("npc_flk", "flk.npc.gov.cn", "国家法律法规数据库", "A_STATUTE"),
)
SOURCE_BY_HOST = {source.host: source for source in SOURCES}
WHITELIST_HOSTS = frozenset(source.host for source in SOURCES if source.port == 443)


def source_for_host(host: str) -> OfficialSource | None:
    clean = (host or "").rstrip(".").lower()
    if clean in ZNHD_HOSTS:
        return SOURCE_BY_HOST["znhd.jiangsu.chinatax.gov.cn"]
    return SOURCE_BY_HOST.get(clean)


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
PostTransport = Callable[[str, dict[str, str], bytes], Response]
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
    if parts.scheme != "https" or parts.username is not None or parts.password is not None or "\\" in str(url):
        raise UrlBlocked("TAX_KB_URL_BLOCKED", "只允许无凭据的 HTTPS 官方链接。")
    if host in ZNHD_HOSTS:
        if port != 8443:
            raise UrlBlocked("TAX_KB_URL_BLOCKED", "统一税费知识库节点仅允许通过 HTTPS 8443 端口访问。")
        return urlunsplit(("https", f"{host}:8443", parts.path or "/", parts.query, ""))
    if host in WHITELIST_HOSTS:
        if port not in (None, 443):
            raise UrlBlocked("TAX_KB_URL_BLOCKED", "常规官方站点仅允许通过默认 HTTPS 443 端口访问。")
        return urlunsplit(("https", host, parts.path or "/", parts.query, ""))
    raise UrlBlocked("TAX_KB_URL_BLOCKED", "目标不在官方域名白名单内。")


def default_resolver(host: str) -> list[str]:
    return sorted({str(info[4][0]) for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})


def check_public_resolution(host: str, resolver: Resolver) -> None:
    try:
        addresses = list(resolver(host))
    except OSError:
        raise ProviderUnavailable("TAX_KB_UPSTREAM_UNREACHABLE", "官方站点暂时无法解析。") from None
    # An allowlisted name that resolves to loopback/private space is treated as hostile (DNS rebinding, hosts file).
    if not addresses or not all(ipaddress.ip_address(address.split("%")[0]).is_global for address in addresses):
        raise UrlBlocked("TAX_KB_URL_BLOCKED", "官方域名解析到非公网地址，已阻断。")


def decompress_response_body(body: bytes, headers: dict[str, str], *, limit: int = MAX_BODY) -> bytes:
    """Safely inflate gzip bodies up to ``limit`` bytes to defeat compression bombs."""
    encoding = str(headers.get("content-encoding", "")).lower()
    if body[:2] != b"\x1f\x8b" and "gzip" not in encoding:
        if len(body) > limit:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_TOO_LARGE", "官方响应过大，已放弃读取。")
        return body
    decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
    chunks: list[bytes] = []
    total = 0
    view = memoryview(body)
    chunk_size = 32 * 1024
    try:
        for offset in range(0, len(view), chunk_size):
            piece = decompressor.decompress(view[offset : offset + chunk_size], max_length=limit - total + 1)
            total += len(piece)
            if total > limit:
                raise ProviderUnavailable("TAX_KB_UPSTREAM_TOO_LARGE", "官方页面解压后体积超过 2 MiB 上限，已放弃读取。")
            chunks.append(piece)
        while decompressor.unconsumed_tail:
            piece = decompressor.decompress(decompressor.unconsumed_tail, max_length=limit - total + 1)
            total += len(piece)
            if total > limit:
                raise ProviderUnavailable("TAX_KB_UPSTREAM_TOO_LARGE", "官方页面解压后体积超过 2 MiB 上限，已放弃读取。")
            chunks.append(piece)
        tail = decompressor.flush()
        total += len(tail)
        if total > limit:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_TOO_LARGE", "官方页面解压后体积超过 2 MiB 上限，已放弃读取。")
        if tail:
            chunks.append(tail)
    except zlib.error:
        raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "官方站点返回的压缩数据损坏。") from None
    return b"".join(chunks)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _execute_https_request(request: Request, url: str, pool: TaxKbConnections | None = None) -> Response:
    request.add_header("Accept-Encoding", "gzip")
    handler = TaxKbHTTPSHandler(pool)
    opener = build_opener(_NoRedirect(), handler)
    reusable = False
    try:
        try:
            response = opener.open(request, timeout=HOP_TIMEOUT)
        except HTTPError as exc:
            response = exc
        with response:
            body = response.read(MAX_BODY + 1)
            if len(body) > MAX_BODY:
                raise ProviderUnavailable("TAX_KB_UPSTREAM_TOO_LARGE", "官方页面过大，已放弃读取。")
            headers = {key.lower(): value for key, value in response.headers.items()}
            # Only a complete success can leave the HTTP stream positioned
            # at the next response. Redirects and errors never share a socket.
            if handler.connection and response.code == 200:
                if response.length or not response.isclosed():
                    raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "官方响应不完整，请重试。")
                reusable = not response.will_close
            return Response(response.code, headers, body, url)
    except (URLError, OSError, ValueError, HTTPException):
        raise ProviderUnavailable("TAX_KB_UPSTREAM_UNREACHABLE", "官方站点暂时无法访问。") from None
    finally:
        handler.finish(reusable)


def https_transport(url: str, headers: dict[str, str], *, pool: TaxKbConnections | None = None) -> Response:
    """One GET hop, never following redirects itself; the provider validates every Location."""
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml", **headers})
    return _execute_https_request(request, url, pool)


def https_post_transport(url: str, headers: dict[str, str], body: bytes, *, pool: TaxKbConnections | None = None) -> Response:
    """One POST hop for znhd JSON and 12366 calendar form APIs, never following redirects."""
    request = Request(
        url,
        data=body,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json,text/plain,*/*", **headers},
        method="POST",
    )
    return _execute_https_request(request, url, pool)


# ---- HTML -> plain Markdown ------------------------------------------------------------

_DROP = {"script", "style", "noscript", "template", "iframe", "object", "embed", "svg", "math", "form", "button", "select",
         "textarea", "head", "nav", "footer"}
_BLOCK = {"p", "div", "section", "article", "main", "table", "tr", "ul", "ol", "dl", "dd", "dt", "blockquote", "pre", "center", "br"}


class _Sanitizer(HTMLParser):
    """Keep text only. Collect anchors separately for source-specific validation."""

    def __init__(self, article_class: str = "arc_cont") -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.article_parts: list[str] = []
        self._article_depth = 0
        self.article_class = article_class
        self.drop_tag: str | None = None
        self.drop_depth = 0
        self.title: list[str] = []
        self.article_title = ""
        self.in_title = False
        self.links: list[tuple[str, str]] = []
        self.article_links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._anchor: list[str] = []

    def _emit(self, chunk: str) -> None:
        self.parts.append(chunk)
        if self._article_depth > 0:
            self.article_parts.append(chunk)

    def handle_starttag(self, tag, attrs):
        attr_map = dict(attrs)
        if tag == "meta":
            if (attr_map.get("name") or "").strip().lower() == "articletitle" and not self.article_title:
                content = (attr_map.get("content") or "").strip()
                if content:
                    self.article_title = content
            return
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
        if tag == "div":
            classes = set((attr_map.get("class") or "").split())
            if self._article_depth > 0:
                self._article_depth += 1
            elif self.article_class in classes:
                # The official body container excludes site navigation and login prompts.
                self._article_depth = 1
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._emit("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self._emit("\n- ")
        elif tag in ("td", "th"):
            self._emit(" | ")
        elif tag in _BLOCK:
            self._emit("\n\n" if tag != "br" else "\n")
        elif tag == "a":
            self._href = attr_map.get("href")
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
            self._emit("\n\n")
        elif tag == "a" and self._href is not None:
            self.links.append((self._href, "".join(self._anchor).strip()))
            if self._article_depth:
                self.article_links.append(self.links[-1])
            self._href = None
        if tag == "div" and self._article_depth > 0:
            self._article_depth -= 1

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)
            return
        if self.drop_tag is not None:
            return
        if self._href is not None:
            self._anchor.append(data)
        self._emit(re.sub(r"[ \t\r\f\v\n]+", " ", data))


def _escape_markup(text: str) -> str:
    # Decoded entities such as "&lt;script&gt;" become literal "<script>" text; re-escape so no renderer reads markup.
    return text.replace("<", "&lt;").replace(">", "&gt;")


def _strip_inline_html(text: str) -> str:
    _, cleaned, _ = parse_html(text or "")
    return re.sub(r"\s+", " ", cleaned).strip()


def _format_markdown(parts: list[str]) -> str:
    lines = [re.sub(r" {2,}", " ", line).strip() for line in "".join(parts).split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def parse_html(html: str) -> tuple[str, str, list[tuple[str, str]]]:
    """Return (title, markdown, links). Markdown keeps only headings, paragraphs, list items and table cells."""
    parser = _Sanitizer()
    parser.feed(html)
    parser.close()
    raw_title = re.sub(r"\s+", " ", parser.article_title or "".join(parser.title)).strip()
    article_md = _format_markdown(parser.article_parts)
    full_md = _format_markdown(parser.parts)
    if len(article_md) >= 20:
        markdown = f"# {raw_title}\n\n{article_md}" if raw_title and not article_md.startswith("# ") else article_md
    else:
        markdown = full_md
    return _escape_markup(raw_title), _escape_markup(markdown), parser.links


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
    return _official_date("-".join(match.groups()))


def _official_date(value: object) -> str | None:
    match = re.fullmatch(r"([0-9]{4})[-/]([0-9]{1,2})[-/]([0-9]{1,2})(?:[ T][0-9:]+(?:\.[0-9]+)?)?", str(value or "").strip())
    if match:
        try:
            return date(*(int(part) for part in match.groups())).isoformat()
        except ValueError:
            pass
    return None


def _12366_effective_status(value: object) -> str:
    return {"0": "VALID", "1": "INVALID", "2": "PARTIAL"}.get(str(value), "UNKNOWN")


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

    def check_source_health(self, region_code: str = "000000") -> dict[str, dict]: ...

    def search_configured(self) -> bool: ...

    def fetch_calendar(self, month: str, region_code: str = "000000") -> dict: ...


def classify(source: OfficialSource, title: str, doc_no: str | None) -> tuple[str, str]:
    """Conservative authority: A level only for a statute host page that carries a document number.

    A false A would let an interpretation back a computable rule; a false B only costs a manual review.
    """
    if source.authority_level == "B_OFFICIAL_QA":
        return "B_OFFICIAL_QA", "FAQ"
    if doc_no and "解读" not in title and "答记者问" not in title:
        return "A_STATUTE", "REGULATION"
    return "B_INTERPRETATION", "INTERPRETATION"


def classify_znhd(field_code: str, title: str, doc_no: str | None) -> tuple[str, str]:
    """Conservative grading for unified znhd knowledge items across its 5 columns."""
    clean_field = str(field_code or "").strip()
    if clean_field == "180" and doc_no and "解读" not in title and "答记者问" not in title:
        return "A_STATUTE", "REGULATION"
    if clean_field == "181":
        return "B_OFFICIAL_QA", "FAQ"
    return "B_INTERPRETATION", "INTERPRETATION"


def _issuer(doc_no: str | None, source: OfficialSource) -> str:
    match = re.match(r"(.+?)(?:公告|令|通知)", doc_no or "")
    return match.group(1).strip() if match and "〔" not in match.group(1) else source.name


def _znhd_field_for_filters(filters: dict) -> str:
    if filters.get("category") in ZNHD_FIELDS:
        return filters["category"]
    authority = filters.get("authority_level") or ""
    source_type = filters.get("source_type") or ""
    if authority == "A_STATUTE" or source_type == "REGULATION":
        return "180"
    if authority == "B_OFFICIAL_QA" or source_type == "FAQ":
        return "181"
    if authority == "B_INTERPRETATION" or source_type == "INTERPRETATION":
        return "184"
    return ""


def resolve_province_for_region(region_code: str | None) -> ZnhdProvince | None:
    """Resolve an exact provincial/plan-city code or fall back from a 6-digit city code to its province."""
    code = str(region_code or "").strip()
    if not code or code == "000000":
        return None
    direct = ZNHD_BY_REGION.get(code)
    if direct is not None:
        return direct
    if re.fullmatch(r"\d{6}", code, re.ASCII):
        return ZNHD_BY_REGION.get(f"{code[:2]}0000")
    return None


def _znhd_province_for(region_code: str | None, fallback_region: str = "320000") -> tuple[ZnhdProvince, list[int]]:
    province = resolve_province_for_region(region_code)
    if province is not None:
        return province, [ZNHD_NATIONAL_ZSQY, province.zsqy_id]
    province = ZNHD_BY_REGION.get(fallback_region) or ZNHD_BY_REGION["320000"]
    return province, [ZNHD_NATIONAL_ZSQY]


def _extract_znhd_relations(host: str, knowledge_id: int, source_authority: str, annotations: object) -> list[dict]:
    """Map znhd getAnnotationById records into safe, normalized relations."""
    if not isinstance(annotations, list):
        return []
    rel_type = "INTERPRETS" if source_authority == "B_OFFICIAL_QA" else "CITES"
    relations: list[dict] = []
    seen_targets: set[str] = set()
    for item in annotations[:30]:
        if not isinstance(item, dict):
            continue
        target_kid = item.get("knowledgeId") or item.get("KnowledgeId")
        target_title = _escape_markup(str(item.get("question") or "").strip())
        if not target_kid and not target_title:
            continue
        target_url = None
        if target_kid is not None:
            if re.fullmatch(r"[1-9][0-9]{0,18}", str(target_kid)) and (kid_int := int(target_kid)) != knowledge_id:
                target_url = f"https://{host}:8443/znhdzsknsrd/?id={kid_int}&field=180"
        if not target_url and not target_title:
            continue
        dedup_key = target_url or target_title
        if dedup_key in seen_targets:
            continue
        seen_targets.add(dedup_key)
        note_parts: list[str] = []
        raw_content = item.get("content")
        if isinstance(raw_content, str) and raw_content.strip().startswith("{"):
            try:
                parsed_content = json.loads(raw_content)
                if isinstance(parsed_content, dict):
                    for sub in parsed_content.values():
                        if isinstance(sub, dict) and isinstance(sub.get("selectedText"), str) and sub["selectedText"].strip():
                            note_parts.append(sub["selectedText"].strip())
            except ValueError:
                pass
        if target_title and not note_parts:
            note_parts.append(target_title)
        note_text = _escape_markup("；".join(note_parts))[:900] if note_parts else None
        relations.append({
            "relation_type": rel_type,
            "to_external_key": target_url,
            "to_raw_url": target_url,
            "to_doc_no": target_title[:180] if target_title else None,
            "note": note_text,
        })
    return relations


def readable_reference(url: str) -> bool:
    """Only article routes with exact, public identifiers may be followed in-app."""
    try:
        if not url or validate_url(url) != url:
            return False
    except UrlBlocked:
        return False
    parts = urlsplit(url)
    if parts.hostname in ZNHD_HOSTS:
        return parts.path == "/znhdzsknsrd/" and bool(re.fullmatch(r"id=[1-9][0-9]{0,18}(?:&field=18[0-4])?", parts.query))
    if parts.hostname == "12366.chinatax.gov.cn":
        return parts.path == "/sscx/detail" and bool(re.fullmatch(r"code=[0-9A-Za-z_-]{1,80}&flag=[1-9][0-9]{0,2}", parts.query))
    return parts.hostname == "fgk.chinatax.gov.cn" and not parts.query and bool(
        re.fullmatch(r"/zcfgk/(?:[a-zA-Z0-9_-]+/){1,6}content\.html", parts.path)
    )


def _body_references(base: str, links: list[tuple[str, str]], relations: list[dict]) -> list[dict]:
    # The SPA rewrites /templateUrl on the current station. A bare link gives
    # no column or authority: those must come from the target's own detail.
    origin = urlsplit(base)
    seen = {item["to_raw_url"] for item in relations}
    for href, label in links[:100]:
        if len(relations) >= 30:
            break
        if not label or not href or href.startswith(("#", "//")) or "\\" in href:
            continue
        try:
            target = validate_url(urljoin(base, href))
        except (UrlBlocked, ValueError):
            continue
        parsed = urlsplit(target)
        if parsed.hostname in ZNHD_HOSTS:
            if parsed.netloc != origin.netloc or parsed.path not in ("/templateUrl", "/znhdzsknsrd/detail"):
                continue
            if not re.fullmatch(r"id=[1-9][0-9]{0,18}", parsed.query):
                continue
            target = f"https://{origin.netloc}/znhdzsknsrd/?{parsed.query}"
            if origin.query.split("&")[0] == parsed.query or target + "&field=180" in seen:
                continue
        if target != base and target not in seen and readable_reference(target):
            seen.add(target)
            relations.append({"relation_type": "CITES", "to_external_key": target, "to_raw_url": target,
                              "note": _escape_markup(label)[:250]})
    return relations


@dataclass
class OfficialWhitelistProvider:
    """Default provider: on-demand, zero-login HTTPS reads across hard-coded official sources.

    Supports:
    - Exact 36-province unified ``znhd.<slug>.chinatax.gov.cn:8443`` JSON endpoints (``znhd_enabled=True``);
    - Optional HTML search endpoints (``search_endpoints``) on allowlisted ``:443`` statute/QA hosts;
    - ``12366.chinatax.gov.cn/bsfw/calendar/getCalendarListForMonth`` tax filing calendar queries.
    """

    transport: Transport = https_transport
    post_transport: PostTransport = https_post_transport
    resolver: Resolver = default_resolver
    search_endpoints: dict[str, str] = field(default_factory=dict)
    query_guard: Callable[[str], None] = lambda _query: None
    name: str = "official_whitelist"
    max_parallel: int = 2
    fgk_enabled: bool = True
    znhd_enabled: bool = True
    default_znhd_region: str = "320000"

    def __post_init__(self) -> None:
        valid_ids = {source.source_id for source in SOURCES}
        for source_id, template in self.search_endpoints.items():
            if source_id not in valid_ids or "{q}" not in template:
                raise ValueError("search endpoint must belong to an allowlisted source and contain {q}")
            validate_url(template.replace("{q}", "x"))
        self._slots = threading.BoundedSemaphore(self.max_parallel)
        self._connections = TaxKbConnections()
        if self.transport is https_transport:
            self.transport = partial(https_transport, pool=self._connections)
        if self.post_transport is https_post_transport:
            self.post_transport = partial(https_post_transport, pool=self._connections)

    def close(self) -> None:
        self._connections.close()

    def search_configured(self) -> bool:
        return bool(self.search_endpoints or self.fgk_enabled or self.znhd_enabled)

    def _run_hop(self, url: str, sender: Callable[[], Response]) -> Response:
        if not self._slots.acquire(blocking=False):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_BUSY", "官方站点请求过于频繁，请稍后再试。")
        result: dict = {}

        # DNS resolution ignores socket timeouts; a daemon worker bounds the total wall time per hop.
        def run():
            try:
                check_public_resolution(urlsplit(url).hostname or "", self.resolver)
                resp = sender()
                if isinstance(resp, Response):
                    compressed = resp.body[:2] == b"\x1f\x8b" or "gzip" in str(
                        resp.headers.get("content-encoding", "")
                    ).lower()
                    resp.body = decompress_response_body(resp.body, resp.headers)
                    if compressed:
                        # This hop owns decoding so HTTP and injected transports share one contract.
                        resp.headers.pop("content-encoding", None)
                        resp.headers.pop("content-length", None)
                result["response"] = resp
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

    def _hop(self, url: str, headers: dict[str, str]) -> Response:
        return self._run_hop(url, lambda: self.transport(url, headers))

    def _post(self, url: str, body: bytes, *, content_type: str = "application/json") -> Response:
        current = validate_url(url)
        headers = {"Content-Type": content_type}
        response = self._run_hop(current, lambda: self.post_transport(current, headers, body))
        if response.status in (301, 302, 303, 307, 308):
            raise UrlBlocked("TAX_KB_URL_BLOCKED", "官方接口不允许重定向。")
        if response.status == 200:
            response.url = current
            return response
        if response.status in (404, 410):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_NOT_FOUND", "官方页面不存在或已下线。")
        raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", f"官方站点返回 HTTP {response.status}。")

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

    def _post_znhd_json(self, host: str, api_path: str, payload: dict) -> dict | list | None:
        url = f"https://{host}:8443/zsknsrd/api/zsknsrdsjjsService/{api_path.lstrip('/')}"
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        response = self._post(url, raw, content_type="application/json")
        try:
            parsed = json.loads(decode_body(response))
        except ValueError:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "统一税费知识库返回了无效 JSON。") from None
        envelope = parsed.get("Response") if isinstance(parsed, dict) else None
        if not isinstance(envelope, dict):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "统一税费知识库响应结构异常。")
        if envelope.get("Error"):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "统一税费知识库检索失败。")
        return envelope.get("Data")

    def fetch_catalog(self, source_id: str, region_code: str) -> list[dict]:
        self.query_guard("")
        try:
            if source_id == GUIDE_SOURCE:
                response = self._post(TAX_12366 + "/bsznBLH/getbxznMlList", b"", content_type="application/x-www-form-urlencoded")
                rows = json.loads(decode_body(response))["json"]["bxznMlList"]
            elif source_id == "chinatax_znhd" and self.znhd_enabled:
                province, _ = _znhd_province_for(region_code, "110000")
                rows = self._post_znhd_json(f"znhd.{province.slug}.chinatax.gov.cn", "knClasses/v1/queryCLassesTree", {})
            else:
                raise ProviderUnavailable("TAX_KB_ONLINE_SEARCH_UNCONFIGURED", "此来源暂无可用目录。")
            return catalog_nodes(source_id, rows)
        except (ValueError, KeyError, TypeError, RecursionError):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "官网目录结构发生变化，请稍后重试。") from None

    def _search_znhd(self, query: str, filters: dict, page: int = 1, size: int = 20) -> OfficialSearchPage:
        # The national tab and its public direct link must use the same station.
        # Keep the legacy multi-source provider's configurable fallback intact.
        dedicated = filters.get("source_id") == "chinatax_znhd"
        province, zsqy_ids = _znhd_province_for(filters.get("region_code"), "110000" if dedicated else self.default_znhd_region)
        host = f"znhd.{province.slug}.chinatax.gov.cn"
        payload: dict = {
            "Field": _znhd_field_for_filters(filters),
            "SortBy": None,
            "Order": None,
            "PageNumber": page,
            "PageSize": size,
            "StartUpdateTime": "",
            "EndUpdateTime": "",
            "Range": [1, 2, 6],
            "Ztfl": [],
            "Yxx": [],
            "Zsqy": zsqy_ids,
            "Zssx": [[], []],
            "StartFwrq": "",
            "EndFwrq": "",
            "Text": query,
        }
        if topic := filters.get("topic_id"):
            payload["Ztfl"] = [[int(topic)], []] if filters["topic_group"] == "business" else [[], [int(topic)]]
        data = self._post_znhd_json(host, "search/v1/listKnowledge", payload)
        if not isinstance(data, dict) or not isinstance(rows := data.get("List"), list):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "统一税费知识库未返回可识别的列表。")
        total = _page_total(data, page, size, len(rows), znhd=True)
        results: list[dict] = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            kid = str(item.get("id") or "")
            if not re.fullmatch(r"[1-9][0-9]{0,18}", kid):
                continue
            title_raw = str(item.get("question") or "").strip()
            if not title_raw:
                continue
            title = _escape_markup(title_raw)[:500]
            field_code = str(item.get("field") or "").strip()
            if topic and (not isinstance(item.get("ztfl"), list) or int(topic) not in item["ztfl"]):
                raise ProviderUnavailable("TAX_KB_PAGE_MISMATCH", "官网返回的主题与所选目录不符。")
            if field_code not in ZNHD_FIELDS or filters.get("category") not in (None, field_code):
                continue
            raw_fwzh = str(item.get("fwzh") or "").strip()
            doc_no = extract_doc_no(raw_fwzh) if field_code == "180" else None
            authority, source_type = classify_znhd(field_code, title_raw, doc_no)
            target = validate_url(f"https://{host}:8443/znhdzsknsrd/?id={kid}&field={field_code}")
            regions = item.get("zsqy")
            region_code = "000000" if regions == [ZNHD_NATIONAL_ZSQY] else province.region_code
            station = f"国家税务总局{province.label}税务局 / 统一税费知识库"
            issuer = _issuer(doc_no, SOURCE_BY_HOST["znhd.jiangsu.chinatax.gov.cn"]) if doc_no else None
            validity = _page_number(item.get("yxx")) if field_code == "180" else None
            results.append({
                "external_key": target,
                "raw_url": target,
                "title": title,
                "doc_no": doc_no,
                "authority_level": authority,
                "source_type": source_type,
                "source_id": "chinatax_znhd",
                "issuer": issuer if issuer and "统一税费知识库" not in issuer else station,
                "publish_date": _official_date(item.get("fwrq")) if field_code == "180" else None,
                # The site calls 964 已修改. That alone doesn't establish partial validity.
                "effective_status": {963: "VALID", 965: "INVALID", 966: "INVALID"}.get(validity or 0, "UNKNOWN"),
                "validity_label": {963: "全文有效", 964: "已修改", 965: "全文失效", 966: "全文废止"}.get(validity or 0),
                "region_code": region_code,
                "metadata_version": 2,
            })
        return OfficialSearchPage(results, total, len(rows))

    def _search_fgk(self, query: str, filters: dict) -> list[dict]:
        """Query the official fgk.chinatax.gov.cn statute index via allowlisted www.chinatax.gov.cn/search5/search/s."""
        if filters.get("authority_level") == "B_OFFICIAL_QA" or filters.get("source_type") == "FAQ":
            return []
        params = urlencode({
            "siteCode": "bm29000002",
            "searchWord": query,
            "column": "政策法规",
            "pageSize": "10",
            "pageNum": "0",
            "orderBy": "5",
            "wordPlace": "0",
        })
        response = self._get(f"https://www.chinatax.gov.cn/search5/search/s?{params}")
        try:
            payload = json.loads(decode_body(response))
        except ValueError:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "总局政策法规库返回了无效 JSON。") from None
        block = payload.get("searchResultAll") if isinstance(payload, dict) else None
        rows = block.get("searchTotal") if isinstance(block, dict) else None
        if not isinstance(rows, list):
            return []
        fgk_source = SOURCE_BY_HOST["fgk.chinatax.gov.cn"]
        results: list[dict] = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            raw_url = str(item.get("url") or "").strip()
            if not raw_url:
                continue
            # search5 emits http://fgk.chinatax.gov.cn/... for allowlisted statute pages; upgrade only exact allowlisted hosts.
            parsed = urlsplit(raw_url)
            raw_host = (parsed.hostname or "").rstrip(".").lower()
            if parsed.scheme.lower() == "http" and raw_host in ("fgk.chinatax.gov.cn", "www.chinatax.gov.cn"):
                raw_url = "https://" + raw_url[7:]
            try:
                target = validate_url(raw_url)
            except UrlBlocked:
                continue
            target_host = (urlsplit(target).hostname or "").rstrip(".").lower()
            column = str(item.get("column") or "").strip()
            if target_host != "fgk.chinatax.gov.cn" and column != "政策法规":
                continue
            title_plain = _strip_inline_html(str(item.get("title") or ""))
            if not title_plain:
                continue
            snippet_plain = _strip_inline_html(str(item.get("content") or ""))
            doc_no = extract_doc_no(f"{title_plain} {snippet_plain}")
            authority, source_type = classify(fgk_source, title_plain, doc_no)
            raw_pub = str(item.get("cwrq") or item.get("pubDate") or "")
            pub_match = re.match(r"(\d{4}-\d{2}-\d{2})", raw_pub)
            publish_date = pub_match.group(1) if pub_match else None
            raw_issuer = re.sub(r"\s*,\s*", " ", str(item.get("pubName") or "").strip())
            issuer = _escape_markup(raw_issuer)[:120] if raw_issuer else _issuer(doc_no, fgk_source)
            results.append({
                "external_key": target,
                "raw_url": target,
                "title": title_plain[:500],
                "doc_no": doc_no,
                "authority_level": authority,
                "source_type": source_type,
                "source_id": "chinatax_fgk",
                "issuer": issuer,
                "publish_date": publish_date,
                "region_code": "000000",
            })
        return results

    def _search_12366(self, query: str, filters: dict, page: int, size: int) -> OfficialSearchPage:
        source_id = filters["source_id"]
        guide = source_id == "chinatax_12366_guide"
        if guide:
            path = "/bsznBLH/getbsznList"
            form = {"bt": query, "pageIndex": str(page), "pageSize": str(size)}
            if filters.get("topic_id"):
                form["mlbh"] = filters["topic_id"]
        else:
            path = "/sscx/search"
            # Mixed rows display two different date fields. Preserve official
            # page membership and let the service reorder the selected page.
            form = {"keywords": base64.b64encode(query.encode()).decode("ascii"), "page": str(page), "pageSize": str(size),
                    "zltype": "", "zlflag": "", "sortField": "", "order": ""}
        response = self._post(TAX_12366 + path, urlencode(form).encode(), content_type="application/x-www-form-urlencoded")
        try:
            payload = json.loads(decode_body(response))
            if guide:
                payload = payload["json"]["searchResultVO"]
            rows = payload["pageContent"]
        except (KeyError, TypeError, ValueError):
            rows = None
        if not isinstance(rows, list):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "12366 返回了无法识别的检索结果。")
        total = _page_total(payload, page, size, len(rows), znhd=False)
        items = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            if guide:
                if form.get("mlbh") and not guide_matches(row, form["mlbh"], filters.get("topic_label", "")):
                    raise ProviderUnavailable("TAX_KB_PAGE_MISMATCH", "官网返回的办税指南目录不符。")
                key, title, published = row.get("BH"), row.get("BT"), row.get("FBSJ")
                flag = ""
            else:
                key, title = row.get("ZLCODE"), row.get("ZLTITLE")
                flag = str(row.get("ZLFLAG") or "")
                # The official search script displays promulgation dates for statutes and release dates elsewhere.
                published = row.get("ZLBFRQ") if flag == "1" else row.get("ZLFBRQ")
            identifier = str(key or "")
            title = _strip_inline_html(str(title or ""))
            if not title or not re.fullmatch(r"[0-9a-zA-Z_-]{1,80}", identifier):
                continue
            if not guide and not re.fullmatch(r"[1-9][0-9]{0,2}", flag):
                continue
            params = {"bh": identifier} if guide else {"code": identifier, "flag": flag}
            url = validate_url(f"{TAX_12366}{TAX_12366_DETAIL_PATHS[source_id]}?{urlencode(params)}")
            # As in the article reader, an answer can quote a different
            # document's number. Only statute records have their own number.
            doc_no = extract_doc_no(str(row.get("ZLWH") or "")) if not guide and flag == "1" else None
            official_text = doc_no and not any(label in title for label in ("解读", "答记者问"))
            items.append({
                "external_key": url, "raw_url": url, "title": title[:500], "doc_no": doc_no,
                "authority_level": "A_STATUTE" if official_text else "B_INTERPRETATION",
                "source_type": "REGULATION" if official_text else "INTERPRETATION",
                "source_id": source_id, "publish_date": _official_date(published), "region_code": "000000",
                "region_label": _strip_inline_html(row["ZLDQMC"])[:300] if isinstance(row.get("ZLDQMC"), str) else None,
                "effective_status": _12366_effective_status(row.get("ZLSFYX")) if flag != "5" and not guide else "UNKNOWN",
            })
        return OfficialSearchPage(items, total, len(rows))

    def search_page(self, query: str, filters: dict, page: int, page_size: int) -> OfficialSearchPage:
        self.query_guard(query)
        if filters.get("source_id") in TAX_12366_DETAIL_PATHS:
            return self._search_12366(query, filters, page, page_size)
        if filters.get("source_id") == "chinatax_znhd" and self.znhd_enabled:
            return self._search_znhd(query, filters, page, page_size)
        raise ProviderUnavailable("TAX_KB_ONLINE_SEARCH_UNCONFIGURED", "该知识库检索尚未启用。")

    def search(self, query: str, filters: dict) -> list[dict]:
        if filters.get("source_id"):
            return self.search_page(query, filters, 1, 20).items
        self.query_guard(query)
        if not self.search_configured():
            raise ProviderUnavailable("TAX_KB_ONLINE_SEARCH_UNCONFIGURED", "尚未配置已核验的官方在线检索入口。")
        results, attempts, failures = [], 0, 0
        for source_id, template in self.search_endpoints.items():
            attempts += 1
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
                source = source_for_host(urlsplit(target).hostname or "")
                if source is None:
                    continue
                doc_no = extract_doc_no(text)
                authority, source_type = classify(source, text, doc_no)
                results.append({"external_key": target, "raw_url": target, "title": _escape_markup(text)[:500],
                                "doc_no": doc_no, "authority_level": authority, "source_type": source_type, "source_id": source_id})
        lookups: list[Callable[[], list[dict]]] = []
        if self.fgk_enabled and filters.get("authority_level") != "B_OFFICIAL_QA" and filters.get("source_type") != "FAQ":
            lookups.append(lambda: self._search_fgk(query, filters))
        if self.znhd_enabled:
            lookups.append(lambda: self._search_znhd(query, filters).items)

        def read(lookup: Callable[[], list[dict]]) -> list[dict] | None:
            try:
                return lookup()
            except (ProviderUnavailable, UrlBlocked):
                return None

        # These are the same two first pages the combined view requested.
        # Collect in source order so response timing cannot change deduplication.
        if len(lookups) == 2 and self.max_parallel >= 2:
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix="tax-search") as executor:
                batches = list(executor.map(read, lookups))
        else:
            batches = [read(lookup) for lookup in lookups]
        for batch in batches:
            attempts += 1
            if batch is None:
                failures += 1
            else:
                results.extend(batch)
        if attempts and failures == attempts:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_UNREACHABLE", "所有官方检索入口均不可达。")
        seen, unique = set(), []
        for item in results:
            if item["external_key"] not in seen:
                seen.add(item["external_key"])
                unique.append(item)
        return unique

    def _fetch_znhd_document(self, canonical_url: str) -> dict:
        parts = urlsplit(canonical_url)
        host = (parts.hostname or "").rstrip(".").lower()
        province = ZNHD_BY_HOST.get(host)
        query_params = parse_qs(parts.query)
        try:
            kid = int((query_params.get("id") or ["0"])[0])
        except ValueError:
            kid = 0
        if kid <= 0:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_NOT_FOUND", "知识库文档编号无效。")
        data = self._post_znhd_json(host, "knKnowledge/v1/getAnswerAndQuestionByDomainId", {"KnowledgeId": kid})
        if not isinstance(data, dict) or not data.get("knowledgeVO"):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_NOT_FOUND", "知识库文档不存在或已下线。")

        kvo = data["knowledgeVO"]
        # Never attach a different upstream article to the user's selection.
        if not isinstance(kvo, dict) or str(kvo.get("Id")) != str(kid):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "统一知识库返回的文档编号与所选条目不符。")
        q_list = data.get("questionList") or []
        a_list = data.get("answerList") or []
        sup_list = data.get("localSupplementList") or []
        if not all(isinstance(items, list) for items in (q_list, a_list, sup_list)):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "统一知识库正文结构异常。")
        raw_title = ""
        if q_list and isinstance(q_list[0], dict):
            raw_title = str(q_list[0].get("Question") or q_list[0].get("question") or "").strip()
        if not raw_title:
            raw_title = str(kvo.get("Description") or "").strip() or f"税费知识库条目 {kid}"

        md_parts: list[str] = []
        anchors = []
        for entry in [*a_list, *sup_list]:
            if not isinstance(entry, dict):
                continue
            html_piece = str(entry.get("Answer") or entry.get("Content") or "").strip()
            if not html_piece:
                continue
            if entry.get("KnowledgeId") is not None and str(entry["KnowledgeId"]) != str(kid):
                raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "统一知识库返回的答案编号不符。")
            _t, cleaned_md, links = parse_html(html_piece)
            anchors.extend(links)
            if cleaned_md:
                md_parts.append(cleaned_md)
        markdown = "\n\n".join(md_parts).strip()
        if not markdown:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "统一知识库未返回可阅读的正文，请到官网核对。")

        open_fields = [part for part in str(kvo.get("OpenToField") or "").split(",") if part]
        field_hint = (query_params.get("field") or [""])[0] or (open_fields[0] if open_fields else "181")
        if open_fields and field_hint not in open_fields:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "统一知识库返回的栏目与所选条目不符。")
        # A lead-in annotation or a guide can cite another law. Without list
        # metadata only a standalone document-number heading identifies this act.
        first_line = markdown.splitlines()[0].strip()
        doc_no = extract_doc_no(first_line) if field_hint == "180" and DOC_NO_PATTERN.fullmatch(first_line) else None
        authority, source_type = classify_znhd(field_hint, raw_title, doc_no)
        source = SOURCE_BY_HOST["znhd.jiangsu.chinatax.gov.cn"]
        issuer = _issuer(doc_no, source) if authority == "A_STATUTE" else (
            f"国家税务总局{province.label}税务局 / 统一税费知识库" if province else source.name
        )
        # The SPA shows an update time here. Its article's promulgation date
        # is supplied only by a matched policy search row (fwrq).

        relations: list[dict] = []
        try:
            anno_data = self._post_znhd_json(host, "knKnowledge/v1/getAnnotationById", {"KnowledgeId": kid})
            relations = _extract_znhd_relations(host, kid, authority, anno_data)
        except (ProviderUnavailable, UrlBlocked):
            relations = []

        return {
            "external_key": canonical_url,
            "raw_url": canonical_url,
            "title": _escape_markup(raw_title)[:500],
            "content_md": guide_markdown(markdown) if field_hint == "184" else markdown,
            "authority_level": authority,
            "source_type": source_type,
            "doc_no": doc_no,
            "doc_no_norm": normalize_doc_no(doc_no) if doc_no else None,
            "issuer": issuer,
            "publish_date": None,
            "region_code": province.region_code if province and authority != "A_STATUTE" else "000000",
            # Effective dates/status are never inferred from prose without a structured contract.
            "effective_status": "UNKNOWN",
            "etag": None,
            "relations": _body_references(canonical_url, anchors, relations),
            "attachments": attachments(data.get("materialList")),
            "source_id": "chinatax_znhd",
        }

    def _fetch_12366_law(self, canonical: str) -> dict:
        # /sscx/detail is a browser shell. Send only the official code to the
        # public article endpoint and verify both identifiers before caching.
        match = re.fullmatch(r"code=([0-9a-zA-Z_-]{1,80})&flag=([0-9]{1,3})", urlsplit(canonical).query)
        if not match:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_UNSUPPORTED", "该税法查询条目需在官网查看。")
        response = self._post(TAX_12366 + "/sscx/toDetail", urlencode({"code": match[1], "gjz": "", "ip": ""}).encode(),
                              content_type="application/x-www-form-urlencoded")
        try:
            bean = json.loads(decode_body(response))["bean"]
        except (KeyError, TypeError, ValueError):
            bean = None
        if (not isinstance(bean, dict) or bean.get("ZLCODE") != match[1] or str(bean.get("ZLFLAG")) != match[2]
                or not isinstance(bean.get("ZLTITLE"), str) or not isinstance(bean.get("ZLCLJNR"), str)):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "12366 返回的文档与所选条目不符。")
        title = _strip_inline_html(bean["ZLTITLE"])
        parser = _Sanitizer()
        parser.feed(bean["ZLCLJNR"])
        parser.close()
        markdown = _escape_markup(_format_markdown(parser.parts))
        if not title or not markdown:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "12366 未返回可验证的标题和正文。")
        if match[2] == "5":
            # The browser renders an interactive form. Only keep the text of
            # a matching table, never the iframe or its download action.
            heading = re.split(r"[（(]", title, maxsplit=1)[0]
            if (not str(bean.get("ZLTYPEMC") or "").startswith("表证单书") or not heading
                    or not re.search(r"<table\b", bean["ZLCLJNR"], re.I)
                    or re.sub(r"\s+", "", heading) not in re.sub(r"\s+", "", markdown)):
                raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "12366 表证单书与所选资料不符。")
        doc_no = extract_doc_no(str(bean.get("ZLWH") or "")) if match[2] == "1" else None
        statute = doc_no and not any(label in title for label in ("解读", "答记者问"))
        raw_issuer = _strip_inline_html(bean["ZLFWDW"]) if isinstance(bean.get("ZLFWDW"), str) else ""
        status = _12366_effective_status(bean.get("ZLSFYX")) if match[2] != "5" else "UNKNOWN"
        reason = bean.get("ZLWXYY")
        area = bean.get("ZLDQMC")
        return {
            "external_key": canonical, "raw_url": canonical, "title": title[:500], "content_md": markdown,
            "authority_level": "A_STATUTE" if statute else "B_INTERPRETATION",
            "source_type": "REGULATION" if statute else "INTERPRETATION", "doc_no": doc_no,
            "doc_no_norm": normalize_doc_no(doc_no) if doc_no else None,
            "issuer": _escape_markup(raw_issuer)[:120] if raw_issuer else _issuer(doc_no, SOURCE_BY_HOST["12366.chinatax.gov.cn"]),
            "publish_date": _official_date(bean.get("ZLBFRQ") if match[2] == "1" else bean.get("ZLFBRQ")),
            "effective_from": _official_date(bean.get("ZLSXRQ")),
            "effective_status": status,
            "validity_note": _strip_inline_html(reason)[:1000] if status in ("INVALID", "PARTIAL") and isinstance(reason, str) else None,
            "region_label": _strip_inline_html(area)[:300] if isinstance(area, str) else None,
            "etag": None, "relations": _body_references(canonical, parser.links, []), "source_id": "chinatax_12366_law",
        }

    def law_attachments(self, canonical: str) -> list[dict]:
        match = re.fullmatch(r"code=([0-9a-zA-Z_-]{1,80})&flag=[1-9][0-9]{0,2}", urlsplit(canonical).query)
        if not match or not readable_reference(canonical):
            return []
        response = self._post(TAX_12366 + "/sscx/toFjList", urlencode({"code": match[1]}).encode(),
                              content_type="application/x-www-form-urlencoded")
        try:
            data = json.loads(decode_body(response))
        except ValueError:
            data = None
        if isinstance(data, dict):
            if str(data.get("fj_list_flag")) == "0":
                return []
            if str(data.get("fj_list_flag")) == "1" and isinstance(data.get("fj_list"), list):
                return attachments(data["fj_list"], code=match[1])
        raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "附件清单暂不可用。")

    def fetch_document(self, url: str, etag: str | None = None) -> dict:
        canonical = validate_url(url)
        parts = urlsplit(canonical)
        host = parts.hostname or ""
        if host in ZNHD_HOSTS:
            return self._fetch_znhd_document(canonical)
        if host == "12366.chinatax.gov.cn" and parts.path == TAX_12366_DETAIL_PATHS["chinatax_12366_law"]:
            return self._fetch_12366_law(canonical)
        response = self._get(canonical, etag)
        content_type = response.headers.get("content-type", "text/html").split(";")[0].strip().lower()
        if content_type not in ("text/html", "application/xhtml+xml", "text/plain"):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_UNSUPPORTED", "官方页面类型暂不支持解析。")
        html = decode_body(response)
        source_id = next((key for key, path in TAX_12366_DETAIL_PATHS.items() if path == parts.path), None)
        if host == "12366.chinatax.gov.cn" and source_id:
            if response.url != canonical:
                raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "12366 已更改该文档的访问入口。")
            parser = _Sanitizer(article_class="articlecon")
            parser.feed(html)
            parser.close()
            markdown = _escape_markup(_format_markdown(parser.article_parts))
            if not markdown:
                raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "12366 未返回可验证的正文。")
            header = _Sanitizer(article_class="articletitle")
            header.feed(html)
            header.close()
            guide_header = _format_markdown(header.article_parts)
            title_match = re.search(r"^#\s+([^\n]+)", guide_header, re.M)
            clean_title = _escape_markup(title_match[1].strip()) if title_match else ""
            if not clean_title:
                raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "12366 未返回可验证的标题。")
            return {
                "external_key": canonical, "raw_url": canonical, "title": clean_title[:500], "content_md": guide_markdown(markdown),
                "authority_level": "B_INTERPRETATION", "source_type": "INTERPRETATION", "doc_no": None,
                "doc_no_norm": None, "issuer": SOURCE_BY_HOST[host].name,
                "publish_date": extract_publish_date(guide_header), "effective_status": "UNKNOWN",
                "etag": response.headers.get("etag"), "relations": _body_references(canonical, parser.article_links, []),
                "source_id": source_id,
            }
        title, markdown, _links = parse_html(html)
        heading = re.search(r"^# (.+)$", markdown, re.M)
        title = (heading.group(1).strip() if heading else title) or "未命名官方页面"
        source = source_for_host(urlsplit(response.url).hostname or "") or SOURCE_BY_HOST["fgk.chinatax.gov.cn"]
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

    def fetch_calendar(self, month: str, region_code: str = "000000") -> dict:
        """Query 12366 zero-login monthly tax filing calendar. Empty lists stay honestly unannounced."""
        if not re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", str(month or "")):
            raise ValueError("month 必须是 YYYY-MM")
        ssjg = ""
        resolved_region = "000000"
        resolved_label = "全国"
        if region_code and region_code != "000000":
            province = resolve_province_for_region(region_code)
            if province is None:
                raise ValueError("region_code 必须是 000000 或已登记的 36 个省级代码")
            ssjg = province.ssjg_code
            resolved_region = province.region_code
            resolved_label = province.label
        form = urlencode({"ssjg": ssjg, "bssj": month}).encode("utf-8")
        response = self._post(
            "https://12366.chinatax.gov.cn/bsfw/calendar/getCalendarListForMonth",
            form,
            content_type="application/x-www-form-urlencoded",
        )
        try:
            payload = json.loads(decode_body(response))
        except ValueError:
            raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "12366 办税日历返回了无效 JSON。") from None
        raw_list = ((payload.get("json") or {}).get("list") if isinstance(payload, dict) else None) or []
        if not isinstance(raw_list, list):
            raw_list = []
        items = []
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            items.append({
                "calendar_id": str(entry.get("rlid") or ""),
                "tax_item": _escape_markup(str(entry.get("bssz") or "").strip()),
                "start_date": str(entry.get("bskssj") or "")[:10] or None,
                "end_date": str(entry.get("bsjssj") or "")[:10] or None,
                "authority_code": str(entry.get("ssjg") or ""),
                "authority_name": _escape_markup(str(entry.get("ssjgmc") or "").strip()),
                "note": _escape_markup(str(entry.get("bz") or "").strip()),
            })
        # Surface deadlines ending in the requested month before multi-year standing notices.
        items.sort(
            key=lambda row: (
                0 if (row.get("end_date") or "").startswith(month) else 1,
                row.get("end_date") or "9999-99-99",
                row.get("start_date") or "9999-99-99",
                row.get("tax_item") or "",
            )
        )
        status = "available" if items else "unannounced"
        notice = "" if items else f"{month} 官方办税日历暂未公布或为空，请以主管税务机关当期通知为准（不可视作无需申报）。"
        return {
            "month": month,
            "region_code": resolved_region,
            "region_label": resolved_label,
            "status": status,
            "notice": notice,
            "items": items,
            "source_url": "https://12366.chinatax.gov.cn/bsfw/calendar/main",
        }

    def check_source_health(self, region_code: str = "000000") -> dict[str, dict]:
        report = {}
        self.query_guard("")
        province, _ = _znhd_province_for(region_code, "110000")
        for source in sorted(SOURCES, key=lambda item: item.source_id != "chinatax_znhd"):
            authority_host = f"{source.host}:{source.port}" if source.port != 443 else source.host
            probe_url = f"https://{authority_host}{source.probe_path}"
            try:
                if source.source_id == "chinatax_znhd":
                    # A 200 SPA shell does not establish availability of data.
                    groups = self._post_znhd_json(f"znhd.{province.slug}.chinatax.gov.cn", "knClasses/v1/getAllGroupList", {})
                    children = groups[0].get("children") if isinstance(groups, list) and groups and isinstance(groups[0], dict) else None
                    if not isinstance(children, list) or province.zsqy_id not in {
                        _page_number(node.get("value")) for node in children if isinstance(node, dict)
                    }:
                        raise ProviderUnavailable("TAX_KB_UPSTREAM_ERROR", "公开节点未返回对应的地区。")
                else:
                    self._get(probe_url)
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

    def fetch_calendar(self, month: str, region_code: str = "000000") -> dict:
        raise ProviderUnavailable("TAX_KB_REMOTE_INDEX_UNCONFIGURED", "未配置远端索引。")

    def check_source_health(self, region_code: str = "000000") -> dict[str, dict]:
        return {}
