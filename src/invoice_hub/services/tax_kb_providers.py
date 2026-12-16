"""Pluggable online providers for the public tax knowledge base (TAX-01 K1).

Network I/O happens only for an explicit user search/open/probe. Every hop is checked
against a hard-coded official host allowlist and public-address resolution before any
connection, and outbound query text passes the no-PII guard first.
"""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import ssl
import threading
import unicodedata
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

import certifi

MAX_BODY = 2 * 1024 * 1024
MAX_REDIRECTS = 5
HOP_TIMEOUT = 8
USER_AGENT = "InvoiceHub-TaxKB/1"
ZNHD_NATIONAL_ZSQY = 12703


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
    if parts.scheme != "https" or parts.username or parts.password:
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
    return sorted({info[4][0] for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)})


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


def _execute_https_request(request: Request, url: str) -> Response:
    opener = build_opener(_NoRedirect(), HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())))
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
        headers = {key.lower(): value for key, value in response.headers.items()}
        return Response(response.code, headers, decompress_response_body(body, headers), url)


def https_transport(url: str, headers: dict[str, str]) -> Response:
    """One GET hop, never following redirects itself; the provider validates every Location."""
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml", **headers})
    return _execute_https_request(request, url)


def https_post_transport(url: str, headers: dict[str, str], body: bytes) -> Response:
    """One POST hop for znhd JSON and 12366 calendar form APIs, never following redirects."""
    request = Request(
        url,
        data=body,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json,text/plain,*/*", **headers},
        method="POST",
    )
    return _execute_https_request(request, url)


# ---- HTML -> plain Markdown ------------------------------------------------------------

_DROP = {"script", "style", "noscript", "template", "iframe", "object", "embed", "svg", "math", "form", "button", "select",
         "textarea", "head", "nav", "footer"}
_BLOCK = {"p", "div", "section", "article", "main", "table", "tr", "ul", "ol", "dl", "dd", "dt", "blockquote", "pre", "center", "br"}


class _Sanitizer(HTMLParser):
    """Keep text only. Tags, attributes and URLs are discarded, so no handler or script survives."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.article_parts: list[str] = []
        self._article_depth = 0
        self.drop_tag: str | None = None
        self.drop_depth = 0
        self.title: list[str] = []
        self.article_title = ""
        self.in_title = False
        self.links: list[tuple[str, str]] = []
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
            elif "arc_cont" in classes:
                # Official fgk.chinatax.gov.cn pages wrap the statutory body inside .arc_cont;
                # capturing it strips site header/login/share chrome cleanly while keeping fallback intact.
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
            try:
                kid_int = int(target_kid)
            except (TypeError, ValueError):
                kid_int = 0
            if kid_int > 0 and kid_int != knowledge_id:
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
                    resp.body = decompress_response_body(resp.body, resp.headers)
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

    def _search_znhd(self, query: str, filters: dict) -> list[dict]:
        province, zsqy_ids = _znhd_province_for(filters.get("region_code"), self.default_znhd_region)
        host = f"znhd.{province.slug}.chinatax.gov.cn"
        payload = {
            "Field": _znhd_field_for_filters(filters),
            "SortBy": None,
            "Order": None,
            "PageNumber": 1,
            "PageSize": 20,
            "StartUpdateTime": "",
            "EndUpdateTime": "",
            "Range": [1, 2, 6],
            "Ztfl": [],
            "Yxx": [],
            "Zsqy": zsqy_ids,
            "Zssx": [],
            "StartFwrq": "",
            "EndFwrq": "",
            "Text": query,
        }
        data = self._post_znhd_json(host, "search/v1/listKnowledge", payload)
        rows = data.get("List") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            return []
        results: list[dict] = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            try:
                kid = int(item.get("id"))
            except (TypeError, ValueError):
                continue
            if kid <= 0:
                continue
            title_raw = str(item.get("question") or "").strip()
            if not title_raw:
                continue
            title = _escape_markup(title_raw)[:500]
            field_code = str(item.get("field") or "").strip() or "181"
            raw_fwzh = str(item.get("fwzh") or "").strip()
            doc_no = extract_doc_no(raw_fwzh) or (raw_fwzh[:180] if raw_fwzh else extract_doc_no(title_raw))
            authority, source_type = classify_znhd(field_code, title_raw, doc_no)
            target = validate_url(f"https://{host}:8443/znhdzsknsrd/?id={kid}&field={field_code}")
            results.append({
                "external_key": target,
                "raw_url": target,
                "title": title,
                "doc_no": doc_no,
                "authority_level": authority,
                "source_type": source_type,
                "source_id": "chinatax_znhd",
                "issuer": f"国家税务总局{province.label}税务局 / 统一税费知识库" if authority != "A_STATUTE" else _issuer(doc_no, SOURCE_BY_HOST["znhd.jiangsu.chinatax.gov.cn"]),
                "publish_date": None,
                "region_code": province.region_code if authority != "A_STATUTE" else "000000",
            })
        return results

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

    def search(self, query: str, filters: dict) -> list[dict]:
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
        if self.fgk_enabled and filters.get("authority_level") != "B_OFFICIAL_QA" and filters.get("source_type") != "FAQ":
            attempts += 1
            try:
                results.extend(self._search_fgk(query, filters))
            except (ProviderUnavailable, UrlBlocked):
                failures += 1
        if self.znhd_enabled:
            attempts += 1
            try:
                results.extend(self._search_znhd(query, filters))
            except (ProviderUnavailable, UrlBlocked):
                failures += 1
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

        kvo = data.get("knowledgeVO") or {}
        q_list = data.get("questionList") or []
        a_list = data.get("answerList") or []
        sup_list = data.get("localSupplementList") or []
        raw_title = ""
        if q_list and isinstance(q_list[0], dict):
            raw_title = str(q_list[0].get("Question") or q_list[0].get("question") or "").strip()
        if not raw_title:
            raw_title = str(kvo.get("Description") or "").strip() or f"税费知识库条目 {kid}"

        md_parts: list[str] = []
        for entry in [*a_list, *sup_list]:
            if not isinstance(entry, dict):
                continue
            html_piece = str(entry.get("Answer") or entry.get("Content") or "").strip()
            if not html_piece:
                continue
            _t, cleaned_md, _links = parse_html(html_piece)
            if cleaned_md:
                md_parts.append(cleaned_md)
        markdown = "\n\n".join(md_parts).strip() or _escape_markup(raw_title)

        open_fields = [part for part in str(kvo.get("OpenToField") or "").split(",") if part]
        field_hint = (query_params.get("field") or [""])[0] or (open_fields[0] if open_fields else "181")
        doc_no = extract_doc_no(raw_title + "\n" + markdown[:2000])
        authority, source_type = classify_znhd(field_hint, raw_title, doc_no)
        source = SOURCE_BY_HOST["znhd.jiangsu.chinatax.gov.cn"]
        issuer = _issuer(doc_no, source) if authority == "A_STATUTE" else (
            f"国家税务总局{province.label}税务局 / 统一税费知识库" if province else source.name
        )
        publish_date = extract_publish_date(markdown)
        if publish_date is None:
            for key in ("DispatchTime", "CreateTime", "UpdateTime"):
                stamp = str(kvo.get(key) or "")
                m = re.match(r"(\d{4}-\d{2}-\d{2})", stamp)
                if m:
                    publish_date = m.group(1)
                    break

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
            "content_md": markdown,
            "authority_level": authority,
            "source_type": source_type,
            "doc_no": doc_no,
            "doc_no_norm": normalize_doc_no(doc_no) if doc_no else None,
            "issuer": issuer,
            "publish_date": publish_date,
            "region_code": province.region_code if province and authority != "A_STATUTE" else "000000",
            # Effective dates/status are never inferred from prose without a structured contract.
            "effective_status": "UNKNOWN",
            "etag": None,
            "relations": relations,
            "source_id": "chinatax_znhd",
        }

    def fetch_document(self, url: str, etag: str | None = None) -> dict:
        canonical = validate_url(url)
        host = (urlsplit(canonical).hostname or "").rstrip(".").lower()
        if host in ZNHD_HOSTS:
            return self._fetch_znhd_document(canonical)
        response = self._get(canonical, etag)
        content_type = response.headers.get("content-type", "text/html").split(";")[0].strip().lower()
        if content_type not in ("text/html", "application/xhtml+xml", "text/plain"):
            raise ProviderUnavailable("TAX_KB_UPSTREAM_UNSUPPORTED", "官方页面类型暂不支持解析。")
        title, markdown, _links = parse_html(decode_body(response))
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

    def check_source_health(self) -> dict[str, dict]:
        report = {}
        for source in SOURCES:
            authority_host = f"{source.host}:{source.port}" if source.port != 443 else source.host
            probe_url = f"https://{authority_host}{source.probe_path}"
            try:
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

    def check_source_health(self) -> dict[str, dict]:
        return {}
