from concurrent.futures import ThreadPoolExecutor
import base64
import json
import os
import re
import threading
import time
import urllib.parse
import zlib

from java import cast, dynamic_proxy, jclass, jint, jlong
from java.lang import Boolean as JBoolean, Integer as JInteger, Long as JLong, Runnable, String as JString
from java.util import ArrayList, Locale

from org.telegram.messenger import (
    AndroidUtilities,
    ApplicationLoader,
    LocaleController,
    MessagesController,
    NotificationCenter,
    UserConfig,
)
from org.telegram.messenger.browser import Browser
from org.telegram.tgnet import ConnectionsManager, RequestDelegate, TLRPC
from org.telegram.ui import LaunchActivity

from android.graphics import Color
from android_utils import log, run_on_ui_thread, OnClickListener
from base_plugin import BasePlugin, MethodHook, MenuItemData, MenuItemType
from client_utils import get_last_fragment, send_document, send_request, RequestCallback
from ui.alert import AlertDialogBuilder
from ui.bulletin import BulletinHelper
from ui.settings import Divider, Header, Input, Selector, Switch, Text, Custom

__id__ = "proxy_manager"
__name__ = "Proxy Manager"
__description__ = "Поиск и проверка рабочих MTProto, WebProxy и SOCKS5 прокси из каналов Telegram."
__author__ = "@itNotMax - @MaxExteraPlugins"
__version__ = "1.1.17"

def _tl_new_compat(*names):
    for _n in names:
        try:
            _c = jclass(_n)
            if _c is not None:
                return _c()
        except Exception:
            pass
    return None

__icon__ = "MaxExteraPluginsStickers/35"
__min_version__ = "13.1.1"

ENTRY_CLASS = "com.exteraplugins.proxy_manager.Main"
DEX_BEGIN = "__DEX_BEGIN__"
DEX_END = "__DEX_END__"


# ------------------------------------------------------------------
# Material Design 3 (M3 / Material You) Semantic Color Tokens & Helpers
# Supports Android 12+ Dynamic Color with tonal M3 Light/Dark fallback
# ------------------------------------------------------------------

def _m3_i32(val):
    v = int(val) & 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def _m3_with_alpha(color_int, alpha_byte):
    return _m3_i32(((int(alpha_byte) & 0xFF) << 24) | (int(color_int) & 0x00FFFFFF))


def _m3_blend(c1, c2, ratio):
    c1 = int(c1) & 0xFFFFFFFF
    c2 = int(c2) & 0xFFFFFFFF
    inv = 1.0 - float(ratio)
    r1, g1, b1 = (c1 >> 16) & 0xFF, (c1 >> 8) & 0xFF, c1 & 0xFF
    r2, g2, b2 = (c2 >> 16) & 0xFF, (c2 >> 8) & 0xFF, c2 & 0xFF
    r = max(0, min(255, int(r1 * inv + r2 * ratio)))
    g = max(0, min(255, int(g1 * inv + g2 * ratio)))
    b = max(0, min(255, int(b1 * inv + b2 * ratio)))
    return _m3_i32(0xFF000000 | (r << 16) | (g << 8) | b)


class _M3Palette:
    @staticmethod
    def _sys_color(ctx, name, fallback):
        try:
            Build = jclass("android.os.Build")
            if ctx is not None and int(Build.VERSION.SDK_INT) >= 31:
                res_id = int(ctx.getResources().getIdentifier(name, "color", "android"))
                if res_id != 0:
                    return _m3_i32(ctx.getColor(res_id))
        except Exception:
            pass
        return _m3_i32(fallback)

    @classmethod
    def resolve(cls, ctx=None):
        is_dark = False
        try:
            Theme = jclass("org.telegram.ui.ActionBar.Theme")
            is_dark = bool(Theme.isCurrentThemeDark())
        except Exception:
            pass
        return cls(ctx, is_dark)

    def __init__(self, ctx, is_dark):
        self.dark = bool(is_dark)
        if self.dark:
            n900 = self._sys_color(ctx, "system_neutral1_900", 0xFF191C20)
            n800 = self._sys_color(ctx, "system_neutral1_800", 0xFF2E3135)
            n1000 = self._sys_color(ctx, "system_neutral1_1000", 0xFF0C0E12)
            n100 = self._sys_color(ctx, "system_neutral1_100", 0xFFE2E2E9)
            nv200 = self._sys_color(ctx, "system_neutral2_200", 0xFFC4C6D0)
            nv400 = self._sys_color(ctx, "system_neutral2_400", 0xFF8E9099)
            nv700 = self._sys_color(ctx, "system_neutral2_700", 0xFF44474F)

            self.surface = _m3_blend(n900, n1000, 0.55)
            self.surfaceContainerLow = _m3_blend(n900, n1000, 0.25)
            self.surfaceContainer = n900
            self.surfaceContainerHigh = _m3_blend(n900, n800, 0.45)
            self.surfaceContainerHighest = _m3_blend(n900, n800, 0.85)

            self.primary = self._sys_color(ctx, "system_accent1_200", 0xFFB0C6FF)
            self.onPrimary = self._sys_color(ctx, "system_accent1_800", 0xFF002D6E)
            self.primaryContainer = self._sys_color(ctx, "system_accent1_700", 0xFF28437F)
            self.onPrimaryContainer = self._sys_color(ctx, "system_accent1_100", 0xFFD9E2FF)

            self.secondaryContainer = self._sys_color(ctx, "system_accent2_700", 0xFF3E4759)
            self.onSecondaryContainer = self._sys_color(ctx, "system_accent2_100", 0xFFDAE2F9)

            self.onSurface = n100
            self.onSurfaceVariant = nv200
            self.outline = nv400
            self.outlineVariant = nv700

            self.pingFastFg = _m3_i32(0xFF5EE0A0)
            self.pingFastBg = _m3_i32(0x2834D399)
            self.pingMidFg = _m3_i32(0xFFFFB25E)
            self.pingMidBg = _m3_i32(0x2EFF9500)
            self.pingSlowFg = _m3_i32(0xFFFF6E68)
            self.pingSlowBg = _m3_i32(0x2EFF5449)
            self.errorFg = _m3_i32(0xFFFF8982)
            self.errorBg = _m3_i32(0x33EF4444)

            self.protoSocksFg = _m3_i32(0xFFFFB76B)
            self.protoSocksBg = _m3_i32(0x2EFF9800)
            self.protoTlsFg = _m3_i32(0xFFD9A6FF)
            self.protoTlsBg = _m3_i32(0x2EAB47BC)
            self.protoMtFg = _m3_i32(0xFF8CC2FF)
            self.protoMtBg = _m3_i32(0x2E42A5F5)
        else:
            n10 = self._sys_color(ctx, "system_neutral1_10", 0xFFFBFBFF)
            n50 = self._sys_color(ctx, "system_neutral1_50", 0xFFF0F1F8)
            n100 = self._sys_color(ctx, "system_neutral1_100", 0xFFE3E5EE)
            n900 = self._sys_color(ctx, "system_neutral1_900", 0xFF1A1B20)
            nv700 = self._sys_color(ctx, "system_neutral2_700", 0xFF45464F)
            nv500 = self._sys_color(ctx, "system_neutral2_500", 0xFF757780)
            nv200 = self._sys_color(ctx, "system_neutral2_200", 0xFFC5C6D0)

            self.surface = _m3_blend(n10, n50, 0.25)
            self.surfaceContainerLow = _m3_blend(n10, n50, 0.55)
            self.surfaceContainer = n50
            self.surfaceContainerHigh = _m3_blend(n50, n100, 0.50)
            self.surfaceContainerHighest = n100

            self.primary = self._sys_color(ctx, "system_accent1_600", 0xFF3E5AA9)
            self.onPrimary = _m3_i32(0xFFFFFFFF)
            self.primaryContainer = self._sys_color(ctx, "system_accent1_100", 0xFFD9E2FF)
            self.onPrimaryContainer = self._sys_color(ctx, "system_accent1_900", 0xFF001945)

            self.secondaryContainer = self._sys_color(ctx, "system_accent2_100", 0xFFDAE2F9)
            self.onSecondaryContainer = self._sys_color(ctx, "system_accent2_900", 0xFF131C2B)

            self.onSurface = n900
            self.onSurfaceVariant = nv700
            self.outline = nv500
            self.outlineVariant = nv200

            self.pingFastFg = _m3_i32(0xFF147A4B)
            self.pingFastBg = _m3_i32(0x1E10B981)
            self.pingMidFg = _m3_i32(0xFFC25E00)
            self.pingMidBg = _m3_i32(0x1FED6C02)
            self.pingSlowFg = _m3_i32(0xFFC62828)
            self.pingSlowBg = _m3_i32(0x1FD32F2F)
            self.errorFg = _m3_i32(0xFFB3261E)
            self.errorBg = _m3_i32(0x22DC2626)

            self.protoSocksFg = _m3_i32(0xFFC25E00)
            self.protoSocksBg = _m3_i32(0x1FFF9800)
            self.protoTlsFg = _m3_i32(0xFF7B1FA2)
            self.protoTlsBg = _m3_i32(0x1F9C27B0)
            self.protoMtFg = _m3_i32(0xFF1565C0)
            self.protoMtBg = _m3_i32(0x1F2196F3)

        self.rippleOnSurface = _m3_with_alpha(self.onSurface, 0x1A)
        self.rippleOnPrimary = _m3_with_alpha(self.onPrimary, 0x26)
        self.rippleOnContainer = _m3_with_alpha(self.onPrimaryContainer, 0x1F)


def _m3_shape(bg_color, top_dp, bot_dp=None, stroke_color=0):
    if bot_dp is None:
        bot_dp = top_dp
    GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
    t_r = float(AndroidUtilities.dp(float(top_dp)))
    b_r = float(AndroidUtilities.dp(float(bot_dp)))
    gd = GradientDrawable()
    gd.setColor(_m3_i32(bg_color))
    gd.setCornerRadii([t_r, t_r, t_r, t_r, b_r, b_r, b_r, b_r])
    if stroke_color:
        gd.setStroke(AndroidUtilities.dp(1), _m3_i32(stroke_color))
    return gd


def _m3_ripple(bg_color, ripple_color, top_dp, bot_dp=None, stroke_color=0):
    if bot_dp is None:
        bot_dp = top_dp
    try:
        RippleDrawable = jclass("android.graphics.drawable.RippleDrawable")
        ColorStateList = jclass("android.content.res.ColorStateList")
        content = _m3_shape(bg_color, top_dp, bot_dp, stroke_color)
        mask = _m3_shape(0xFFFFFFFF, top_dp, bot_dp, 0)
        return RippleDrawable(ColorStateList.valueOf(_m3_i32(ripple_color)), content, mask)
    except Exception:
        return _m3_shape(bg_color, top_dp, bot_dp, stroke_color)


def _m3_haptic(view):
    try:
        if view is not None:
            HFC = jclass("android.view.HapticFeedbackConstants")
            view.performHapticFeedback(HFC.KEYBOARD_TAP)
    except Exception:
        pass


def _m3_nav_bottom():
    try:
        return int(AndroidUtilities.navigationBarHeight)
    except Exception:
        return 0


def _m3_status_top():
    try:
        return int(AndroidUtilities.statusBarHeight)
    except Exception:
        return 0


def _m3_style_input(edit_text, pal):
    try:
        edit_text.setTextColor(pal.onSurface)
        edit_text.setHintTextColor(pal.onSurfaceVariant)
        edit_text.setBackground(_m3_shape(pal.surfaceContainerHigh, 12, 12, pal.outlineVariant))
        edit_text.setPadding(
            AndroidUtilities.dp(14),
            AndroidUtilities.dp(12),
            AndroidUtilities.dp(14),
            AndroidUtilities.dp(12),
        )
    except Exception:
        pass


def _get_context_and_fragment(view=None):
    act = None
    frag = None
    if view is not None:
        try:
            ctx = view.getContext()
            while ctx is not None:
                if hasattr(ctx, "getParentActivity") or hasattr(ctx, "presentFragment"):
                    break
                if hasattr(ctx, "getBaseContext"):
                    ctx = ctx.getBaseContext()
                else:
                    break
            act = ctx
        except Exception:
            pass
    if act is None:
        try:
            from org.telegram.ui import LaunchActivity
            act = LaunchActivity.instance
        except Exception:
            pass
    if act is None:
        try:
            f = get_last_fragment()
            if f is not None:
                frag = f
                act = f.getParentActivity()
        except Exception:
            pass
    if frag is None and act is not None:
        try:
            if hasattr(act, "getActionBarLayout") and act.getActionBarLayout():
                frag = act.getActionBarLayout().getLastFragment()
        except Exception:
            pass
    return act, frag


def _get_act():
    try:
        from org.telegram.ui import LaunchActivity
        if LaunchActivity.instance is not None:
            return LaunchActivity.instance
    except Exception:
        pass
    try:
        from client_utils import get_last_fragment
        f = get_last_fragment()
        if f is not None:
            act = f.getParentActivity()
            if act is not None:
                return act
    except Exception:
        pass
    return None


def _set_click_listener(view, callback):
    if view is None or callback is None:
        return
    try:
        from android_utils import OnClickListener
        view.setOnClickListener(OnClickListener(lambda v: callback()))
    except Exception:
        try:
            from android.view import View
            class _Clicker(dynamic_proxy(View.OnClickListener)):
                def onClick(self, v):
                    callback()
            view.setOnClickListener(_Clicker())
        except Exception:
            pass


def _make_runnable(callback):
    if callback is None:
        return None
    try:
        class _Run(dynamic_proxy(Runnable)):
            def run(self):
                try:
                    callback()
                except Exception:
                    pass
        return _Run()
    except Exception:
        return None


def _safe_json_loads(text):
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        pass
    try:
        cleaned = re.sub(r",\s*([\]\}])", r"\1", str(text))
        return json.loads(cleaned)
    except Exception:
        pass
    return None


def _fetch_url_text(url):
    if dex.loaded:
        try:
            res = dex.call("httpGet", url)
            if res:
                return str(res)
        except Exception:
            pass
    try:
        import urllib.request, ssl
        ctx = ssl._create_unverified_context()
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Android; Telegram)"})
        with urllib.request.urlopen(req, context=ctx, timeout=6.0) as resp:
            return resp.read().decode("utf-8", "ignore")
    except Exception:
        pass
    return None


def _get_channel_depth_label(flag, default_depth_days):
    try:
        flag = int(flag)
    except Exception:
        flag = 1
    if flag == 0:
        return L.g("depth_all")
    elif flag == 101:
        return L.g("depth_1")
    elif flag == 103:
        return L.g("depth_3")
    elif flag == 107:
        return L.g("depth_7")
    else:
        return L.g("depth_1") if default_depth_days == 1 else (L.g("depth_3") if default_depth_days == 3 else L.g("depth_7"))


def _build_msg_link(ch_name, topic_id, m_id):
    if not m_id:
        return ""
    clean_chat = str(ch_name).lstrip("@")
    if clean_chat.startswith("-100"):
        clean_id = clean_chat[4:]
        return f"https://t.me/c/{clean_id}/{topic_id}/{m_id}" if topic_id else f"https://t.me/c/{clean_id}/{m_id}"
    elif clean_chat.lstrip("-").isdigit():
        clean_id = clean_chat.lstrip("-")
        return f"https://t.me/c/{clean_id}/{topic_id}/{m_id}" if topic_id else f"https://t.me/c/{clean_id}/{m_id}"
    else:
        return f"https://t.me/{clean_chat}/{topic_id}/{m_id}" if topic_id else f"https://t.me/{clean_chat}/{m_id}"


def _load_sponsor_icon(avatar, icon_str, title, url):
    if not avatar:
        return
    try:
        from org.telegram.ui.Components import AvatarDrawable
        ph = AvatarDrawable()
        ph.setInfo(jlong(abs(hash(str(title))) % 1000000), str(title or "P"), "")
        avatar.setImageDrawable(ph)
    except Exception:
        pass

    if not icon_str:
        return

    icon_str = str(icon_str).strip()
    if icon_str.startswith("http://") or icon_str.startswith("https://"):
        try:
            avatar.setImage(icon_str, None, None)
            return
        except Exception:
            pass

    if "/" in icon_str:
        parts = icon_str.split("/", 1)
        pack_name = parts[0].strip()
        try:
            raw_idx = int(parts[1].strip())
            sticker_idx = max(0, raw_idx)
        except Exception:
            sticker_idx = 0

        def _apply_doc(doc):
            if doc:
                try:
                    from org.telegram.messenger import ImageLocation
                    avatar.setImage(ImageLocation.getForDocument(doc), "140_140", None, doc)
                except Exception:
                    pass

        try:
            from org.telegram.messenger import MediaDataController, UserConfig
            from org.telegram.tgnet import TLRPC
            account = UserConfig.selectedAccount
            mdc = MediaDataController.getInstance(account)
            st_set = mdc.getStickerSetByName(pack_name)
            if st_set and hasattr(st_set, "documents") and st_set.documents and st_set.documents.size() > 0:
                idx = min(sticker_idx, st_set.documents.size() - 1)
                _apply_doc(st_set.documents.get(idx))
                return

            req = _tl_new_compat("org.telegram.tlgen.TLMethod_messages_getStickerSet", "org.telegram.tgnet.TLRPC$TL_messages_getStickerSet")
            req.stickerset = _tl_new_compat("org.telegram.tlgen.TLGen_InputStickerSet_inputStickerSetShortName", "org.telegram.tgnet.TLRPC$TL_inputStickerSetShortName")
            req.stickerset.short_name = pack_name
            req.hash = 0

            def _on_sticker_resp(resp, err):
                if resp and not err and hasattr(resp, "documents") and resp.documents and resp.documents.size() > 0:
                    idx = min(sticker_idx, resp.documents.size() - 1)
                    target_doc = resp.documents.get(idx)
                    run_on_ui_thread(lambda: _apply_doc(target_doc))

            send_request(req, _on_sticker_resp)
        except Exception:
            pass


def _get_flag_emoji(country_code):
    if not country_code or len(country_code) != 2:
        return ""
    try:
        return "".join(chr(ord(c.upper()) + 127397) for c in country_code)
    except Exception:
        return ""


_COUNTRY_NAMES_RU = {
    "RU": "Россия", "DE": "Германия", "NL": "Нидерланды", "US": "США", "FI": "Финляндия",
    "FR": "Франция", "GB": "Великобритания", "PL": "Польша", "TR": "Турция", "IR": "Иран",
    "KZ": "Казахстан", "UA": "Украина", "BY": "Беларусь", "SE": "Швеция", "CH": "Швейцария",
    "IT": "Италия", "ES": "Испания", "SG": "Сингапур", "JP": "Япония", "KR": "Южная Корея",
    "IN": "Индия", "AE": "ОАЭ", "HK": "Гонконг", "CA": "Канада", "AT": "Австрия",
    "CZ": "Чехия", "NO": "Норвегия", "RO": "Румыния", "MD": "Молдова", "GE": "Грузия",
    "AM": "Армения", "UZ": "Узбекистан", "AZ": "Азербайджан", "KG": "Кыргызстан", "TJ": "Таджикистан",
    "LT": "Литва", "LV": "Латвия", "EE": "Эстония", "BG": "Болгария", "HU": "Венгрия",
    "RS": "Сербия", "GR": "Греция", "IL": "Израиль", "BR": "Бразилия", "AR": "Аргентина",
    "AU": "Австралия", "NZ": "Новая Зеландия", "IE": "Ирландия", "BE": "Бельгия", "DK": "Дания",
    "PT": "Португалия", "SK": "Словакия", "SI": "Словения", "HR": "Хорватия", "IS": "Исландия",
    "CY": "Кипр", "LU": "Люксембург", "ZA": "ЮАР", "MX": "Мексика", "CL": "Чили",
}

_GEO_CACHE = {}

def _get_country_name_ru(code):
    if not code:
        return ""
    c = code.strip().upper()
    return _COUNTRY_NAMES_RU.get(c, c)

def _resolve_single_host(host):
    if not host:
        return ("Unknown", "", "")
    h = host.strip().lower()
    if "/" in h:
        h = h.split("/", 1)[0]
    if not h:
        return ("Unknown", "", "")
    if h in _GEO_CACHE:
        return _GEO_CACHE[h]

    c_name = ""
    c_code = ""

    # 1. Try DEX pyResolveCountry (uses Java ConcurrentHashMap + api.country.is + freeipapi)
    if dex.loaded:
        try:
            res = dex.call("pyResolveCountry", h)
            if res:
                geo = json.loads(str(res))
                c_name = geo.get("country", "")
                c_code = geo.get("country_code", "")
        except Exception:
            pass

    # 2. Python fallback: query api.country.is
    if not c_name or c_name == "Unknown" or not c_code:
        try:
            import socket, urllib.request
            ip = socket.gethostbyname(h)
            req = urllib.request.Request(
                f"https://api.country.is/{ip}",
                headers={"User-Agent": "Mozilla/5.0"}
            )
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                geo = json.loads(resp.read().decode("utf-8"))
                code = geo.get("country", "").strip().upper()
                if code and len(code) == 2 and code != "ZZ":
                    c_code = code
                    c_name = _get_country_name_ru(code)
        except Exception:
            pass

    # 3. Python fallback: query freeipapi
    if not c_name or c_name == "Unknown" or not c_code:
        try:
            import socket, urllib.request
            ip = socket.gethostbyname(h)
            req = urllib.request.Request(
                f"https://freeipapi.com/api/json/{ip}",
                headers={"User-Agent": "Mozilla/5.0"}
            )
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                geo = json.loads(resp.read().decode("utf-8"))
                code = geo.get("countryCode", "").strip().upper()
                if code and len(code) == 2:
                    c_code = code
                    c_name = _get_country_name_ru(code) or geo.get("countryName", code)
        except Exception:
            pass

    if not c_name or c_name == "Unknown":
        if c_code:
            c_name = _get_country_name_ru(c_code)
        else:
            c_name = "Unknown"
            c_code = ""

    flag = _get_flag_emoji(c_code) if c_code else ""
    result = (c_name, c_code, flag)
    _GEO_CACHE[h] = result
    return result

def _enrich_proxies_with_country(proxies):
    if not proxies:
        return
    import concurrent.futures
    hosts_map = {}
    for p in proxies:
        h = (p.get("server") or "").strip().lower()
        if "/" in h:
            h = h.split("/", 1)[0]
        if h and (not p.get("country") or p.get("country") == "Unknown"):
            hosts_map.setdefault(h, []).append(p)

    if not hosts_map:
        for p in proxies:
            c_code = p.get("country_code", "")
            if c_code and not p.get("flag"):
                p["flag"] = _get_flag_emoji(c_code)
        return

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(12, max(1, len(hosts_map)))) as ex:
        futures = {ex.submit(_resolve_single_host, h): p_list for h, p_list in hosts_map.items()}
        for fut in concurrent.futures.as_completed(futures):
            p_list = futures[fut]
            try:
                name, code, flag = fut.result()
            except Exception:
                name, code, flag = ("Unknown", "", "")
            for p in p_list:
                p["country"] = name
                p["country_code"] = code
                p["flag"] = flag


def _iter_java_list(java_list):
    if java_list is None:
        return
    try:
        size = java_list.size()
        for i in range(size):
            yield java_list.get(i)
    except Exception:
        try:
            for item in java_list:
                yield item
        except Exception:
            pass


class L:
    @classmethod
    def is_ru(cls):
        try:
            lc = LocaleController.getInstance()
            loc = lc.getCurrentLocale()
            if loc:
                lang = str(loc.getLanguage() or "").lower()
                if lang.startswith(("ru", "uk", "be")):
                    return True
                if lang:
                    return False
        except Exception:
            pass
        try:
            sys_lang = str(Locale.getDefault().getLanguage() or "").lower()
            if sys_lang.startswith(("ru", "uk", "be")):
                return True
            if sys_lang:
                return False
        except Exception:
            pass
        return False

    T = {
        "title": {
            "ru": "Proxy Manager",
            "en": "Proxy Manager",
        },
        "settings_err": {
            "ru": "Ошибка загрузки настроек",
            "en": "Settings load error",
        },
        "header_settings": {
            "ru": "Параметры поиска",
            "en": "Search Settings",
        },
        "channels_input": {
            "ru": "Каналы для сканирования",
            "en": "Channels to Scan",
        },
        "channels_input_sub": {
            "ru": "Список каналов (через запятую или пробел, @канал или t.me/канал)",
            "en": "Comma/space-separated channels (@channel or t.me/channel)",
        },
        "channels_manage": {
            "ru": "Управление каналами",
            "en": "Manage Channels",
        },
        "channels_manage_sub": {
            "ru": "Просмотр, удаление и выбор из своих подписок",
            "en": "View, delete, or pick from joined channels",
        },
        "search_depth": {
            "ru": "Глубина поиска по умолчанию",
            "en": "Default search depth",
        },
        "search_depth_sub": {
            "ru": "Применяется к новым каналам и каналам без индивидуальной глубины",
            "en": "Applies to new channels and channels without custom depth",
        },
        "country_whitelist_title": {
            "ru": "Белый список стран",
            "en": "Country whitelist",
        },
        "country_whitelist_all": {
            "ru": "Все страны (без фильтра)",
            "en": "All countries (no filter)",
        },
        "country_whitelist_dialog_title": {
            "ru": "Белый список стран",
            "en": "Country whitelist",
        },
        "country_whitelist_reset": {
            "ru": "Сбросить (Все страны)",
            "en": "Reset (All countries)",
        },
        "only_tls_title": {
            "ru": "Только TLS / Fake-TLS",
            "en": "Only TLS / Fake-TLS",
        },
        "only_tls_sub": {
            "ru": "Искать только защищенные MTProto на 443 порту",
            "en": "Search only protected MTProto on port 443",
        },
        "triggers_title": {
            "ru": "Условия срабатывания",
            "en": "Trigger conditions",
        },
        "trigger_after_scan": {
            "ru": "После сканирования",
            "en": "After scan",
        },
        "trigger_on_startup": {
            "ru": "При запуске клиента",
            "en": "On client startup",
        },
        "trigger_on_switch": {
            "ru": "При переключении прокси",
            "en": "On proxy switch",
        },
        "trigger_periodic": {
            "ru": "По расписанию",
            "en": "Periodically",
        },
        "notification_mode_title": {
            "ru": "Режим уведомлений",
            "en": "Notification mode",
        },
        "notification_mode_important": {
            "ru": "Только важные (рекомендуется)",
            "en": "Important only (recommended)",
        },
        "notification_mode_all": {
            "ru": "Все уведомления",
            "en": "All notifications",
        },
        "notification_mode_silent": {
            "ru": "Тихий режим",
            "en": "Silent mode",
        },
        "depth_1": {
            "ru": "1 день",
            "en": "1 day",
        },
        "depth_3": {
            "ru": "3 дня",
            "en": "3 days",
        },
        "depth_7": {
            "ru": "7 дней",
            "en": "7 days",
        },
        "dead_cache_cleared": {
            "ru": "Кэш мёртвых прокси и страйки очищены",
            "en": "Dead proxy cache and strikes cleared",
        },
        "offline_vault_opt_harvest": {
            "ru": "Собрать прокси сейчас",
            "en": "Harvest proxies now",
        },
        "offline_vault_opt_connect": {
            "ru": "Подключиться из запаса",
            "en": "Connect from reserve",
        },
        "offline_vault_opt_show": {
            "ru": "Показать сохранённые ({})",
            "en": "Show saved ({})",
        },
        "offline_vault_opt_clear": {
            "ru": "Очистить запас",
            "en": "Clear reserve",
        },
        "header_basic_search": {
            "ru": "Поиск и запас",
            "en": "Search & reserve",
        },
        "header_basic_auto": {
            "ru": "Автоматика",
            "en": "Automation",
        },
        "header_basic_more": {
            "ru": "Ещё",
            "en": "More",
        },
        "basic_no_conn_title": {
            "ru": "Включать прокси без связи",
            "en": "Enable proxy when offline",
        },
        "basic_no_conn_sub": {
            "ru": "Подключит рабочий прокси из запаса, если нет сети до Telegram",
            "en": "Connects a saved working proxy if Telegram is unreachable",
        },
        "basic_media_switch_title": {
            "ru": "Переключать при зависании",
            "en": "Switch when stalled",
        },
        "basic_media_switch_sub": {
            "ru": "Сменит прокси, если сообщения или медиа перестали грузиться",
            "en": "Switches proxy if messages or media stop loading",
        },
        "basic_auto_clean_title": {
            "ru": "Удалять нерабочие прокси",
            "en": "Remove dead proxies",
        },
        "basic_auto_clean_sub": {
            "ru": "Убирает из списка только после нескольких сбоев подряд",
            "en": "Removes from list only after repeated failures",
        },
        "advanced_settings_title": {
            "ru": "Дополнительно",
            "en": "Advanced",
        },
        "advanced_settings_sub": {
            "ru": "Фильтры, лимиты, кэш, импорт и экспорт",
            "en": "Filters, limits, cache, import & export",
        },
        "tools_sheet_title": {
            "ru": "Инструменты Proxy Manager",
            "en": "Proxy Manager Tools",
        },
        "tools_opt_quick": {
            "ru": "Быстрый поиск прокси",
            "en": "Quick proxy search",
        },
        "tools_opt_countries": {
            "ru": "Фильтр по странам",
            "en": "Filter by country",
        },
        "tools_opt_sort": {
            "ru": "Сортировать по пингу",
            "en": "Sort by ping",
        },
        "tools_opt_clean": {
            "ru": "Очистить нерабочие прокси",
            "en": "Remove dead proxies",
        },
        "tools_opt_dedup": {
            "ru": "Удалить дубликаты",
            "en": "Remove duplicates",
        },
        "tools_opt_settings": {
            "ru": "Настройки Proxy Manager",
            "en": "Proxy Manager Settings",
        },
        "adv_header_filters": {
            "ru": "Фильтры поиска",
            "en": "Search filters",
        },
        "adv_header_auto_clean": {
            "ru": "Автодобавление и очистка",
            "en": "Auto-add & cleanup",
        },
        "adv_header_switch": {
            "ru": "Переключение прокси",
            "en": "Proxy switching",
        },
        "adv_header_perf": {
            "ru": "Экономия ресурсов",
            "en": "Battery & data saving",
        },
        "adv_header_data": {
            "ru": "Данные и обслуживание",
            "en": "Data & maintenance",
        },
        "adv_only_tls_sub": {
            "ru": "Только защищённые прокси (порт 443, Fake-TLS)",
            "en": "Only protected proxies (port 443, Fake-TLS)",
        },
        "adv_max_host_title": {
            "ru": "Лимит прокси с одного сервера",
            "en": "Max proxies per server",
        },
        "adv_max_host_none": {
            "ru": "Без лимита",
            "en": "Unlimited",
        },
        "adv_max_host_val": {
            "ru": "До {} шт.",
            "en": "Up to {}",
        },
        "adv_realtime_title": {
            "ru": "Ловить прокси из новых постов",
            "en": "Catch proxies from new posts",
        },
        "adv_realtime_sub": {
            "ru": "Сразу сохраняет новые прокси из отслеживаемых каналов",
            "en": "Saves new proxies from tracked channels as they arrive",
        },
        "adv_strikes_title": {
            "ru": "Ошибок подряд до удаления",
            "en": "Failures before removal",
        },
        "adv_strikes_sub": {
            "ru": "{} сб. подряд",
            "en": "{} in a row",
        },
        "adv_dead_cache_title": {
            "ru": "Кэш недоступных прокси ({})",
            "en": "Unreachable proxy cache ({})",
        },
        "adv_dead_cache_sub": {
            "ru": "Хранить {} ч • нажмите, чтобы очистить",
            "en": "Keep {} h • tap to clear",
        },
        "adv_doomsday_title": {
            "ru": "Хранить проверенный запас 7 дней",
            "en": "Keep verified reserve for 7 days",
        },
        "adv_doomsday_sub": {
            "ru": "В запасе: {} шт. • удаляются только после 7 дней без ответа",
            "en": "Saved: {} • removed only after 7 days offline",
        },
        "adv_autosort_title": {
            "ru": "Поднимать быстрые прокси наверх",
            "en": "Sort fastest proxies to top",
        },
        "adv_autosort_sub": {
            "ru": "Автоматическая сортировка списка по задержке",
            "en": "Automatically orders list by latency",
        },
        "adv_adaptive_title": {
            "ru": "Не проверять фон без интернета",
            "en": "Skip background work when offline",
        },
        "adv_adaptive_sub": {
            "ru": "Экономит батарею, если нет подключения к сети",
            "en": "Saves battery when there is no network",
        },
        "adv_screen_off_title": {
            "ru": "Пауза при выключенном экране",
            "en": "Pause when screen is off",
        },
        "adv_screen_off_sub": {
            "ru": "Продолжит работу при возврате в Telegram",
            "en": "Resumes when you return to Telegram",
        },
        "adv_badges_title": {
            "ru": "Флаги и тип прокси в списке TG",
            "en": "Country flags & type badges in TG list",
        },
        "adv_badges_sub": {
            "ru": "Показывает страну и тип (TLS / SOCKS5)",
            "en": "Shows country flag and type (TLS / SOCKS5)",
        },
        "adv_clean_triggers_title": {
            "ru": "Когда запускать автоочистку",
            "en": "Auto-clean triggers",
        },
        "adv_add_triggers_title": {
            "ru": "Когда запускать автодобавление",
            "en": "Auto-add triggers",
        },
        "offline_vault_cleared": {
            "ru": "Офлайн-запас очищен",
            "en": "Offline reserve cleared",
        },
        "offline_vault_clear_confirm_title": {
            "ru": "Очистить офлайн-запас?",
            "en": "Clear offline reserve?",
        },
        "offline_vault_clear_confirm_msg": {
            "ru": "Вы точно хотите удалить все сохранённые в запасе прокси ({})?",
            "en": "Are you sure you want to delete all saved reserve proxies ({})?",
        },
        "offline_vault_clear_btn": {
            "ru": "Очистить",
            "en": "Clear",
        },
        "net_ctx_header": {
            "ru": "Режим сети и мастер",
            "en": "Network mode & wizard",
        },
        "net_ctx_vpn": {
            "ru": "Обнаружен VPN • кэш и страйки разделены",
            "en": "VPN detected • cache & strikes isolated",
        },
        "net_ctx_direct": {
            "ru": "Прямое подключение • кэш и страйки разделены",
            "en": "Direct connection • cache & strikes isolated",
        },
        "net_ctx_sub": {
            "ru": "Автоматически: при выкл. прокси каналы только кэшируются без проверки",
            "en": "Automatic: when proxy is OFF, channels are cached passively without probing",
        },
        "wizard_rerun": {
            "ru": "Пройти мастер настройки заново",
            "en": "Run setup wizard again",
        },
        "auto_add": {
            "ru": "Автодобавление в Telegram",
            "en": "Auto-add to Telegram",
        },
        "auto_add_sub": {
            "ru": "Автоматически добавлять найденные рабочие прокси в клиент",
            "en": "Automatically add found working proxies to client",
        },
        "auto_connect_enable": {
            "ru": "Автоподключение при включении",
            "en": "Auto-connect on enable",
        },
        "auto_connect_enable_sub": {
            "ru": "Подключает рабочий прокси, если текущий не отвечает",
            "en": "Connects a working proxy if current is unreachable",
        },
        "auto_enable_no_conn_title": {
            "ru": "Авто-поиск при отсутствии связи",
            "en": "Auto-search when disconnected",
        },
        "auto_enable_no_conn_sub": {
            "ru": "Если нет связи с Telegram и прокси выключены — включить и найти рабочий",
            "en": "If Telegram has no connection and proxy is OFF — enable and find a working one",
        },
        "auto_enable_no_conn_triggered": {
            "ru": "Нет связи с Telegram — включаем прокси и подключаем рабочий...",
            "en": "No Telegram connection — enabling proxy and connecting...",
        },
        "auto_enable_no_conn_delay_title": {
            "ru": "Задержка перед авто-поиском",
            "en": "Delay before auto-search",
        },
        "auto_enable_no_conn_delay_sub": {
            "ru": "Сколько секунд ждать (например, пока загрузится VPN)",
            "en": "Seconds to wait (e.g. for VPN to connect)",
        },
        "proxy_limit_title": {
            "ru": "Лимит размера списка",
            "en": "Proxy list limit",
        },
        "proxy_limit_sub": {
            "ru": "Ограничивать количество хранимых прокси в Telegram",
            "en": "Limit maximum proxies saved in Telegram",
        },
        "proxy_max_count_title": {
            "ru": "Максимум прокси",
            "en": "Max proxies count",
        },
        "proxy_limit_policy_title": {
            "ru": "Режим замены при превышении",
            "en": "Replacement policy",
        },
        "policy_replace_dead": {
            "ru": "Заменять нерабочие",
            "en": "Replace dead proxies",
        },
        "policy_replace_oldest": {
            "ru": "Заменять старые новыми",
            "en": "Replace oldest with new",
        },
        "auto_switch_strategy_title": {
            "ru": "Стратегия переключения",
            "en": "Switching strategy",
        },
        "strategy_lowest_ping": {
            "ru": "Наименьший пинг",
            "en": "Lowest ping",
        },
        "strategy_random": {
            "ru": "Случайный рабочий",
            "en": "Random working",
        },
        "strategy_sequential": {
            "ru": "По порядку в списке",
            "en": "Sequential in list",
        },
        "proxy_cooldown_title": {
            "ru": "Кулдаун сбойных прокси",
            "en": "Failed proxy cooldown",
        },
        "proxy_cooldown_sub": {
            "ru": "Временно исключать упавшие прокси из выбора",
            "en": "Temporarily exclude failed proxies",
        },
        "proxy_cooldown_duration_title": {
            "ru": "Время кулдауна",
            "en": "Cooldown duration",
        },
        "channel_manage_btn": {
            "ru": "Настройка каналов (глубина / удаление)",
            "en": "Channel settings (depth / delete)",
        },
        "channel_manage_sub": {
            "ru": "Выбрать канал для изменения глубины поиска или удаления",
            "en": "Select channel to change search depth or delete",
        },
        "all_channels_disabled": {
            "ru": "Все каналы отключены в настройках!",
            "en": "All channels are disabled!",
        },
        "custom_number": {
            "ru": "Ввести свое число",
            "en": "Enter custom number",
        },
        "enter_number": {
            "ru": "Введите число:",
            "en": "Enter number:",
        },
        "header_proxy_limit": {
            "ru": "Лимит количества прокси",
            "en": "Proxy list limit",
        },
        "add_options_title": {
            "ru": "Добавление прокси",
            "en": "Add Proxies",
        },
        "add_all_count": {
            "ru": "Добавить все ({0} шт.)",
            "en": "Add all ({0} pcs.)",
        },
        "add_top_ping": {
            "ru": "Лучшие по пингу (с минимальной задержкой)...",
            "en": "Best ping (lowest latency)...",
        },
        "add_by_country": {
            "ru": "Выбрать по странам...",
            "en": "Select by country...",
        },
        "add_by_ping_title": {
            "ru": "Добавить лучшие по пингу",
            "en": "Add best ping proxies",
        },
        "fastest_count": {
            "ru": "{0} самых быстрых",
            "en": "{0} fastest",
        },
        "enter_custom_count": {
            "ru": "Ввести свое число...",
            "en": "Enter custom number...",
        },
        "how_many_add": {
            "ru": "Сколько прокси добавить?",
            "en": "How many proxies to add?",
        },
        "select_countries_title": {
            "ru": "Выбор стран для добавления",
            "en": "Select countries to add",
        },
        "add_selected": {
            "ru": "Добавить выбранные",
            "en": "Add selected",
        },
        "no_countries_selected": {
            "ru": "Страны не выбраны",
            "en": "No countries selected",
        },
        "smart_analysis_title": {
            "ru": "Умный анализ прокси",
            "en": "Smart proxy analysis",
        },
        "smart_analysis_sub": {
            "ru": "Приоритет прокси с надежными портами, протоколами и подсетями",
            "en": "Prioritize proxies with reliable ports, protocols and subnets",
        },
        "smart_stats_title": {
            "ru": "Статистика анализа",
            "en": "Analysis statistics",
        },
        "smart_stats_dialog_title": {
            "ru": "Умный анализ: статистика",
            "en": "Smart analysis: statistics",
        },
        "smart_stats_reset": {
            "ru": "Сбросить статистику",
            "en": "Reset statistics",
        },
        "smart_stats_reset_done": {
            "ru": "Статистика умного анализа сброшена",
            "en": "Smart analysis statistics reset",
        },
        "smart_stats_empty": {
            "ru": "Обучение... Статистика собирается при работе",
            "en": "Learning... Stats collected during usage",
        },
        "header_notifications": {
            "ru": "Уведомления",
            "en": "Notifications",
        },
        "notifications_master": {
            "ru": "Уведомления",
            "en": "Notifications",
        },
        "notifications_master_sub": {
            "ru": "Показывать всплывающие уведомления о работе плагина",
            "en": "Show toast/bulletin notifications",
        },
        "notify_on_switch": {
            "ru": "При переключении прокси",
            "en": "On proxy switch",
        },
        "notify_on_switch_sub": {
            "ru": "Уведомлять при авто-переключении прокси",
            "en": "Notify when proxy is switched automatically",
        },
        "notify_on_clean": {
            "ru": "При очистке прокси",
            "en": "On proxy clean",
        },
        "notify_on_clean_sub": {
            "ru": "Уведомлять после удаления нерабочих прокси",
            "en": "Notify after dead proxies are removed",
        },
        "notify_on_add": {
            "ru": "При добавлении прокси",
            "en": "On proxy add",
        },
        "notify_on_add_sub": {
            "ru": "Уведомлять при добавлении новых прокси",
            "en": "Notify when new proxies are added",
        },
        "auto_switch_master": {
            "ru": "Авто-переключение прокси",
            "en": "Auto-switch proxies",
        },
        "auto_switch_master_sub": {
            "ru": "Автоматически менять прокси при сбое связи или медиа",
            "en": "Automatically switch proxies on connection or media issues",
        },
        "start_scan": {
            "ru": "Начать сканирование",
            "en": "Start Scanning",
        },
        "start_scan_sub": {
            "ru": "Поиск и проверка рабочих прокси в каналах",
            "en": "Find and verify working proxies in channels",
        },
        "open_tg_proxy": {
            "ru": "Настройки прокси Telegram",
            "en": "Telegram Proxy Settings",
        },
        "open_tg_proxy_sub": {
            "ru": "Открыть встроенный список прокси клиента",
            "en": "Open built-in client proxy list",
        },
        "export_title": {
            "ru": "Экспорт прокси Telegram",
            "en": "Export Telegram Proxies",
        },
        "export_sub": {
            "ru": "Экспорт добавленных прокси в файл, буфер или отправка",
            "en": "Export saved proxies to .txt file, clipboard or share",
        },
        "export_dialog_msg": {
            "ru": "В Telegram найдено {0} добавленных прокси.\nВыберите вариант экспорта:",
            "en": "Found {0} proxies in Telegram.\nChoose export option:",
        },
        "export_opt_copy": {
            "ru": "Скопировать ссылки",
            "en": "Copy Links",
        },
        "export_opt_txt": {
            "ru": "Сохранить в файл (.txt)",
            "en": "Save to .txt File",
        },
        "export_opt_saved": {
            "ru": "Отправить в Избранное (.txt)",
            "en": "Send to Saved Messages (.txt)",
        },
        "export_opt_share": {
            "ru": "Поделиться",
            "en": "Share via...",
        },
        "export_copied": {
            "ru": "Скопировано {0} прокси в буфер обмена!",
            "en": "Copied {0} proxies to clipboard!",
        },
        "file_saved_success": {
            "ru": "Файл успешно сохранен в Загрузки: {0}",
            "en": "File saved to Downloads: {0}",
        },
        "saved_msgs_success": {
            "ru": "Файл с прокси отправлен в Избранное!",
            "en": "Proxy file sent to Saved Messages!",
        },
        "export_caption": {
            "ru": "Экспорт прокси ({0} шт.) от Proxy Manager",
            "en": "Proxy Manager export ({0} proxies)",
        },
        "no_tg_proxies": {
            "ru": "В Telegram нет добавленных прокси!",
            "en": "No proxies found in Telegram!",
        },
        "clean_proxies_title": {
            "ru": "Очистка прокси Telegram",
            "en": "Clean Telegram Proxies",
        },
        "clean_proxies_sub": {
            "ru": "Удалить только нерабочие или оставить X с минимальным пингом",
            "en": "Remove dead proxies or keep top X by ping",
        },
        "clean_dialog_title": {
            "ru": "Очистка списка прокси",
            "en": "Clean Proxy List",
        },
        "clean_opt_remove_dead": {
            "ru": "Удалить только нерабочие",
            "en": "Remove dead proxies only",
        },
        "clean_opt_keep_top": {
            "ru": "Оставить X лучших по пингу",
            "en": "Keep top X by ping",
        },
        "clean_opt_delete_all": {
            "ru": "Удалить все прокси",
            "en": "Delete all proxies",
        },
        "clean_dead_btn": {
            "ru": "Очистка нерабочих",
            "en": "Clean dead proxies",
        },
        "clean_dead_btn_sub": {
            "ru": "Проверить и удалить неработающие прокси",
            "en": "Check and remove dead proxies",
        },
        "header_search_params": {
            "ru": "Параметры поиска",
            "en": "Search Parameters",
        },
        "header_start": {
            "ru": "Пуск",
            "en": "Run",
        },
        "header_auto_add": {
            "ru": "Авто-добавление",
            "en": "Auto-Add",
        },
        "header_auto_clean": {
            "ru": "Авто-удаление",
            "en": "Auto-Clean",
        },
        "header_auto_switch": {
            "ru": "Авто-переключение",
            "en": "Auto-Switch",
        },
        "header_proxies": {
            "ru": "Прокси",
            "en": "Proxies",
        },
        "auto_add_master": {
            "ru": "Авто-добавление прокси",
            "en": "Auto-add proxies",
        },
        "auto_add_master_sub": {
            "ru": "Автоматически сохранять рабочие прокси в Telegram",
            "en": "Automatically add found working proxies to Telegram",
        },
        "auto_add_after_scan": {
            "ru": "После сканирования",
            "en": "After scan",
        },
        "auto_add_after_scan_sub": {
            "ru": "Добавлять найденные рабочие прокси после сканирования",
            "en": "Add found working proxies after scanning",
        },
        "auto_add_on_startup": {
            "ru": "При запуске клиента",
            "en": "On client startup",
        },
        "auto_add_on_startup_sub": {
            "ru": "Искать и добавлять рабочие прокси при запуске",
            "en": "Find and add working proxies on client startup",
        },
        "auto_add_on_switch": {
            "ru": "При переключении между прокси",
            "en": "On proxy switch",
        },
        "auto_add_on_switch_sub": {
            "ru": "Искать новые при смене текущего прокси",
            "en": "Find new proxies when current proxy is switched",
        },
        "auto_add_periodic": {
            "ru": "Раз в некоторое время",
            "en": "Periodically",
        },
        "auto_add_interval_title": {
            "ru": "Интервал авто-добавления",
            "en": "Auto-add interval",
        },
        "auto_clean_master": {
            "ru": "Авто-удаление нерабочих",
            "en": "Auto-clean dead",
        },
        "auto_clean_master_sub": {
            "ru": "Автоматически очищать список от неработающих прокси",
            "en": "Automatically remove dead proxies from client",
        },
        "safe_clean_title": {
            "ru": "Безопасное удаление",
            "en": "Safe clean",
        },
        "safe_clean_sub": {
            "ru": "Не удалять недавно добавленные и защищать список при смене сети (Wi-Fi/моб./VPN)",
            "en": "Protect recently added proxies and prevent mass wipe on network switch",
        },
        "auto_clean_after_scan": {
            "ru": "После сканирования",
            "en": "After scan",
        },
        "auto_clean_after_scan_sub": {
            "ru": "Удалять нерабочие прокси после завершения сканирования",
            "en": "Remove dead proxies after scan completes",
        },
        "auto_clean_on_startup": {
            "ru": "При запуске клиента",
            "en": "On client startup",
        },
        "auto_clean_on_startup_sub": {
            "ru": "Удалять нерабочие прокси при запуске клиента",
            "en": "Remove dead proxies on client startup",
        },
        "auto_clean_on_switch": {
            "ru": "При переключении между прокси",
            "en": "On proxy switch",
        },
        "auto_clean_on_switch_sub": {
            "ru": "Удалять нерабочие при смене текущего прокси",
            "en": "Remove dead proxies when switching proxy",
        },
        "auto_clean_periodic": {
            "ru": "Раз в некоторое время",
            "en": "Periodically",
        },
        "auto_clean_interval_title": {
            "ru": "Интервал авто-удаления",
            "en": "Auto-clean interval",
        },
        "auto_clean_aborted_mass": {
            "ru": "Очистка отменена: массовый сбой или смена сети (защита списка)",
            "en": "Clean aborted: mass failure or network switch (list protected)",
        },
        "clean_checking": {
            "ru": "Проверка прокси Telegram...",
            "en": "Checking Telegram proxies...",
        },
        "clean_removed_dead_result": {
            "ru": "Удалено нерабочих прокси: {0}. Оставлено рабочих: {1}.",
            "en": "Removed {0} dead proxies. Working kept: {1}.",
        },
        "clean_kept_top_result": {
            "ru": "Оставлено {0} лучших прокси (удалено {1}).",
            "en": "Kept {0} best proxies (removed {1}).",
        },
        "clean_prompt_keep_count": {
            "ru": "Сколько лучших прокси оставить?",
            "en": "How many top proxies to keep?",
        },
        "clean_confirm_delete_all": {
            "ru": "Вы точно хотите удалить ВСЕ добавленные прокси ({0} шт.)?",
            "en": "Are you sure you want to delete ALL {0} proxies?",
        },
        "clean_all_deleted": {
            "ru": "Все добавленные прокси удалены из Telegram.",
            "en": "All proxies removed from Telegram.",
        },
        "header_results": {
            "ru": "Результаты сканирования",
            "en": "Scan Results",
        },
        "results_title": {
            "ru": "Рабочие прокси ({0})",
            "en": "Working Proxies ({0})",
        },
        "results_sub": {
            "ru": "Нажмите для просмотра, копирования или подключения",
            "en": "Tap to view, copy, or connect",
        },
        "scan_results_ui_title": {
            "ru": "Результаты сканирования",
            "en": "Scan Results",
        },
        "sorted_by_ping": {
            "ru": "Отсортировано по возрастанию пинга",
            "en": "Sorted by ping (lowest first)",
        },
        "source_channel": {
            "ru": "Источник: {0}",
            "en": "Source: {0}",
        },
        "country_label": {
            "ru": "Страна: {0}",
            "en": "Country: {0}",
        },
        "btn_add": {
            "ru": "Добавить",
            "en": "Add",
        },
        "btn_added": {
            "ru": "Добавлено",
            "en": "Added",
        },
        "btn_delete": {
            "ru": "Удалить",
            "en": "Delete",
        },
        "proxy_added_toast": {
            "ru": "Прокси добавлен в Telegram",
            "en": "Proxy added to Telegram",
        },
        "proxy_removed_toast": {
            "ru": "Прокси удален из Telegram",
            "en": "Proxy removed from Telegram",
        },
        "no_cached_results": {
            "ru": "Нет сохраненных результатов сканирования",
            "en": "No saved scan results",
        },
        "added_all_toast": {
            "ru": "Добавлено {0} прокси в Telegram",
            "en": "Added {0} proxies to Telegram",
        },
        "auto_switch_media_title": {
            "ru": "Автопереключение при зависании медиа",
            "en": "Auto-switch on stalled media",
        },
        "auto_switch_media_sub": {
            "ru": "Переключает прокси при зависании скачивания или отправки медиа (фото, видео, файлы)",
            "en": "Switches proxy if media download or upload gets stuck (photos, videos, files)",
        },
        "media_stall_timeout_title": {
            "ru": "Время ожидания при зависании",
            "en": "Stall timeout duration",
        },
        "media_stall_timeout_sub": {
            "ru": "Через сколько секунд зависания медиа переключать прокси",
            "en": "Seconds of stalled media before switching proxy",
        },
        "quick_search_proxy": {
            "ru": "Быстрый поиск прокси",
            "en": "Quick Proxy Search",
        },
        "quick_search_in_progress": {
            "ru": "Поиск прокси уже выполняется...",
            "en": "Proxy search already in progress...",
        },
        "quick_search_searching": {
            "ru": "Быстрый поиск рабочего прокси...",
            "en": "Quick search for working proxy...",
        },
        "quick_search_success": {
            "ru": "Подключено: {0} ({1} ms)",
            "en": "Connected: {0} ({1} ms)",
        },
        "quick_search_none_found": {
            "ru": "Рабочих прокси не найдено",
            "en": "No working proxies found",
        },
        "media_stalled_switched": {
            "ru": "Зависла загрузка или отправка медиа. Переключено на следующий рабочий прокси",
            "en": "Media download or upload stalled. Switched to next working proxy",
        },
        "auto_scan_title": {
            "ru": "Авто-поиск прокси",
            "en": "Auto-search proxies",
        },
        "auto_scan_sub": {
            "ru": "Поиск и добавление рабочих прокси при запуске и переключении",
            "en": "Search and add working proxies on startup and auto-switch",
        },
        "auto_scan_added": {
            "ru": "Авто-поиск: добавлено {0} рабочих прокси в Telegram",
            "en": "Auto-search: added {0} working proxies to Telegram",
        },
        "auto_clean_dead_title": {
            "ru": "Авто-удаление нерабочих",
            "en": "Auto-remove dead proxies",
        },
        "auto_clean_dead_sub": {
            "ru": "Удаление неработающих прокси при запуске и переключении",
            "en": "Remove unreachable proxies on startup and auto-switch",
        },
        "auto_cleaned_dead": {
            "ru": "Авто-очистка: удалено {0} нерабочих (осталось {1})",
            "en": "Auto-clean: removed {0} dead proxies ({1} kept)",
        },
        "clean_aborted": {
            "ru": "Все прокси недоступны (нет сети?). Очистка отменена для защиты списка.",
            "en": "All proxies unreachable. Cleaning aborted to protect list.",
        },
        "clean_proxy_disabled": {
            "ru": "Прокси отключены в Telegram. Включите прокси перед очисткой.",
            "en": "Proxy is disabled in Telegram. Enable proxy before cleaning.",
        },
        "btn_connect": {
            "ru": "Подключить",
            "en": "Connect",
        },
        "btn_copy": {
            "ru": "Копировать",
            "en": "Copy",
        },
        "share_btn": {
            "ru": "Поделиться",
            "en": "Share",
        },
        "scan_in_progress": {
            "ru": "Сканирование уже выполняется...",
            "en": "Scan is already in progress...",
        },
        "scan_progress_title": {
            "ru": "Сканирование каналов...",
            "en": "Scanning channels...",
        },
        "scan_progress_msg": {
            "ru": "Канал {0}/{1}: @{2}\nПроверено сообщений: {3}\nНайдено прокси: {4}",
            "en": "Channel {0}/{1}: @{2}\nMessages checked: {3}\nFound proxies: {4}",
        },
        "scan_progress_ping": {
            "ru": "Проверка прокси: {0}/{1} проверено...",
            "en": "Checking proxies: {0}/{1} checked...",
        },
        "minimize": {
            "ru": "Свернуть",
            "en": "Minimize",
        },
        "scan_minimized": {
            "ru": "Сканирование продолжается в фоне",
            "en": "Scan continues in background",
        },
        "scan_cancelled": {
            "ru": "Сканирование отменено пользователем",
            "en": "Scan cancelled by user",
        },
        "no_channels": {
            "ru": "Укажите хотя бы один канал в настройках!",
            "en": "Please specify at least one channel in settings!",
        },
        "no_proxies_found": {
            "ru": "В сообщениях за выбранный период прокси не найдены.",
            "en": "No proxies found in messages for the selected period.",
        },
        "no_alive_proxies": {
            "ru": "Найдено ссылок: {0}, но ни один прокси не ответил.",
            "en": "Found {0} links, but none of the proxies responded.",
        },
        "scan_dialog_title": {
            "ru": "Сканирование завершено",
            "en": "Scan Complete",
        },
        "scan_dialog_msg": {
            "ru": "Каналов: {0}\nНайдено ссылок: {1}\nРабочих прокси: {2}\n\nСамый быстрый: {3} • {4}:{5} ({6} мс)",
            "en": "Channels: {0}\nLinks found: {1}\nWorking proxies: {2}\n\nFastest: {3} • {4}:{5} ({6} ms)",
        },
        "add_all_to_tg": {
            "ru": "Добавить все в Telegram",
            "en": "Add All to Telegram",
        },
        "copy_all_links": {
            "ru": "Скопировать ссылки",
            "en": "Copy Links",
        },
        "close": {
            "ru": "Закрыть",
            "en": "Close",
        },
        "copied_clipboard": {
            "ru": "Ссылки скопированы в буфер обмена!",
            "en": "Links copied to clipboard!",
        },
        "added_success": {
            "ru": "Добавлено {0} прокси в список Telegram!",
            "en": "Added {0} proxies to Telegram list!",
        },
        "one_added_success": {
            "ru": "Прокси успешно добавлен в Telegram!",
            "en": "Proxy added to Telegram!",
        },
        "connect": {
            "ru": "Подключить сейчас",
            "en": "Connect Now",
        },
        "add_one": {
            "ru": "Добавить в список Telegram",
            "en": "Add to Telegram List",
        },
        "copy_one": {
            "ru": "Скопировать ссылку",
            "en": "Copy Link",
        },
        "connected_success": {
            "ru": "Прокси успешно подключен!",
            "en": "Proxy successfully connected!",
        },
        "ping_ms": {
            "ru": "Пинг: {0} мс",
            "en": "Ping: {0} ms",
        },
        "clear_results": {
            "ru": "Очистить список результатов",
            "en": "Clear Results List",
        },
        "results_cleared": {
            "ru": "Результаты сканирования очищены",
            "en": "Scan results cleared",
        },
        "auto_finding_proxy": {
            "ru": "Поиск рабочего прокси...",
            "en": "Searching for working proxy...",
        },
        "auto_connected_saved": {
            "ru": "Автоподключение: подключен прокси {0}:{1} ({2} мс)",
            "en": "Auto-connect: connected to {0}:{1} ({2} ms)",
        },
        "auto_connected_found": {
            "ru": "Автоподключение: найден и подключен {0}:{1} ({2} мс)",
            "en": "Auto-connect: found and connected to {0}:{1} ({2} ms)",
        },
        "auto_connect_failed": {
            "ru": "Не удалось найти рабочий прокси для автоподключения",
            "en": "Could not find a working proxy for auto-connect",
        },
        "pick_channels": {
            "ru": "Выбрать каналы из подписок",
            "en": "Pick Channels from Subscriptions",
        },
        "pick_channels_sub": {
            "ru": "Открыть диалог выбора публичных каналов",
            "en": "Open public channel selector dialog",
        },
        "clear_channels": {
            "ru": "Очистить весь список каналов",
            "en": "Clear All Channels in List",
        },
        "channels_cleared": {
            "ru": "Список каналов очищен",
            "en": "Channels list cleared",
        },
        "channel_count_header": {
            "ru": "Добавленные каналы ({0})",
            "en": "Configured Channels ({0})",
        },
        "no_channels_in_list": {
            "ru": "Список каналов пуст. Добавьте ссылки или выберите из подписок.",
            "en": "No channels in list. Add usernames or pick from subscriptions.",
        },
        "channel_removed": {
            "ru": "Канал @{0} удален из списка",
            "en": "Channel @{0} removed from list",
        },
        "remove_channel_confirm": {
            "ru": "Удалить канал @{0} из списка сканирования?",
            "en": "Remove channel @{0} from scan list?",
        },
        "delete": {
            "ru": "Удалить",
            "en": "Delete",
        },
        "cancel": {
            "ru": "Отмена",
            "en": "Cancel",
        },
        "manage_channels_title": {
            "ru": "Управление каналами",
            "en": "Manage Channels",
        },
        "manage_channels_sub": {
            "ru": "Добавление, удаление каналов и тем форумов",
            "en": "Add, remove channels and forum topics",
        },
        "add_channel_title": {
            "ru": "Добавить канал или тему",
            "en": "Add Channel or Topic",
        },
        "add_channel_hint": {
            "ru": "Введите @канал, ссылку или @чат:тема (например @proxy, @chat:42, https://t.me/c/123/45):",
            "en": "Enter @channel, @chat:topic or link (e.g. @proxy, @chat:42):",
        },
        "add_btn": {
            "ru": "Добавить",
            "en": "Add",
        },
        "channel_added_success": {
            "ru": "Канал добавлен: {0}",
            "en": "Channel added: {0}",
        },
        "import_title": {
            "ru": "Импорт прокси в Telegram",
            "en": "Import Telegram Proxies",
        },
        "import_sub": {
            "ru": "Импорт из буфера обмена или .txt файла",
            "en": "Import from clipboard or .txt file",
        },
        "import_from_clip": {
            "ru": "Импортировать из буфера обмена",
            "en": "Import from Clipboard",
        },
        "import_from_file": {
            "ru": "Импортировать из файла (.txt)",
            "en": "Import from File (.txt)",
        },
        "no_proxies_in_clip": {
            "ru": "В буфере обмена не найдены прокси",
            "en": "No proxies found in clipboard",
        },
        "no_txt_files_found": {
            "ru": "В папке Загрузки не найдено .txt файлов с прокси",
            "en": "No .txt files found in Downloads",
        },
        "choose_file_to_import": {
            "ru": "Выберите файл для импорта:",
            "en": "Choose file to import:",
        },
        "imported_success": {
            "ru": "Успешно импортировано {0} прокси в Telegram!",
            "en": "Successfully imported {0} proxies to Telegram!",
        },
        "menu_proxy": {
            "ru": "Прокси",
            "en": "Proxies",
        },
        "no_proxies_in_message": {
            "ru": "В сообщении не найдены ссылки на прокси",
            "en": "No proxy links found in message",
        },
        "checking_msg_proxies": {
            "ru": "Найдено {0} ссылок на прокси, проверка доступности...",
            "en": "Found {0} proxy links, testing latency...",
        },
        "sponsors_header": {
            "ru": "Полезные каналы",
            "en": "Useful Channels",
        },
        "open_channel": {
            "ru": "Перейти в канал",
            "en": "Open Channel",
        },
        "depth_all": {
            "ru": "Все сообщения",
            "en": "All messages",
        },
        "depth_default": {
            "ru": "По умолчанию",
            "en": "Default",
        },
        "channel_depth_title": {
            "ru": "Глубина поиска",
            "en": "Search Depth",
        },
        "channel_action_depth": {
            "ru": "Глубина поиска",
            "en": "Search depth",
        },
        "channel_action_delete": {
            "ru": "Удалить канал",
            "en": "Delete channel",
        },
        "saved": {
            "ru": "Сохранено",
            "en": "Saved",
        },
        "offline_harvest_title": {
            "ru": "Собирать прокси про запас",
            "en": "Harvest Proxies for Offline",
        },
        "offline_harvest_sub": {
            "ru": "Собирать со всех каналов и хранить в плагине, даже при выключенном прокси в ТГ",
            "en": "Collect from all channels and store in plugin, even when TG proxy is OFF",
        },
        "offline_vault_title": {
            "ru": "Офлайн-запас плагина ({0})",
            "en": "Plugin Offline Reserve ({0})",
        },
        "offline_vault_sub": {
            "ru": "Проверенных: {0} • из постов: {1} • нажмите для действий",
            "en": "Verified: {0} • raw from posts: {1} • tap for options",
        },
        "offline_harvest_started": {
            "ru": "Собираю прокси со всех каналов в базу плагина...",
            "en": "Harvesting proxies from all channels into plugin reserve...",
        },
        "offline_harvest_done": {
            "ru": "Офлайн-запас обновлён: {0} пров. / {1} из постов",
            "en": "Offline reserve updated: {0} verified / {1} raw",
        },
        "offline_harvest_no_conn": {
            "ru": "Нет связи с Telegram — включите VPN или рабочий прокси для сбора с каналов",
            "en": "No Telegram connection — enable VPN or working proxy to harvest channels",
        },
        "offline_vault_empty": {
            "ru": "Офлайн-запас плагина пуст. Соберите прокси при наличии связи.",
            "en": "Offline reserve is empty. Harvest while connected first.",
        },
    }

    @classmethod
    def g(cls, key, *args):
        lang = "ru" if cls.is_ru() else "en"
        entry = cls.T.get(key, {})
        val = entry.get(lang, entry.get("en", key))
        if args:
            try:
                return val.format(*args)
            except Exception:
                return val
        return val


def _to_int(val):
    if val is None:
        return 0
    try:
        return int(val)
    except Exception:
        try:
            return int(str(val))
        except Exception:
            return 0


class Dex:
    def __init__(self, entry_class_name):
        self._class_name = entry_class_name
        self._class = None
        self._loaded = False
        self._method_cache = {}

    @property
    def loaded(self):
        return self._loaded

    def extract_and_load(self, script_path):
        try:
            clean_b64 = ""
            mem_payload = globals().get("_DEX_PAYLOAD")
            if mem_payload:
                clean_b64 = str(mem_payload).strip()
            else:
                with open(script_path, "r", encoding="utf-8") as f:
                    content = f.read()

                if ("# " + DEX_BEGIN) in content and ("# " + DEX_END) in content:
                    body = content.split("# " + DEX_BEGIN, 1)[1].split("# " + DEX_END, 1)[0]
                    if "_DEX_PAYLOAD" in body:
                        import ast
                        for node in ast.parse(body.strip()).body:
                            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "_DEX_PAYLOAD" for t in node.targets):
                                clean_b64 = ast.literal_eval(node.value) or ""
            if not clean_b64:
                log("Dex extract_and_load: payload is empty")
                return False

            compressed = base64.b64decode(clean_b64)
            dex_bytes = zlib.decompress(compressed)

            from java.nio import ByteBuffer
            bb = ByteBuffer.wrap(dex_bytes)

            ctx = ApplicationLoader.applicationContext
            p_loader = ctx.getClassLoader()
            InMemoryDexClassLoader = jclass("dalvik.system.InMemoryDexClassLoader")
            loader = InMemoryDexClassLoader(bb, p_loader)

            self._class = loader.loadClass(self._class_name)
            self._method_cache = {}
            try:
                m_load = self._class.getMethod("load")
                m_load.invoke(None)
            except Exception:
                pass
            self._loaded = True
            log(f"Dex loaded successfully: {self._class_name}")
            return True
        except Exception as e:
            log(f"Dex load error: {e}")
            return False

    def unload(self):
        if not self._loaded or not self._class:
            return
        try:
            m_unload = self._class.getMethod("unload")
            m_unload.invoke(None)
        except Exception:
            pass
        self._method_cache.clear()
        self._class = None
        self._loaded = False

    def call(self, method_name, *args):
        if not self._loaded or not self._class:
            return None
        try:
            key = (method_name, len(args))
            entry = self._method_cache.get(key)
            if entry is None:
                for m in self._class.getMethods():
                    if m.getName() == method_name and len(m.getParameterTypes()) == len(args):
                        pt_names = tuple(str(pt.getName()) for pt in m.getParameterTypes())
                        entry = (m, pt_names)
                        self._method_cache[key] = entry
                        break
            if entry is None:
                return None
            m, pt_names = entry
            coerced = []
            for pt_name, a in zip(pt_names, args):
                if pt_name in ("int", "java.lang.Integer"):
                    coerced.append(JInteger(_to_int(a)))
                elif pt_name in ("long", "java.lang.Long"):
                    coerced.append(JLong(_to_int(a)))
                elif pt_name in ("boolean", "java.lang.Boolean"):
                    coerced.append(JBoolean(bool(a)))
                elif pt_name == "java.lang.String":
                    coerced.append(JString(str(a)) if a is not None else None)
                else:
                    coerced.append(a)
            return m.invoke(None, *coerced)
        except Exception as e:
            log(f"Dex.call({method_name}) error: {e}")
        return None


dex = Dex(ENTRY_CLASS)


def _call_dex(method_name, *args):
    if dex.loaded:
        try:
            return dex.call(method_name, *args)
        except Exception as e:
            log(f"_call_dex({method_name}) error: {e}")
    return None


def _send_sync_request(req, timeout=12.0):
    event = threading.Event()
    res_box = [None, None]

    def _cb(resp, err):
        res_box[0] = resp
        res_box[1] = err
        event.set()

    try:
        send_request(req, RequestCallback(_cb))
        event.wait(timeout=timeout)
    except Exception as e:
        res_box[1] = str(e)
    return res_box[0], res_box[1]


def _is_fake_tls_secret(secret):
    s = str(secret or "").strip()
    if not s:
        return False
    sl = s.lower()
    if all(c in "0123456789abcdef" for c in sl):
        return sl.startswith("ee") and len(sl) > 34
    return len(s) >= 24 and s[0] == "7" and s[1] in "ghijklmnopqrstuv"


def _parse_proxy_link(raw_url):
    if not raw_url:
        return None
    raw = re.sub(r"[\u200b-\u200f\ufeff]", "", str(raw_url))
    raw = raw.strip().replace("&amp;", "&").strip("'\"<>`()[]{}.,;!?\u00bb\u201d\u2019")
    try:
        if raw.lower().startswith(("socks5://", "socks://")):
            parsed = urllib.parse.urlsplit(raw)
            host = parsed.hostname
            port = parsed.port
            if host and port:
                user = urllib.parse.unquote(parsed.username) if parsed.username else ""
                pwd = urllib.parse.unquote(parsed.password) if parsed.password else ""
                tg_url = f"tg://socks?server={host}&port={port}"
                if user:
                    tg_url += f"&user={urllib.parse.quote(user)}"
                if pwd:
                    tg_url += f"&pass={urllib.parse.quote(pwd)}"
                return {
                    "type": "SOCKS5",
                    "server": host,
                    "port": int(port),
                    "user": user,
                    "pass": pwd,
                    "secret": "",
                    "url": tg_url,
                    "link": tg_url,
                }
            return None

        norm = raw
        if norm.lower().startswith("tg:proxy"):
            norm = "tg://proxy" + norm[8:]
        elif norm.lower().startswith("tg:socks"):
            norm = "tg://socks" + norm[8:]
        elif norm.lower().startswith("tg:webproxy"):
            norm = "tg://webproxy" + norm[11:]
        elif norm.lower().startswith(("t.me/", "telegram.me/", "telegram.dog/")):
            norm = "https://" + norm

        parsed = urllib.parse.urlsplit(norm)
        path = parsed.path.lower()
        netloc = parsed.netloc.lower()
        query = urllib.parse.parse_qs(parsed.query)

        server = (query.get("server", [None])[0] or query.get("host", [None])[0] or "").strip()
        port_s = (query.get("port", [None])[0] or "").strip()
        # Preserve '+' in base64 secrets (parse_qs decodes '+' as space)
        secret = (query.get("secret", [""])[0] or "").strip().replace(" ", "+")
        user = query.get("user", [""])[0]
        pwd = query.get("pass", [""])[0]

        if not server:
            return None

        is_webproxy = ("webproxy" in path) or (netloc == "webproxy") or norm.lower().startswith(("tg://webproxy", "tg:webproxy"))

        if port_s:
            try:
                port = int(port_s)
            except ValueError:
                port = 443 if (is_webproxy or secret) else None
        else:
            if is_webproxy or secret:
                port = 443
            else:
                port = None

        if port is None or port <= 0 or port > 65535:
            return None

        if is_webproxy:
            srv_enc = urllib.parse.quote(server, safe="/")
            sec_enc = urllib.parse.quote(secret, safe="-_")
            if raw.lower().startswith("http"):
                tg_url = f"https://t.me/webproxy?server={srv_enc}&secret={sec_enc}"
                if port != 443:
                    tg_url += f"&port={port}"
            else:
                tg_url = f"tg://webproxy?server={srv_enc}&secret={sec_enc}"
                if port != 443:
                    tg_url += f"&port={port}"
            return {
                "type": "WebProxy",
                "server": server,
                "port": port,
                "secret": secret,
                "user": "",
                "pass": "",
                "url": tg_url,
                "link": tg_url,
            }

        is_mtproto = bool(secret) or ("proxy" in path) or (netloc == "proxy")
        if is_mtproto:
            if not secret:
                return None
            sec_enc = urllib.parse.quote(secret, safe="-_")
            tg_url = f"tg://proxy?server={server}&port={port}&secret={sec_enc}"
            return {
                "type": "MTProto",
                "server": server,
                "port": port,
                "secret": secret,
                "user": "",
                "pass": "",
                "url": tg_url,
                "link": tg_url,
            }
        else:
            tg_url = f"tg://socks?server={server}&port={port}"
            if user:
                tg_url += f"&user={urllib.parse.quote(user)}"
            if pwd:
                tg_url += f"&pass={urllib.parse.quote(pwd)}"
            return {
                "type": "SOCKS5",
                "server": server,
                "port": port,
                "secret": "",
                "user": user,
                "pass": pwd,
                "url": tg_url,
                "link": tg_url,
            }
    except Exception:
        return None


_PROXY_URL_RE = re.compile(
    r"(?:(?:https?://)?(?:t\.me/|telegram\.me/|telegram\.dog/)|tg://|tg:)(?:proxy|socks|webproxy)/?\?[^\s\"\'<>`()]+",
    re.IGNORECASE,
)


def _extract_proxy_candidates_from_message(msg):
    candidates = []
    seen = set()

    def _add_cand(p):
        if not p:
            return
        k = (p["type"], p["server"].lower(), p["port"], p["secret"])
        if k not in seen:
            seen.add(k)
            candidates.append(p)

    text = getattr(msg, "message", None) or ""

    reply_markup = getattr(msg, "reply_markup", None)
    if reply_markup is not None:
        rows = getattr(reply_markup, "rows", None)
        if rows is not None:
            for r in _iter_java_list(rows):
                buttons = getattr(r, "buttons", None)
                if buttons is not None:
                    for b in _iter_java_list(buttons):
                        b_url = getattr(b, "url", None)
                        if not b_url:
                            b_type = getattr(b, "type", None)
                            if b_type:
                                b_url = getattr(b_type, "url", None)
                        if b_url:
                            _add_cand(_parse_proxy_link(b_url))

    media = getattr(msg, "media", None)
    if media is not None:
        wp = getattr(media, "webpage", None)
        if wp is not None:
            wp_url = getattr(wp, "url", None)
            if wp_url:
                _add_cand(_parse_proxy_link(wp_url))

    entities = getattr(msg, "entities", None)
    if entities is not None:
        for ent in _iter_java_list(entities):
            ent_url = getattr(ent, "url", None)
            if ent_url:
                _add_cand(_parse_proxy_link(ent_url))
            cls_name = getattr(getattr(ent, "__class__", None), "__name__", "")
            if ("messageEntityUrl" in cls_name or "messageEntityTextUrl" in cls_name) and text:
                offset = getattr(ent, "offset", 0)
                length = getattr(ent, "length", 0)
                if length > 0 and offset >= 0 and (offset + length) <= len(text):
                    _add_cand(_parse_proxy_link(text[offset : offset + length]))

    if text:
        clean_text = text.replace("&amp;", "&")
        for m in _PROXY_URL_RE.finditer(clean_text):
            _add_cand(_parse_proxy_link(m.group(0)))

        socks_matches = re.finditer(r"socks5?://[^\s\"\'<>`()]+", clean_text, re.IGNORECASE)
        for m in socks_matches:
            _add_cand(_parse_proxy_link(m.group(0)))

        for line in clean_text.splitlines():
            ln = line.strip()
            if not ln or "://" in ln or " " in ln:
                continue
            parts = ln.split(":")
            if len(parts) == 3:
                srv = parts[0].strip()
                prt_s = parts[1].strip()
                sec = parts[2].strip()
                if "." in srv and prt_s.isdigit() and len(sec) >= 16:
                    prt = int(prt_s)
                    if 1 <= prt <= 65535 and (
                        all(ch in "0123456789abcdefABCDEF" for ch in sec)
                        or (len(sec) >= 24 and sec[0] == "7")
                    ):
                        tg_url = f"tg://proxy?server={srv}&port={prt}&secret={urllib.parse.quote(sec, safe='-_')}"
                        _add_cand({
                            "type": "MTProto",
                            "server": srv,
                            "port": prt,
                            "secret": sec,
                            "user": "",
                            "pass": "",
                            "url": tg_url,
                            "link": tg_url,
                        })

    return candidates


def _extract_proxies_from_raw_text(text):
    if not text:
        return []
    text = text.replace("&amp;", "&")
    candidates = []
    seen = set()

    for m in _PROXY_URL_RE.finditer(text):
        p = _parse_proxy_link(m.group(0))
        if p:
            k = (p["type"], p["server"].lower(), p["port"], p["secret"])
            if k not in seen:
                seen.add(k)
                candidates.append(p)

    socks_matches = re.finditer(r"socks5?://[^\s\"\'<>`()]+", text, re.IGNORECASE)
    for m in socks_matches:
        p = _parse_proxy_link(m.group(0))
        if p:
            k = (p["type"], p["server"].lower(), p["port"], p["secret"])
            if k not in seen:
                seen.add(k)
                candidates.append(p)

    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue
        if "://" in line:
            continue
        parts = line.split(":")
        if len(parts) >= 2:
            srv = parts[0].strip()
            prt_str = parts[1].strip()
            if not srv or not prt_str.isdigit():
                continue
            prt = int(prt_str)
            if not (1 <= prt <= 65535):
                continue

            if len(parts) == 3:
                sec = parts[2].strip()
                k = ("MTProto", srv.lower(), prt, sec)
                if k not in seen:
                    seen.add(k)
                    tg_url = f"tg://proxy?server={srv}&port={prt}&secret={urllib.parse.quote(sec, safe='-_')}"
                    candidates.append({
                        "type": "MTProto",
                        "server": srv,
                        "port": prt,
                        "secret": sec,
                        "user": "",
                        "pass": "",
                        "url": tg_url,
                        "link": tg_url,
                    })
            elif len(parts) == 4:
                u = parts[2].strip()
                pwd = parts[3].strip()
                k = ("SOCKS5", srv.lower(), prt, "")
                if k not in seen:
                    seen.add(k)
                    tg_url = f"tg://socks?server={srv}&port={prt}&user={urllib.parse.quote(u)}&pass={urllib.parse.quote(pwd)}"
                    candidates.append({
                        "type": "SOCKS5",
                        "server": srv,
                        "port": prt,
                        "secret": "",
                        "user": u,
                        "pass": pwd,
                        "url": tg_url,
                        "link": tg_url,
                    })
            elif len(parts) == 2:
                k = ("SOCKS5", srv.lower(), prt, "")
                if k not in seen:
                    seen.add(k)
                    tg_url = f"tg://socks?server={srv}&port={prt}"
                    candidates.append({
                        "type": "SOCKS5",
                        "server": srv,
                        "port": prt,
                        "secret": "",
                        "user": "",
                        "pass": "",
                        "url": tg_url,
                        "link": tg_url,
                    })

    return candidates


def _parse_channel_token(raw, default_flag=1):
    flag = default_flag
    if isinstance(raw, dict):
        flag = raw.get("flag", default_flag)
        raw = raw.get("url") or raw.get("chat") or ""
    raw = str(raw).strip()
    if not raw:
        return None

    res = None
    if re.match(r"^https?://", raw, re.IGNORECASE) and not re.match(r"^https?://(?:t\.me|telegram\.me)/", raw, re.IGNORECASE):
        norm_url = raw
        m_gh = re.match(r"^https?://github\.com/([^/]+/[^/]+)/blob/(.+)$", norm_url, re.IGNORECASE)
        if m_gh:
            norm_url = f"https://raw.githubusercontent.com/{m_gh.group(1)}/{m_gh.group(2)}"
        try:
            parsed = urllib.parse.urlparse(norm_url)
            short_path = (parsed.path or "").strip("/")
            if len(short_path) > 26:
                short_path = "..." + short_path[-24:]
            disp = f"{parsed.netloc}/{short_path}" if short_path else f"{parsed.netloc}"
        except Exception:
            disp = f"{norm_url[:36]}"
        res = {
            "chat": norm_url,
            "topic_id": None,
            "type": "url",
            "display": disp,
        }
    else:
        m_c = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me)/c/(\d+)/(\d+)", raw, re.IGNORECASE)
        if m_c:
            cid = int(m_c.group(1))
            tid = int(m_c.group(2))
            clean_chat = str(-1000000000000 - cid if cid < 1000000000000 else -cid)
            res = {
                "chat": clean_chat,
                "topic_id": tid,
                "display": f"ID:{cid} (тема #{tid})",
            }
        else:
            m_pub = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me)/([^/?#]+)/(\d+)", raw, re.IGNORECASE)
            if m_pub and m_pub.group(1).lower() not in ("proxy", "socks", "joinchat", "addstickers", "c"):
                ch = m_pub.group(1).lstrip("@")
                tid = int(m_pub.group(2))
                res = {
                    "chat": ch,
                    "topic_id": tid,
                    "display": f"@{ch} (тема #{tid})",
                }
            elif ":" in raw:
                parts = raw.split(":", 1)
                ch = parts[0].strip().lstrip("@")
                try:
                    tid = int(parts[1].strip())
                    res = {
                        "chat": ch,
                        "topic_id": tid,
                        "display": f"@{ch} (тема #{tid})" if not ch.startswith("-") else f"ID:{ch} (тема #{tid})",
                    }
                except ValueError:
                    pass
            elif "/" in raw and not raw.startswith("http"):
                parts = raw.split("/", 1)
                ch = parts[0].strip().lstrip("@")
                try:
                    tid = int(parts[1].strip())
                    res = {
                        "chat": ch,
                        "topic_id": tid,
                        "display": f"@{ch} (тема #{tid})" if not ch.startswith("-") else f"ID:{ch} (тема #{tid})",
                    }
                except ValueError:
                    pass

            if not res:
                m_simple = re.match(r"^(?:https?://)?(?:t\.me|telegram\.me)/(?:joinchat/|\+)?([a-zA-Z0-9_+]+)", raw, re.IGNORECASE)
                if m_simple:
                    ch = m_simple.group(1).lstrip("+")
                else:
                    ch = raw.lstrip("@").strip()

                if not ch:
                    return None

                res = {
                    "chat": ch,
                    "topic_id": None,
                    "display": f"@{ch}" if not ch.startswith("-") else f"ID: {ch}",
                }

    try:
        res["flag"] = int(flag)
    except Exception:
        res["flag"] = 1
    return res


def _fetch_url_proxy_candidates(url, display_name=""):
    text = ""
    try:
        if dex.loaded:
            res = dex.call("httpGet", str(url))
            if res:
                text = str(res)
    except Exception:
        pass
    if not text:
        try:
            import urllib.request
            req = urllib.request.Request(str(url), headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw_bytes = resp.read(1024 * 1024)
                text = raw_bytes.decode("utf-8", errors="ignore")
        except Exception as e:
            log(f"fetch_url_proxy_candidates err for {url}: {e}")
    if not text:
        return []
    cands = _extract_proxies_from_raw_text(text)
    for p in cands:
        p["source"] = display_name or str(url)
    return cands


def _py_add_proxy(link):
    if dex.loaded:
        res = dex.call("pyAddProxy", link)
        if res is not None:
            return bool(res)
    try:
        from android.net import Uri
        from org.telegram.utils.proxy import ProxySettings
        from com.exteragram.messenger.proxy import ProxyController

        uri = Uri.parse(link)
        settings = ProxySettings.fromUri(uri)
        if settings is not None and settings.isValid():
            pi_class = jclass("org.telegram.messenger.SharedConfig$ProxyInfo")
            proxy_info = pi_class(settings)
            pc = ProxyController.getInstance()
            pc.addProxy(proxy_info)
            pc.saveProxyList()
            return True
    except Exception as e:
        log(f"proxy_manager add_proxy error: {e}")
    return False


def _py_apply_proxy(link):
    if dex.loaded:
        res = dex.call("pyApplyProxy", link)
        if res is not None:
            return bool(res)
    try:
        from android.net import Uri
        from org.telegram.utils.proxy import ProxySettings
        from com.exteragram.messenger.proxy import ProxyController

        uri = Uri.parse(link)
        settings = ProxySettings.fromUri(uri)
        if settings is not None and settings.isValid():
            pi_class = jclass("org.telegram.messenger.SharedConfig$ProxyInfo")
            proxy_info = pi_class(settings)
            pc = ProxyController.getInstance()
            added = pc.addProxy(proxy_info)
            pc.setCurrentProxy(added if added is not None else proxy_info)
            pc.saveProxyList()
            ConnectionsManager.setProxySettings(True, settings)
            return True
    except Exception as e:
        log(f"proxy_manager apply_proxy error: {e}")
    return False


def _python_batch_check(candidates_list, timeout_ms=3000):
    import socket as _sock
    from concurrent.futures import ThreadPoolExecutor, as_completed

    timeout_sec = max(2.0, float(timeout_ms) / 1000.0)

    def _check_one(item):
        try:
            srv = str(item.get("server") or "").strip()
            if "/" in srv:
                srv = srv.split("/", 1)[0]
            prt = int(item.get("port") or 0)
            ptype = str(item.get("type") or "MTProto")
            if prt <= 0 and ptype.lower() == "webproxy":
                prt = 443
            if not srv or prt <= 0:
                return None
            t0 = time.time()
            s = _sock.create_connection((srv, prt), timeout=timeout_sec)
            try:
                s.settimeout(timeout_sec)
                if ptype.upper() == "SOCKS5":
                    s.sendall(b"\x05\x02\x00\x02")
                    resp = s.recv(2)
                    if len(resp) < 2 or resp[0] != 5 or resp[1] == 0xFF:
                        return None
                ping = max(1, int((time.time() - t0) * 1000))
                out = dict(item)
                out["ping"] = ping
                return out
            finally:
                try:
                    s.close()
                except Exception:
                    pass
        except Exception:
            return None

    alive = []
    if not candidates_list:
        return alive
    workers = min(32, max(2, len(candidates_list)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_check_one, item) for item in candidates_list]
        for f in as_completed(futs):
            try:
                res = f.result()
                if res is not None:
                    alive.append(res)
            except Exception:
                pass
    alive.sort(key=lambda x: x.get("ping", 999999))
    return alive


def _batch_check_candidates(candidates_list, timeout_ms=3000):
    if not candidates_list:
        return []
    if not dex.loaded:
        dex.extract_and_load(__file__)
    if dex.loaded:
        try:
            res_str = dex.call("pyBatchCheck", json.dumps(candidates_list), timeout_ms)
            if res_str is not None:
                parsed = json.loads(str(res_str))
                if isinstance(parsed, list):
                    return parsed
        except Exception as e:
            log(f"dex pyBatchCheck error: {e}")
    else:
        log("dex not loaded in _batch_check_candidates")
    return []


# ============================================================
# MaxExteraPlugins Shared Author & Channel Subscription Module
# ============================================================
class AuthorChannelHelper:
    GLOBAL_PREFS_NAME = "max_extera_plugins_global"
    HINT_TAG = "mep_sub_hint_cell"

    DEFAULT_LINKS = {
        "channel_username": "MaxExteraPlugins",
        "channel_url": "https://t.me/MaxExteraPlugins",
        "header": {"ru": "MaxExteraPlugins", "en": "MaxExteraPlugins"},
        "buttons": [
            {"title": {"ru": "Канал автора", "en": "Author's Channel"}, "icon": "msg_channel", "url": "https://t.me/MaxExteraPlugins"},
            {"title": {"ru": "Сообщить о баге", "en": "Report a bug"}, "icon": "msg_help", "url": "https://t.me/MaxExteraBot"}
        ]
    }

    _TEXTS = {
        "hint_title": {"ru": "MaxExteraPlugins", "en": "MaxExteraPlugins"},
        "hint_subtitle": {
            "ru": "Вы используете наши плагины — будем рады подписке!",
            "en": "You use our plugins — we'd appreciate your subscription!"
        },
        "settings_channel": {"ru": "Канал автора", "en": "Author's Channel"},
        "settings_bug_report": {"ru": "Сообщить о баге", "en": "Report a bug"}
    }

    @classmethod
    def is_ru(cls) -> bool:
        try:
            from org.telegram.messenger import LocaleController
            lang = str(LocaleController.getInstance().getCurrentLocale().getLanguage() or "").lower()
            return lang in ("ru", "be", "uk", "kk")
        except Exception:
            return True

    @classmethod
    def tr(cls, key: str) -> str:
        entry = cls._TEXTS.get(key, {})
        return entry.get("ru" if cls.is_ru() else "en", entry.get("en", key))

    def __init__(self, plugin, icon_sticker=None):
        self.plugin = plugin
        self.icon_sticker = icon_sticker or getattr(plugin, "__icon__", "MaxExteraPluginsStickers/1")
        self._stopped = False
        self._not_sub_verified = False
        self._recheck_on_resume = False
        self._dialogs_hooks = []

    def _get_global_prefs(self):
        try:
            from org.telegram.messenger import ApplicationLoader
            ctx = ApplicationLoader.applicationContext
            if ctx is not None:
                return ctx.getSharedPreferences(self.GLOBAL_PREFS_NAME, 0)
        except Exception:
            pass
        return None

    def _get_g_bool(self, key: str, default: bool = False) -> bool:
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return bool(prefs.getBoolean(key, default))
        except Exception:
            pass
        return default

    def _set_g_bool(self, key: str, val: bool):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putBoolean(key, bool(val)).apply()
        except Exception:
            pass

    def _get_g_long(self, key: str, default: int = 0) -> int:
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return int(prefs.getLong(key, int(default)))
        except Exception:
            pass
        return int(default)

    def _set_g_long(self, key: str, val: int):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putLong(key, int(val)).apply()
        except Exception:
            pass

    def _get_g_str(self, key: str, default=None):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                return prefs.getString(key, default)
        except Exception:
            pass
        return default

    def _set_g_str(self, key: str, val: str):
        try:
            prefs = self._get_global_prefs()
            if prefs is not None:
                prefs.edit().putString(key, str(val)).apply()
        except Exception:
            pass

    def _is_globally_dismissed(self) -> bool:
        if self._get_g_bool("sub_card_dismissed", False):
            return True
        try:
            if bool(self.plugin.get_setting("never_show_sub_prompt", False)):
                self._set_g_bool("sub_card_dismissed", True)
                return True
        except Exception:
            pass
        return False

    def _is_globally_subscribed(self) -> bool:
        if self._get_g_bool("sub_was_subscribed", False):
            return True
        try:
            if bool(self.plugin.get_setting("was_subscribed", False)):
                self._set_g_bool("sub_was_subscribed", True)
                return True
        except Exception:
            pass
        return False

    def on_load(self):
        self._stopped = False
        self._not_sub_verified = False
        self._recheck_on_resume = False
        if not self._is_globally_dismissed() and not self._is_globally_subscribed():
            self._ensure_channel_resolved_async()
            self._install_dialogs_hooks()
            self._check_initial_subscription_flow()

    def on_event(self, event_type):
        try:
            if self._stopped or not self._recheck_on_resume:
                return
            if self._is_globally_dismissed() or self._is_globally_subscribed():
                self._recheck_on_resume = False
                self._hide_hint_now()
                return
            name = str(event_type).upper()
            if name.endswith("START") or name.endswith("RESUME"):
                self._recheck_on_resume = False
                def _bg_check():
                    try:
                        if self._stopped:
                            return
                        if self.is_subscribed():
                            self._set_g_bool("sub_was_subscribed", True)
                            try:
                                self.plugin.set_setting("was_subscribed", True)
                            except Exception:
                                pass
                            self._not_sub_verified = False
                            self._hide_hint_now()
                    except Exception:
                        pass
                from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
                run_on_queue(_bg_check, EXTERNAL_NETWORK_QUEUE)
        except Exception:
            pass

    def on_unload(self):
        self._stopped = True
        self._unhook_dialogs()

    def is_allowed(self) -> bool:
        return True

    def _get_links(self) -> dict:
        return self.DEFAULT_LINKS

    def _ensure_channel_resolved_async(self):
        def worker():
            try:
                if self._stopped:
                    return
                cid = self._get_g_long("resolved_channel_id", 0) or int(self.plugin.get_setting("resolved_channel_id", 0) or 0)
                if not cid:
                    links = self._get_links()
                    self._resolve_channel_in_telegram(links.get("channel_username", "MaxExteraPlugins"))
            except Exception:
                pass
        from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
        run_on_queue(worker, EXTERNAL_NETWORK_QUEUE)

    def _open_url(self, url: str, view=None):
        try:
            from org.telegram.messenger.browser import Browser
            from org.telegram.messenger import ApplicationLoader
            from client_utils import get_last_fragment
            ctx = None
            if view is not None:
                ctx = view.getContext()
            if ctx is None:
                frag = get_last_fragment()
                if frag is not None:
                    ctx = frag.getParentActivity()
            if ctx is None:
                ctx = ApplicationLoader.applicationContext
            Browser.openUrl(ctx, url)
        except Exception:
            pass

    def _resolve_channel_in_telegram(self, username: str):
        try:
            from org.telegram.messenger import UserConfig, MessagesController
            from org.telegram.tgnet import TLRPC, ConnectionsManager
            from client_utils import RequestCallback
            clean_user = str(username or "").lstrip("@")
            if not clean_user:
                return
            acc = int(UserConfig.selectedAccount)
            mc = MessagesController.getInstance(acc)
            if not mc:
                return
            req = _tl_new_compat("org.telegram.tlgen.TLMethod_contacts_resolveUsername", "org.telegram.tgnet.TLRPC$TL_contacts_resolveUsername")
            req.username = clean_user
            helper_ref = self
            def _on_resolved(response, error):
                try:
                    if helper_ref._stopped or error is not None or response is None:
                        return
                    chats = getattr(response, "chats", None)
                    if chats is not None and chats.size() > 0:
                        try:
                            MessagesController.getInstance(acc).putChats(chats, False)
                        except Exception:
                            pass
                        c = chats.get(0)
                        cid = int(getattr(c, "id", 0) or 0)
                        if cid > 0:
                            helper_ref._set_g_long("resolved_channel_id", cid)
                            try:
                                helper_ref.plugin.set_setting("resolved_channel_id", cid)
                            except Exception:
                                pass
                except Exception:
                    pass
            ConnectionsManager.getInstance(acc).sendRequest(req, RequestCallback(_on_resolved, acc))
        except Exception:
            pass

    def is_subscribed(self) -> bool:
        try:
            from org.telegram.messenger import UserConfig, MessagesController, MessagesStorage
            from java.lang import Long as JLong
            links = self._get_links()
            target = str(links.get("channel_username", "MaxExteraPlugins") or "MaxExteraPlugins").lower().lstrip("@")
            saved_cid = self._get_g_long("resolved_channel_id", 0) or int(self.plugin.get_setting("resolved_channel_id", 0) or 0)

            for acc in range(UserConfig.MAX_ACCOUNT_COUNT):
                try:
                    uconf = UserConfig.getInstance(acc)
                    if not uconf.isClientActivated():
                        continue

                    mc = MessagesController.getInstance(acc)
                    storage = MessagesStorage.getInstance(acc)

                    # 1. In-memory check by resolved_channel_id
                    if saved_cid and mc is not None:
                        try:
                            c = mc.getChat(JLong(saved_cid))
                            if c is not None:
                                left = bool(getattr(c, "left", True))
                                kicked = bool(getattr(c, "kicked", False))
                                if not left and not kicked:
                                    return True
                        except Exception:
                            pass

                    # 2. In-memory check by username
                    if mc is not None:
                        try:
                            chat = mc.getUserOrChat(target)
                            if chat is not None:
                                cid = int(getattr(chat, "id", 0) or 0)
                                if cid and not saved_cid:
                                    saved_cid = cid
                                    self._set_g_long("resolved_channel_id", cid)
                                    try:
                                        self.plugin.set_setting("resolved_channel_id", cid)
                                    except Exception:
                                        pass
                                left = bool(getattr(chat, "left", True))
                                kicked = bool(getattr(chat, "kicked", False))
                                if not left and not kicked:
                                    return True
                        except Exception:
                            pass

                    # 3. In-memory dialogs check
                    if mc is not None:
                        try:
                            dialog_lists = []
                            d_chan = getattr(mc, "dialogsChannelsOnly", None)
                            if d_chan is not None and d_chan.size() > 0:
                                dialog_lists.append(d_chan)
                            d_all = mc.getAllDialogs() if hasattr(mc, "getAllDialogs") else getattr(mc, "allDialogs", None)
                            if d_all is not None and d_all.size() > 0:
                                dialog_lists.append(d_all)

                            for d_list in dialog_lists:
                                limit = min(d_list.size(), 300)
                                for i in range(limit):
                                    d = d_list.get(i)
                                    did = getattr(d, "id", 0)
                                    if did < 0:
                                        cid = -did
                                        if saved_cid and cid == saved_cid:
                                            c = mc.getChat(JLong(cid))
                                            if c is not None:
                                                left = bool(getattr(c, "left", True))
                                                kicked = bool(getattr(c, "kicked", False))
                                                if not left and not kicked:
                                                    return True
                                        else:
                                            c = mc.getChat(JLong(cid))
                                            if c is not None:
                                                uname = str(getattr(c, "username", "") or "").lower()
                                                if uname == target:
                                                    if not saved_cid:
                                                        saved_cid = cid
                                                        self._set_g_long("resolved_channel_id", cid)
                                                        try:
                                                            self.plugin.set_setting("resolved_channel_id", cid)
                                                        except Exception:
                                                            pass
                                                    left = bool(getattr(c, "left", True))
                                                    kicked = bool(getattr(c, "kicked", False))
                                                    if not left and not kicked:
                                                        return True
                        except Exception:
                            pass

                    # 4. Storage check (SQLite on disk)
                    if storage is not None and saved_cid:
                        try:
                            if storage.containsLocalDialog(JLong(-saved_cid)):
                                c_sync = storage.getChatSync(JLong(saved_cid))
                                if c_sync is not None:
                                    left = bool(getattr(c_sync, "left", True))
                                    kicked = bool(getattr(c_sync, "kicked", False))
                                    if not left and not kicked:
                                        return True
                                else:
                                    return True
                        except Exception:
                            pass

                        try:
                            db = storage.getDatabase()
                            if db is not None:
                                cur = db.queryFinalized("SELECT did FROM dialogs WHERE did = ?", [JLong(-saved_cid)])
                                if cur is not None:
                                    has_row = bool(cur.next())
                                    cur.dispose()
                                    if has_row:
                                        return True
                        except Exception:
                            pass
                except Exception:
                    pass
        except Exception:
            pass
        return False

    def _build_author_items(self):
        from ui.settings import Header, Text
        links = self._get_links()
        buttons_config = links.get("buttons")

        author_items = []
        if isinstance(buttons_config, list):
            for btn in buttons_config:
                if not isinstance(btn, dict):
                    continue
                raw_url = btn.get("url")
                if isinstance(raw_url, dict):
                    keys = [
                        getattr(self.plugin, "id", None),
                        globals().get("__id__", None),
                        globals().get("__name__", None),
                        self.plugin.__class__.__name__
                    ]
                    keys += [k.lower() for k in keys if isinstance(k, str)]
                    resolved_url = ""
                    for k in keys:
                        if k and k in raw_url:
                            resolved_url = str(raw_url[k] or "").strip()
                            if resolved_url:
                                break
                    url = resolved_url
                elif isinstance(raw_url, str):
                    url = raw_url.strip()
                else:
                    url = ""

                if not url:
                    continue

                title_data = btn.get("title")
                if isinstance(title_data, dict):
                    title = title_data.get("ru" if self.is_ru() else "en") or title_data.get("en") or title_data.get("ru") or ""
                elif isinstance(title_data, str) and title_data:
                    title = title_data
                else:
                    title = btn.get("title_ru" if self.is_ru() else "title_en") or btn.get("title_ru") or btn.get("title_en") or ""

                if not title:
                    continue
                icon = str(btn.get("icon") or "msg_channel").strip()

                def make_click(u):
                    return lambda v=None: self._open_url(u, v)

                author_items.append(Text(text=title, icon=icon, on_click=make_click(url)))
        else:
            for k, text_key, icon_name in [
                ("channel_url", "settings_channel", "msg_channel"),
                ("bug_report_url", "settings_bug_report", "msg_help")
            ]:
                u = str(links.get(k) or "").strip()
                if u:
                    author_items.append(Text(text=self.tr(text_key), icon=icon_name, on_click=lambda v=None, target_u=u: self._open_url(target_u, v)))

        hdr = links.get("header") or "MaxExteraPlugins"
        if isinstance(hdr, dict):
            hdr_text = hdr.get("ru" if self.is_ru() else "en") or hdr.get("ru") or hdr.get("en") or "MaxExteraPlugins"
        else:
            hdr_text = str(hdr)
        return hdr_text, author_items

    def append_settings(self, original_items=None) -> list:
        from ui.settings import Header, Divider

        if original_items and any(getattr(x, "text", "") == "MaxExteraPlugins" for x in original_items if type(x).__name__ == "Header"):
            return original_items

        hdr_text, author_items = self._build_author_items()
        res = list(original_items) if original_items else []
        if author_items:
            if res and type(res[-1]).__name__ != "Divider":
                res.append(Divider())
            res.append(Header(text=hdr_text))
            res.extend(author_items)
        return res

    def prepend_settings(self, original_items=None) -> list:
        return self.append_settings(original_items)

    def _is_main_dialogs_screen(self, fragment) -> bool:
        try:
            if fragment is None:
                return False
            if str(fragment.getClass().getName()) != "org.telegram.ui.DialogsActivity":
                return False
            from hook_utils import get_private_field
            try:
                fid = get_private_field(fragment, "folderId")
                if fid is not None and int(fid) != 0:
                    return False
            except Exception:
                pass
            try:
                only_sel = get_private_field(fragment, "onlySelect")
                if bool(only_sel):
                    return False
            except Exception:
                pass
            return True
        except Exception:
            return False

    def _get_current_dialogs_fragment(self):
        try:
            from java import jclass
            LaunchActivity = jclass("org.telegram.ui.LaunchActivity")
            if hasattr(LaunchActivity, "getLastFragmentIncludeMainTabs"):
                f = LaunchActivity.getLastFragmentIncludeMainTabs()
                if f is not None and self._is_main_dialogs_screen(f):
                    return f
        except Exception:
            pass
        try:
            from client_utils import get_last_fragment
            f = get_last_fragment()
            if f is not None and self._is_main_dialogs_screen(f):
                return f
        except Exception:
            pass
        return None

    def _install_dialogs_hooks(self):
        if self._dialogs_hooks:
            return
        try:
            from hook_utils import find_class
            from base_plugin import MethodHook
            hook_all = getattr(self.plugin, "hook_all_methods", None)
            if hook_all is None:
                return
            dialogs_clazz = find_class("org.telegram.ui.DialogsActivity")
            if dialogs_clazz is None:
                return
            helper_ref = self

            class _MepDialogsHook(MethodHook):
                def after_hooked_method(self, param):
                    try:
                        if helper_ref._stopped or not helper_ref._not_sub_verified:
                            return
                        if helper_ref._is_globally_dismissed() or helper_ref._is_globally_subscribed():
                            helper_ref._hide_hint_on_fragment(param.thisObject)
                            return
                        helper_ref._show_hint_on_fragment(param.thisObject)
                    except Exception:
                        pass

            h_cls = _MepDialogsHook()
            for mname in ("onResume", "onBecomeFullyVisible"):
                try:
                    uh = hook_all(dialogs_clazz, mname, h_cls)
                    if uh is not None:
                        if isinstance(uh, (list, tuple, set)):
                            self._dialogs_hooks.extend([h for h in uh if h is not None])
                        else:
                            self._dialogs_hooks.append(uh)
                except Exception:
                    pass
        except Exception:
            pass

    def _unhook_dialogs(self):
        unhook = getattr(self.plugin, "unhook_method", None)
        if unhook is not None:
            for h in self._dialogs_hooks:
                try:
                    unhook(h)
                except Exception:
                    pass
        self._dialogs_hooks = []

    def _dismiss_hint_forever(self, top_panel, cell):
        self._set_g_bool("sub_card_dismissed", True)
        self._not_sub_verified = False
        self._recheck_on_resume = False
        self._unhook_dialogs()
        try:
            from android.view import View
            if top_panel is not None and cell is not None:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, False)
                else:
                    cell.setVisibility(View.GONE)
        except Exception:
            pass

    def _hide_hint_on_fragment(self, fragment):
        try:
            if fragment is None:
                return
            from hook_utils import get_private_field
            from android.view import View
            top_panel = get_private_field(fragment, "topPanelLayout")
            if top_panel is None:
                return
            cell = top_panel.findViewWithTag(self.HINT_TAG)
            if cell is not None:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, False)
                else:
                    cell.setVisibility(View.GONE)
        except Exception:
            pass

    def _hide_hint_now(self):
        def _ui():
            try:
                self._hide_hint_on_fragment(self._get_current_dialogs_fragment())
            except Exception:
                pass
        try:
            from android_utils import run_on_ui_thread
            run_on_ui_thread(_ui)
        except Exception:
            pass

    def _show_hint_on_fragment(self, fragment):
        try:
            if self._stopped or not self._is_main_dialogs_screen(fragment):
                return
            if self._is_globally_dismissed() or self._is_globally_subscribed():
                self._hide_hint_on_fragment(fragment)
                return
            from hook_utils import get_private_field
            from android.view import View
            top_panel = get_private_field(fragment, "topPanelLayout")
            if top_panel is None:
                return

            cell = None
            try:
                cell = top_panel.findViewWithTag(self.HINT_TAG)
            except Exception:
                cell = None

            if cell is not None:
                try:
                    if cell.getVisibility() == View.VISIBLE:
                        return
                except Exception:
                    pass

            if cell is None:
                from hook_utils import find_class
                from android_utils import OnClickListener
                hint_cls = find_class("org.telegram.ui.Cells.DialogsHintCell")
                if hint_cls is None:
                    return
                ctx = top_panel.getContext()
                if ctx is None:
                    return
                cell = hint_cls(ctx)
                try:
                    cell.setTag(self.HINT_TAG)
                except Exception:
                    pass
                try:
                    from org.telegram.ui.ActionBar import Theme
                    cell.setBackground(Theme.getSelectorDrawable(False))
                except Exception:
                    pass
                top_panel.addView(cell)

            title = self.tr("hint_title")
            sub = self.tr("hint_subtitle")
            try:
                cell.setText(title, sub, False, False)
            except Exception:
                try:
                    cell.setText(title, sub)
                except Exception:
                    pass

            from android_utils import OnClickListener
            links = self._get_links()
            url = str(links.get("channel_url") or "https://t.me/MaxExteraPlugins")

            def _on_click(v):
                self._recheck_on_resume = True
                self._open_url(url, v)

            def _on_close(v):
                self._dismiss_hint_forever(top_panel, cell)

            cell.setOnClickListener(OnClickListener(_on_click))
            try:
                cell.setOnCloseListener(OnClickListener(_on_close))
            except Exception:
                pass
            try:
                cell.updateColors()
            except Exception:
                pass
            try:
                if hasattr(top_panel, "setViewVisible"):
                    top_panel.setViewVisible(cell, True)
                else:
                    cell.setVisibility(View.VISIBLE)
            except Exception:
                pass
        except Exception:
            pass

    def _check_initial_subscription_flow(self):
        def flow():
            try:
                if self._stopped or self._is_globally_dismissed() or self._is_globally_subscribed():
                    return
                if self.is_subscribed():
                    self._set_g_bool("sub_was_subscribed", True)
                    try:
                        self.plugin.set_setting("was_subscribed", True)
                    except Exception:
                        pass
                    self._unhook_dialogs()
                    return
                if self._stopped or self._is_globally_dismissed():
                    return
                self._not_sub_verified = True
                def _ui():
                    try:
                        if self._stopped or self._is_globally_dismissed() or self._is_globally_subscribed():
                            return
                        frag = self._get_current_dialogs_fragment()
                        if frag is not None:
                            self._show_hint_on_fragment(frag)
                    except Exception:
                        pass
                from android_utils import run_on_ui_thread
                run_on_ui_thread(_ui)
            except Exception:
                pass
        from client_utils import run_on_queue, EXTERNAL_NETWORK_QUEUE
        run_on_queue(flow, EXTERNAL_NETWORK_QUEUE, 1500)



class Plugin(BasePlugin):
    def __init__(self):
        super().__init__()
        self._channel_helper = AuthorChannelHelper(self)
        self._last_results = []
        self._is_scanning = False
        self._cancel_scan = False
        self._is_auto_connecting = False
        self._loading_dialog = None
        self._loading_builder = None
        self._progress = 0
        self._stop_event = threading.Event()
        self._geo_executor = None

    def on_plugin_load(self):
        self._stop_event = threading.Event()
        self._geo_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="PM-GeoIP")
        if hasattr(self, "_channel_helper"):
            self._channel_helper.on_load()

        try:
            self.add_menu_item(
                MenuItemData(
                    menu_type=MenuItemType.MESSAGE_CONTEXT_MENU,
                    text=L.g("menu_proxy"),
                    icon="msg_link2",
                    item_id="proxy_from_message",
                    on_click=self._on_message_proxy_click,
                    condition=(
                        "message != null && message.messageOwner != null && "
                        "message.messageOwner.action == null && ("
                        "(message.messageOwner.message != null && ("
                        "message.messageOwner.message.toLowerCase().contains(\"proxy\") || "
                        "message.messageOwner.message.toLowerCase().contains(\"socks\") || "
                        "message.messageOwner.message.toLowerCase().contains(\"tg://\") || "
                        "message.messageOwner.message.toLowerCase().contains(\"t.me/\") || "
                        "message.messageOwner.message.toLowerCase().contains(\"secret=\") || "
                        "message.messageOwner.message.toLowerCase().contains(\"server=\")"
                        ")) || "
                        "(message.messageOwner.entities != null && message.messageOwner.entities.size() > 0) || "
                        "(message.messageOwner.reply_markup != null)"
                        ")"
                    ),
                )
            )
        except Exception as e:
            self.log(f"add_menu_item error: {e}")

        threading.Thread(target=self._deferred_load, name="PM-init", daemon=True).start()

    def _deferred_load(self):
        if self._stop_event.is_set():
            return
        dex.extract_and_load(__file__)
        if self._stop_event.is_set():
            return
        if int(self.get_setting("cache_migrated_ver", 0) or 0) < 75:
            # Clear potentially poisoned dead cache / strikes from earlier builds where DEX failed to load
            self.set_setting("dead_proxy_cache", "{}")
            self.set_setting("proxy_strikes", "{}")
            self.set_setting("cache_migrated_ver", 75)
        self._load_saved_results()
        self._preload_remote_configs()

        auto_conn = bool(self.get_setting("auto_switch_enabled", True)) and bool(self.get_setting("auto_connect_on_enable", True))
        if dex.loaded:
            dex.call("pySetAutoConnect", auto_conn)

            class AutoConnectCallback(dynamic_proxy(Runnable)):
                def __init__(self, pl):
                    super().__init__()
                    self.pl = pl

                def run(self):
                    threading.Thread(target=self.pl._auto_connect_worker, daemon=True).start()

            dex.call("pySetAutoConnectFallback", AutoConnectCallback(self))

            class QuickSearchCallback(dynamic_proxy(Runnable)):
                def __init__(self, pl):
                    super().__init__()
                    self.pl = pl

                def run(self):
                    self.pl._quick_search_and_connect()

            dex.call("pySetQuickSearchCallback", QuickSearchCallback(self))

        if self._stop_event.is_set():
            return
        self._hook_proxy_list_activity()
        self._hook_proxy_cell_badges()
        self._register_realtime_observer()
        self._start_media_watchdog()
        self._start_startup_tasks()
        self._start_periodic_worker()

        if not bool(self.get_setting("setup_completed", False)):
            if not self._stop_event.wait(2.0):
                try:
                    if not bool(self.get_setting("setup_completed", False)):
                        run_on_ui_thread(lambda: self._open_setup_wizard())
                except Exception:
                    pass

    def _open_pm_settings_from_fragment(self, fragment):
        try:
            if dex.loaded:
                dex.call("openProxyManagerSettings", fragment)
                return
        except Exception as e:
            self.log(f"openProxyManagerSettings dex err: {e}")
        try:
            PluginsController = jclass("com.exteragram.messenger.plugins.PluginsController")
            controller = PluginsController.getInstance()
            plugins_map = controller.plugins
            java_plugin = plugins_map.get("proxy_manager")
            if java_plugin is not None and fragment is not None:
                PluginSettingsActivity = jclass("com.exteragram.messenger.plugins.ui.PluginSettingsActivity")
                target = PluginSettingsActivity(java_plugin)
                fragment.presentFragment(target)
        except Exception as e:
            self.log(f"openProxyManagerSettings fallback err: {e}")

    def _hook_proxy_list_activity(self):
        try:
            Class = jclass("java.lang.Class")
            app_loader = ApplicationLoader.applicationContext.getClassLoader()

            pla_jc = Class.forName("org.telegram.ui.ProxyListActivity", False, app_loader)
            if pla_jc is None:
                self.log("ProxyListActivity class not found")
                return

            R_drawable = jclass("org.telegram.messenger.R$drawable")

            def _get_obj_field(obj, name):
                if obj is None:
                    return None
                try:
                    c = obj.getClass()
                    while c is not None:
                        try:
                            f = c.getDeclaredField(name)
                            f.setAccessible(True)
                            return f.get(obj)
                        except Exception:
                            c = c.getSuperclass()
                except Exception:
                    pass
                return None

            def _is_ru():
                try:
                    lc = LocaleController.getInstance()
                    loc = lc.getCurrentLocale() if lc is not None else None
                    lang = str(loc.getLanguage()).lower() if loc is not None else ""
                    return lang.startswith("ru") or lang.startswith("uk") or lang.startswith("be")
                except Exception:
                    return True

            def _settings_title():
                return "Настройки Proxy Manager" if _is_ru() else "Proxy Manager Settings"

            def _search_title():
                return "Быстрый поиск прокси" if _is_ru() else "Quick Proxy Search"

            plugin = self

            def _attach_menu_items(menu, fragment):
                if menu is None:
                    return False
                added_any = False
                try:
                    tools_icon = int(getattr(R_drawable, "msg_list", R_drawable.msg_settings))
                    existing_tools = menu.getItem(8897) if hasattr(menu, "getItem") else menu.findViewWithTag(8897)
                    tools_item = existing_tools if existing_tools is not None else menu.addItem(8897, tools_icon)
                    if tools_item is not None:
                        tools_item.setContentDescription("Инструменты Proxy Manager" if _is_ru() else "Proxy Manager Tools")
                        tools_item.setOnClickListener(OnClickListener(lambda _v, f=fragment: plugin._open_proxy_tools_sheet(f)))
                        added_any = True
                except Exception as e:
                    plugin.log(f"menu tools item err: {e}")

                try:
                    search_icon = int(R_drawable.msg_search)
                    existing_search = menu.getItem(8898) if hasattr(menu, "getItem") else menu.findViewWithTag(8898)
                    search_item = existing_search if existing_search is not None else menu.addItem(8898, search_icon)
                    if search_item is not None:
                        search_item.setContentDescription(_search_title())
                        search_item.setOnClickListener(OnClickListener(lambda _v: plugin._quick_search_and_connect()))
                        added_any = True
                except Exception as e:
                    plugin.log(f"menu search item err: {e}")

                try:
                    settings_icon = int(R_drawable.msg_settings)
                    existing_settings = menu.getItem(8899) if hasattr(menu, "getItem") else menu.findViewWithTag(8899)
                    settings_item = existing_settings if existing_settings is not None else menu.addItem(8899, settings_icon)
                    if settings_item is not None:
                        settings_item.setContentDescription(_settings_title())
                        settings_item.setOnClickListener(OnClickListener(lambda _v, f=fragment: plugin._open_pm_settings_from_fragment(f)))
                        added_any = True
                except Exception as e:
                    plugin.log(f"menu settings item err: {e}")

                return added_any

            class _CreateViewHook(MethodHook):
                def after_hooked_method(self, param):
                    try:
                        fragment = param.thisObject
                        if fragment is None:
                            return
                        menu_added = False

                        sab = _get_obj_field(fragment, "simpleActionBar")
                        if sab is not None:
                            try:
                                menu_added = _attach_menu_items(sab.createMenu(), fragment)
                            except Exception as e:
                                plugin.log(f"simpleActionBar menu err: {e}")

                        if not menu_added:
                            try:
                                ab = fragment.getActionBar()
                                if ab is not None:
                                    _attach_menu_items(ab.createMenu(), fragment)
                            except Exception as e:
                                plugin.log(f"actionBar menu err: {e}")

                        try:
                            fv = param.getResult()
                            if fv is None:
                                fv = _get_obj_field(fragment, "fragmentView")
                            if fv is not None and fv.findViewWithTag("pm_floating_bar") is None:
                                act = fragment.getParentActivity() or fv.getContext()
                                if act is not None:
                                    LinearLayout = jclass("android.widget.LinearLayout")
                                    TextView = jclass("android.widget.TextView")
                                    View = jclass("android.view.View")
                                    Gravity = jclass("android.view.Gravity")
                                    TypedValue = jclass("android.util.TypedValue")
                                    GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
                                    Theme = jclass("org.telegram.ui.ActionBar.Theme")
                                    LayoutHelper = jclass("org.telegram.ui.Components.LayoutHelper")
                                    dp = AndroidUtilities.dp
                                    pal = _M3Palette.resolve(act)

                                    bar = LinearLayout(act)
                                    bar.setTag("pm_floating_bar")
                                    bar.setOrientation(LinearLayout.VERTICAL)
                                    bar.setGravity(Gravity.CENTER_HORIZONTAL)
                                    bar.setPadding(dp(12), dp(10), dp(12), dp(10))
                                    try:
                                        bar.setBackground(_m3_shape(pal.surfaceContainerHigh, 28, 28, pal.outlineVariant))
                                        bar.setElevation(0.0)
                                    except Exception:
                                        pass

                                    def _make_pill(label, on_tap, bg_color, text_color, ripple_color):
                                        tv = TextView(act)
                                        tv.setText(label)
                                        tv.setAllCaps(False)
                                        tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13.5)
                                        tv.setSingleLine(True)
                                        tv.setPadding(dp(16), dp(9), dp(16), dp(9))
                                        tv.setGravity(Gravity.CENTER)
                                        tv.setClickable(True)
                                        tv.setFocusable(True)
                                        try:
                                            tv.setBackground(_m3_ripple(bg_color, ripple_color, 999, 999, 0))
                                            tv.setTextColor(text_color)
                                            tv.setTypeface(AndroidUtilities.getTypeface(AndroidUtilities.TYPEFACE_ROBOTO_MEDIUM))
                                        except Exception:
                                            pass
                                        tv.setOnClickListener(OnClickListener(lambda v: (_m3_haptic(v), on_tap())))
                                        return tv

                                    row1 = LinearLayout(act)
                                    row1.setOrientation(LinearLayout.HORIZONTAL)
                                    row1.setGravity(Gravity.CENTER_VERTICAL)

                                    b_search = _make_pill(
                                        "Поиск прокси" if _is_ru() else "Find Proxy",
                                        lambda: plugin._quick_search_and_connect(),
                                        pal.primary,
                                        pal.onPrimary,
                                        pal.rippleOnPrimary,
                                    )
                                    b_settings = _make_pill(
                                        "Proxy Manager",
                                        lambda f=fragment: plugin._open_pm_settings_from_fragment(f),
                                        pal.secondaryContainer,
                                        pal.onSecondaryContainer,
                                        pal.rippleOnSurface,
                                    )

                                    row1.addView(b_search, LayoutHelper.createLinear(-2, -2, 0, 0, 8, 0))
                                    row1.addView(b_settings, LayoutHelper.createLinear(-2, -2))

                                    row2 = LinearLayout(act)
                                    row2.setOrientation(LinearLayout.HORIZONTAL)
                                    row2.setGravity(Gravity.CENTER_VERTICAL)

                                    b_countries = _make_pill(
                                        "Страны" if _is_ru() else "Countries",
                                        lambda a=act: plugin._open_tg_country_filter_sheet(a),
                                        pal.secondaryContainer,
                                        pal.onSecondaryContainer,
                                        pal.rippleOnSurface,
                                    )
                                    b_tools = _make_pill(
                                        "Инструменты" if _is_ru() else "Tools",
                                        lambda f=fragment: plugin._open_proxy_tools_sheet(f),
                                        pal.secondaryContainer,
                                        pal.onSecondaryContainer,
                                        pal.rippleOnSurface,
                                    )
                                    row2.addView(b_countries, LayoutHelper.createLinear(-2, -2, 0, 0, 8, 0))
                                    row2.addView(b_tools, LayoutHelper.createLinear(-2, -2))

                                    bar.addView(row1, LayoutHelper.createLinear(-2, -2, Gravity.CENTER_HORIZONTAL, 0, 0, 0, 8))
                                    bar.addView(row2, LayoutHelper.createLinear(-2, -2, Gravity.CENTER_HORIZONTAL))

                                    nav_b_dp = 16
                                    try:
                                        nb_px = _m3_nav_bottom()
                                        if nb_px > 0 and AndroidUtilities.density > 0:
                                            nav_b_dp = 16 + int(nb_px / float(AndroidUtilities.density))
                                    except Exception:
                                        pass
                                    fv.addView(bar, LayoutHelper.createFrame(-2, -2, Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL, 16, 0, 16, nav_b_dp))

                                    try:
                                        lv = _get_obj_field(fragment, "listView")
                                        if lv is not None:
                                            DecelerateInterpolator = jclass("android.view.animation.DecelerateInterpolator")
                                            interp = DecelerateInterpolator()
                                            thresh = float(dp(10))
                                            state = {"hidden": False, "startY": 0.0, "tracking": False}

                                            class _TouchHideListener(dynamic_proxy(View.OnTouchListener)):
                                                def onTouch(self, v, ev):
                                                    try:
                                                        act_mask = int(ev.getActionMasked())
                                                        if act_mask == 0:
                                                            state["startY"] = float(ev.getRawY())
                                                            state["tracking"] = True
                                                        elif act_mask == 2:
                                                            cur_y = float(ev.getRawY())
                                                            if not state["tracking"]:
                                                                state["startY"] = cur_y
                                                                state["tracking"] = True
                                                            else:
                                                                delta = state["startY"] - cur_y
                                                                if delta > thresh and not state["hidden"]:
                                                                    state["hidden"] = True
                                                                    state["startY"] = cur_y
                                                                    bar.animate().cancel()
                                                                    bar.animate().translationY(float(dp(160))).alpha(0.0).setDuration(220).setInterpolator(interp).start()
                                                                elif delta < -thresh and state["hidden"]:
                                                                    state["hidden"] = False
                                                                    state["startY"] = cur_y
                                                                    bar.animate().cancel()
                                                                    bar.animate().translationY(0.0).alpha(1.0).setDuration(220).setInterpolator(interp).start()
                                                        elif act_mask == 1 or act_mask == 3:
                                                            state["tracking"] = False
                                                    except Exception:
                                                        pass
                                                    return False

                                            lv.setOnTouchListener(_TouchHideListener())
                                    except Exception as ex:
                                        plugin.log(f"touch listener err: {ex}")
                        except Exception as e:
                            plugin.log(f"floating bar err: {e}")
                    except Exception as e:
                        plugin.log(f"ProxyListActivity.createView hook err: {e}")

            m_cv = None
            for m in pla_jc.getDeclaredMethods():
                if str(m.getName()) == "createView" and len(m.getParameterTypes()) == 1:
                    m_cv = m
                    break
            if m_cv is None:
                self.log("ProxyListActivity.createView not found")
                return
            m_cv.setAccessible(True)
            self.hook_method(m_cv, _CreateViewHook())
        except Exception as e:
            self.log(f"_hook_proxy_list_activity error: {e}")

    def on_plugin_unload(self):
        if hasattr(self, "_stop_event") and self._stop_event is not None:
            self._stop_event.set()
        if hasattr(self, "_channel_helper"):
            self._channel_helper.on_unload()
        try:
            self.remove_menu_item("proxy_from_message")
        except Exception:
            pass
        self._periodic_worker_started = False
        self._unregister_realtime_observer()
        self._stop_media_watchdog()
        if getattr(self, "_geo_executor", None) is not None:
            try:
                self._geo_executor.shutdown(wait=False)
            except Exception:
                pass
            self._geo_executor = None
        dex.unload()

    def on_app_event(self, event_type):
        if hasattr(self, "_channel_helper"):
            try:
                self._channel_helper.on_event(event_type)
            except Exception:
                pass
        try:
            from base_plugin import AppEvent
            if event_type == AppEvent.RESUME:
                if getattr(self, "_missed_bg_scan", False):
                    self._missed_bg_scan = False
                    threading.Thread(target=self._trigger_background_auto_scan, args=(True,), daemon=True).start()
        except Exception:
            pass

    def _is_network_available(self):
        try:
            cm = ConnectionsManager.getInstance(int(UserConfig.selectedAccount))
            st = int(cm.getConnectionState())
            if st == 2:  # ConnectionStateWaitingForNetwork
                return False
        except Exception:
            pass
        try:
            ctx = ApplicationLoader.applicationContext
            conn = ctx.getSystemService("connectivity")
            if conn is not None:
                ni = conn.getActiveNetworkInfo()
                if ni is None or not ni.isConnected():
                    return False
        except Exception:
            pass
        return True

    def _is_screen_interactive(self):
        try:
            ctx = ApplicationLoader.applicationContext
            pm = ctx.getSystemService("power")
            if pm is not None:
                return bool(pm.isInteractive())
        except Exception:
            pass
        return True

    def _is_vpn_active(self):
        try:
            if dex.loaded:
                return bool(dex.call("pyIsVpnActive"))
        except Exception:
            pass
        return False

    def _net_context_key(self):
        return "vpn" if self._is_vpn_active() else "direct"

    def _get_dead_cache(self, ctx=None):
        c = ctx or self._net_context_key()
        key_name = f"dead_proxy_cache_{c}"
        raw = self.get_setting(key_name, "{}")
        now = int(time.time())
        try:
            data = json.loads(raw) if isinstance(raw, str) else (raw if isinstance(raw, dict) else {})
        except Exception:
            data = {}
        cleaned = {k: int(v) for k, v in data.items() if isinstance(v, (int, float)) and int(v) > now}
        if len(cleaned) != len(data):
            self.set_setting(key_name, json.dumps(cleaned))
        return cleaned

    def _save_dead_cache(self, cache, ctx=None):
        c = ctx or self._net_context_key()
        try:
            self.set_setting(f"dead_proxy_cache_{c}", json.dumps(cache))
        except Exception:
            pass

    def _get_strikes_map(self, ctx=None):
        c = ctx or self._net_context_key()
        raw = self.get_setting(f"proxy_strikes_{c}", "{}")
        try:
            data = json.loads(raw) if isinstance(raw, str) else (raw if isinstance(raw, dict) else {})
            return dict(data)
        except Exception:
            return {}

    def _save_strikes_map(self, strikes, ctx=None):
        c = ctx or self._net_context_key()
        try:
            self.set_setting(f"proxy_strikes_{c}", json.dumps(strikes))
        except Exception:
            pass

    def _clear_dead_cache(self):
        for name in (
            "dead_proxy_cache",
            "proxy_strikes",
            "dead_proxy_cache_direct",
            "dead_proxy_cache_vpn",
            "proxy_strikes_direct",
            "proxy_strikes_vpn",
        ):
            self.set_setting(name, "{}")
        BulletinHelper.show_success(L.g("dead_cache_cleared"))
        self._rebuild_settings_ui()

    def _record_proxy_strike(self, key, alive, ctx=None):
        if not key:
            return False
        c = ctx or self._net_context_key()
        strikes = self._get_strikes_map(ctx=c)
        dead_cache = self._get_dead_cache(ctx=c)
        limit = max(1, int(self.get_setting("strikes_limit", 3)))
        ttl_sec = max(1, int(self.get_setting("dead_ttl_hours", 24))) * 3600
        if alive:
            changed = False
            if key in strikes:
                strikes.pop(key, None)
                changed = True
            if key in dead_cache:
                dead_cache.pop(key, None)
                self._save_dead_cache(dead_cache, ctx=c)
            if changed:
                self._save_strikes_map(strikes, ctx=c)
            return False
        cnt = int(strikes.get(key, 0)) + 1
        strikes[key] = cnt
        if cnt >= limit:
            strikes.pop(key, None)
            dead_cache[key] = int(time.time()) + ttl_sec
            self._save_dead_cache(dead_cache, ctx=c)
            self._save_strikes_map(strikes, ctx=c)
            return True
        self._save_strikes_map(strikes, ctx=c)
        return False

    def _filter_candidates_dead_and_host(self, candidates, apply_host_limit=False):
        if not candidates:
            return []
        dead_cache = self._get_dead_cache()
        max_per_host = int(self.get_setting("max_per_host", 2)) if apply_host_limit else 0
        host_counts = {}
        out = []
        for c in candidates:
            srv = str(c.get("server") or "").strip().lower()
            prt = int(c.get("port") or 443)
            k1 = f"{srv}:{prt}"
            if k1 in dead_cache or srv in dead_cache:
                continue
            if max_per_host > 0 and srv:
                cnt = host_counts.get(srv, 0)
                if cnt >= max_per_host:
                    continue
                host_counts[srv] = cnt + 1
            out.append(c)
        return out

    def _limit_proxies_per_host(self, proxies):
        if not proxies:
            return []
        max_per_host = int(self.get_setting("max_per_host", 2))
        if max_per_host <= 0:
            return list(proxies)
        host_counts = {}
        out = []
        for c in proxies:
            srv = str(c.get("server") or "").strip().lower()
            if srv:
                cnt = host_counts.get(srv, 0)
                if cnt >= max_per_host:
                    continue
                host_counts[srv] = cnt + 1
            out.append(c)
        return out

    def _deduplicate_tg_proxies(self, show_toast=True):
        removed = 0
        try:
            from com.exteragram.messenger.proxy import ProxyController
            from org.telegram.messenger import NotificationCenter
            pc = ProxyController.getInstance()
            plist = pc.getProxyList()
            if plist is None or plist.size() <= 1:
                if show_toast:
                    run_on_ui_thread(lambda: BulletinHelper.show_info("Дубликаты не найдены"))
                return 0
            cur = pc.getCurrentProxy()
            seen = set()
            to_del = []
            items = list(_iter_java_list(plist))
            # Prefer keeping current active proxy first
            if cur is not None:
                s = getattr(cur, "settings", None)
                if s is not None:
                    k = (str(s.getAddress() or "").lower(), int(s.getPort()), str(s.getSecret() or "").lower())
                    seen.add(k)
            for pi in items:
                if pi is None or pi == cur:
                    continue
                s = getattr(pi, "settings", None)
                if s is None:
                    continue
                k = (str(s.getAddress() or "").lower(), int(s.getPort()), str(s.getSecret() or "").lower())
                if k in seen:
                    to_del.append(pi)
                else:
                    seen.add(k)
            if to_del:
                done_ev = threading.Event()
                removed_box = [0]

                def _do_del():
                    try:
                        for pi in to_del:
                            try:
                                pc.deleteProxy(pi)
                                removed_box[0] += 1
                            except Exception:
                                pass
                        if removed_box[0] > 0:
                            pc.saveProxyList()
                            try:
                                NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.proxySettingsChanged)
                            except Exception:
                                pass
                    finally:
                        done_ev.set()

                from android.os import Looper
                if Looper.myLooper() == Looper.getMainLooper():
                    _do_del()
                else:
                    run_on_ui_thread(_do_del)
                    done_ev.wait(timeout=5.0)
                removed = removed_box[0]
            if show_toast:
                cnt_r = removed
                run_on_ui_thread(lambda: BulletinHelper.show_success(f"Удалено дубликатов: {cnt_r}" if cnt_r > 0 else "Дубликаты не найдены"))
        except Exception as e:
            self.log(f"deduplicate error: {e}")
        return removed

    def _sort_tg_proxies_by_ping(self, silent=False):
        try:
            from com.exteragram.messenger.proxy import ProxyController
            from org.telegram.messenger import SharedConfig, NotificationCenter
            pc = ProxyController.getInstance()
            plist = pc.getProxyList()
            if plist is None or plist.size() <= 1:
                return False
            cur = pc.getCurrentProxy()
            items = list(_iter_java_list(plist))

            def _sort_key(pi):
                if pi == cur:
                    return (0, 0)
                av = bool(getattr(pi, "available", False))
                ping = int(getattr(pi, "ping", 0) or 0)
                if av and ping > 0:
                    return (1, ping)
                if av:
                    return (2, 99999)
                return (3, 999999)

            items.sort(key=_sort_key)

            updated_box = [False]
            done_ev = threading.Event()

            def _apply_sort():
                try:
                    try:
                        f = pc.getClass().getDeclaredField("proxyList")
                        f.setAccessible(True)
                        internal_list = f.get(pc)
                        if internal_list is not None:
                            internal_list.clear()
                            for pi in items:
                                internal_list.add(pi)
                            updated_box[0] = True
                    except Exception:
                        pass
                    try:
                        if SharedConfig.proxyList is not None:
                            SharedConfig.proxyList.clear()
                            for pi in items:
                                SharedConfig.proxyList.add(pi)
                            updated_box[0] = True
                    except Exception:
                        pass
                    if updated_box[0]:
                        try:
                            sync_m = pc.getClass().getDeclaredMethod("syncProxyList")
                            sync_m.setAccessible(True)
                            sync_m.invoke(pc)
                        except Exception:
                            pass
                        pc.saveProxyList()
                        try:
                            NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.proxySettingsChanged)
                        except Exception:
                            pass
                finally:
                    done_ev.set()

            from android.os import Looper
            if Looper.myLooper() == Looper.getMainLooper():
                _apply_sort()
            else:
                run_on_ui_thread(_apply_sort)
                done_ev.wait(timeout=5.0)
            updated = updated_box[0]
            if updated and not silent:
                run_on_ui_thread(lambda: BulletinHelper.show_success("Прокси отсортированы по пингу"))
            return updated
        except Exception as e:
            self.log(f"sort_tg_proxies error: {e}")
            return False

    def _open_tg_country_filter_sheet(self, act):
        if act is None:
            act = _get_act()
        if act is None:
            return
        proxies = self._get_current_telegram_proxies()
        if not proxies:
            BulletinHelper.show_error(L.g("no_tg_proxies"))
            return
        _enrich_proxies_with_country(proxies)
        groups = {}
        for p in proxies:
            flag = p.get("flag", "")
            country = p.get("country", "") or "Unknown"
            label = f"{flag} {country}".strip() if flag else country
            groups.setdefault(label, []).append(p)

        sorted_labels = sorted(groups.keys(), key=lambda k: (-len(groups[k]), k))
        items_txt = [f"{lbl} ({len(groups[lbl])})" for lbl in sorted_labels]
        plugin = self
        b = AlertDialogBuilder(act)
        b.set_title("Прокси по странам")

        def on_pick(d, which):
            d.dismiss()
            if 0 <= which < len(sorted_labels):
                lbl = sorted_labels[which]
                plugin._show_country_tg_proxies(act, lbl, groups[lbl])

        b.set_items(items_txt, on_pick)
        b.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        b.show()

    def _show_country_tg_proxies(self, act, label, p_list):
        b = AlertDialogBuilder(act)
        b.set_title(label)
        rows = [f"{p.get('server')}:{p.get('port')} ({p.get('type', 'MTProto')})" for p in p_list]

        def on_pick(d, which):
            d.dismiss()
            if 0 <= which < len(p_list):
                link = p_list[which].get("link") or ""
                if link:
                    _py_apply_proxy(link)
                    BulletinHelper.show_success(f"Подключено: {p_list[which].get('server')}")

        b.set_items(rows, on_pick)
        b.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        b.show()

    def _open_proxy_tools_sheet(self, fragment):
        act = fragment.getParentActivity() if fragment is not None else _get_act()
        if act is None:
            return
        plugin = self
        b = AlertDialogBuilder(act)
        b.set_title(L.g("tools_sheet_title"))
        options = [
            L.g("tools_opt_quick"),
            L.g("tools_opt_countries"),
            L.g("tools_opt_sort"),
            L.g("tools_opt_clean"),
            L.g("tools_opt_dedup"),
            L.g("tools_opt_settings"),
        ]

        def on_pick(d, which):
            d.dismiss()
            if which == 0:
                plugin._quick_search_and_connect()
            elif which == 1:
                plugin._open_tg_country_filter_sheet(act)
            elif which == 2:
                plugin._sort_tg_proxies_by_ping(silent=False)
            elif which == 3:
                plugin._on_clean_click()
            elif which == 4:
                plugin._deduplicate_tg_proxies(show_toast=True)
            elif which == 5:
                plugin._open_pm_settings_from_fragment(fragment)

        b.set_items(options, on_pick)
        b.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        b.show()

    def _hook_proxy_cell_badges(self):
        try:
            Class = jclass("java.lang.Class")
            app_loader = ApplicationLoader.applicationContext.getClassLoader()
            cell_jc = Class.forName("org.telegram.ui.ProxyListActivity$TextDetailProxyCell", False, app_loader)
            if cell_jc is None:
                return
            plugin = self
            try:
                f_info_cached = cell_jc.getDeclaredField("currentInfo")
                f_info_cached.setAccessible(True)
            except Exception:
                f_info_cached = None
            try:
                f_tv_cached = cell_jc.getDeclaredField("textView")
                f_tv_cached.setAccessible(True)
            except Exception:
                f_tv_cached = None

            def _decorate_cell(cell):
                if not bool(plugin.get_setting("show_proxy_badges", True)):
                    return
                try:
                    f_info = f_info_cached
                    if f_info is None:
                        f_info = cell.getClass().getDeclaredField("currentInfo")
                        f_info.setAccessible(True)
                    info = f_info.get(cell)
                    if info is None:
                        return
                    s = getattr(info, "settings", None)
                    if s is None:
                        return
                    srv = str(s.getAddress() or "").strip()
                    if not srv:
                        return
                    f_tv = f_tv_cached
                    if f_tv is None:
                        f_tv = cell.getClass().getDeclaredField("textView")
                        f_tv.setAccessible(True)
                    tv = f_tv.get(cell)
                    if tv is None:
                        return
                    cur_txt = str(tv.getText() or "")
                    if not cur_txt:
                        return

                    raw_sec = str(s.getSecret() or "")
                    sec = raw_sec.lower()
                    stype = str(s.getType() or "").upper()
                    badge = ""
                    if "SOCKS" in stype:
                        badge = "SOCKS5"
                    elif "WEB" in stype:
                        badge = "WEB"
                    elif _is_fake_tls_secret(raw_sec):
                        badge = "TLS"
                    elif sec.startswith("dd"):
                        badge = "DD"

                    flag = ""
                    try:
                        if dex.loaded:
                            g_str = dex.call("pyGetCachedCountry", srv)
                            if g_str and "{" in str(g_str):
                                gd = json.loads(str(g_str))
                                cc = gd.get("country_code", "")
                                if cc and len(cc) == 2:
                                    flag = "".join(chr(0x1F1E6 + ord(ch) - ord("A")) for ch in cc.upper())
                            if not flag:
                                pend = getattr(plugin, "_pending_geo_hosts", None)
                                if pend is None:
                                    pend = set()
                                    plugin._pending_geo_hosts = pend
                                srv_norm = srv.split("/", 1)[0].lower()
                                if srv_norm and srv_norm not in pend:
                                    pend.add(srv_norm)

                                    def _bg_geo(target_cell=cell, target_tv=tv, target_srv=srv, target_srv_norm=srv_norm, field_info=f_info):
                                        try:
                                            res_g = dex.call("pyResolveCountry", target_srv_norm)
                                            if res_g and "{" in str(res_g):
                                                gd2 = json.loads(str(res_g))
                                                cc2 = gd2.get("country_code", "")
                                                if cc2 and len(cc2) == 2:
                                                    fl2 = "".join(chr(0x1F1E6 + ord(ch) - ord("A")) for ch in cc2.upper())

                                                    def _apply_ui():
                                                        try:
                                                            cur_info = field_info.get(target_cell)
                                                            cur_s = getattr(cur_info, "settings", None) if cur_info is not None else None
                                                            if cur_s is None or str(cur_s.getAddress() or "").strip() != target_srv:
                                                                return
                                                            t_now = str(target_tv.getText() or "")
                                                            if t_now and fl2 not in t_now:
                                                                target_tv.setText(f"{fl2} {t_now}")
                                                        except Exception:
                                                            pass

                                                    run_on_ui_thread(_apply_ui)
                                        except Exception:
                                            pass

                                    geo_ex = getattr(plugin, "_geo_executor", None)
                                    if geo_ex is not None:
                                        try:
                                            geo_ex.submit(_bg_geo)
                                        except Exception:
                                            pass
                                    else:
                                        threading.Thread(target=_bg_geo, daemon=True).start()
                    except Exception:
                        pass

                    prefix = f"{flag} " if flag and flag not in cur_txt else ""
                    suffix = f" [{badge}]" if badge and f"[{badge}]" not in cur_txt else ""
                    if prefix or suffix:
                        tv.setText(f"{prefix}{cur_txt}{suffix}")
                except Exception:
                    pass

            class _CellBadgeHook(MethodHook):
                def after_hooked_method(self, param):
                    _decorate_cell(param.thisObject)

            hook = _CellBadgeHook()
            for m in cell_jc.getDeclaredMethods():
                m_name = str(m.getName())
                if (m_name == "setProxy" and len(m.getParameterTypes()) == 1) or (m_name == "updateStatus" and len(m.getParameterTypes()) == 0):
                    m.setAccessible(True)
                    self.hook_method(m, hook)
        except Exception as e:
            self.log(f"_hook_proxy_cell_badges err: {e}")

    def _register_realtime_observer(self):
        try:
            if getattr(self, "_rt_observers", None):
                return
            NotificationCenter = jclass("org.telegram.messenger.NotificationCenter")
            plugin = self
            notif_new_msgs = int(NotificationCenter.didReceiveNewMessages)
            notif_conn_state = int(NotificationCenter.didUpdateConnectionState)

            class _RtObserver(dynamic_proxy(NotificationCenter.NotificationCenterDelegate)):
                def didReceivedNotification(self, notif_id, account, args):
                    try:
                        nid = int(notif_id)
                        if nid == notif_conn_state:
                            if bool(plugin.get_setting("offline_harvest_enabled", True)):
                                conn_state = _call_dex("pyGetConnectionState")
                                if conn_state in (3, 5):
                                    last_h = int(plugin.get_setting("last_offline_harvest_time", 0) or 0)
                                    if getattr(plugin, "_pending_offline_harvest", False) or (int(time.time()) - last_h >= 1800):
                                        def _delayed_h():
                                            if plugin._stop_event.wait(2.0):
                                                return
                                            plugin._trigger_offline_harvest(force=False)
                                        threading.Thread(target=_delayed_h, daemon=True, name="ConnRestoreHarvest").start()
                            return
                        if nid == notif_new_msgs:
                            rt_on = bool(plugin.get_setting("realtime_enabled", True))
                            hv_on = bool(plugin.get_setting("offline_harvest_enabled", True))
                            if not rt_on and not hv_on:
                                return
                            if args is None or len(args) < 2:
                                return
                            did = int(args[0])
                            msgs = args[1]
                            if msgs is not None:
                                plugin._handle_realtime_messages(int(account), did, msgs)
                    except Exception:
                        pass

            registered = []
            max_acc = int(getattr(UserConfig, "MAX_ACCOUNT_COUNT", 4))
            for acc in range(max_acc):
                try:
                    uc = UserConfig.getInstance(acc)
                    if uc is not None and uc.isClientActivated():
                        obs = _RtObserver()
                        nc = NotificationCenter.getInstance(acc)
                        nc.addObserver(obs, notif_new_msgs)
                        nc.addObserver(obs, notif_conn_state)
                        registered.append((acc, obs))
                except Exception:
                    pass
            if not registered:
                acc = int(UserConfig.selectedAccount)
                obs = _RtObserver()
                nc = NotificationCenter.getInstance(acc)
                nc.addObserver(obs, notif_new_msgs)
                nc.addObserver(obs, notif_conn_state)
                registered.append((acc, obs))
            self._rt_observers = registered
        except Exception as e:
            self.log(f"_register_realtime_observer err: {e}")

    def _unregister_realtime_observer(self):
        try:
            obs_list = getattr(self, "_rt_observers", None)
            if obs_list:
                NotificationCenter = jclass("org.telegram.messenger.NotificationCenter")
                for acc, obs in obs_list:
                    try:
                        nc = NotificationCenter.getInstance(acc)
                        nc.removeObserver(obs, NotificationCenter.didReceiveNewMessages)
                        nc.removeObserver(obs, NotificationCenter.didUpdateConnectionState)
                    except Exception:
                        pass
                self._rt_observers = []
        except Exception:
            pass

    def _handle_realtime_messages(self, account, did, msgs_java):
        try:
            channels = self._get_channels_config()
            if not channels:
                return
            mc = MessagesController.getInstance(account)
            matched_ch = None
            for ch in channels:
                if not ch.get("enabled", True):
                    continue
                c_tok = str(ch.get("chat") or "").lstrip("@").lower()
                if not c_tok:
                    continue
                try:
                    if int(c_tok) == did:
                        matched_ch = ch
                        break
                except Exception:
                    pass
                try:
                    if did < 0:
                        chat_obj = mc.getChat(jlong(-did))
                    else:
                        chat_obj = mc.getUser(jlong(did))
                    if chat_obj is not None:
                        uname = str(getattr(chat_obj, "username", "") or "").lower()
                        if uname and uname == c_tok:
                            matched_ch = ch
                            break
                except Exception:
                    pass
            if matched_ch is None:
                return

            disp_name = matched_ch.get("display", matched_ch.get("chat", ""))
            extracted = []
            for m_obj in _iter_java_list(msgs_java):
                tl_m = getattr(m_obj, "messageOwner", m_obj)
                if tl_m is not None:
                    for p in _extract_proxy_candidates_from_message(tl_m):
                        p["source"] = disp_name
                        extracted.append(p)
            if not extracted:
                return

            extracted = self._filter_candidates_dead_and_host(extracted, apply_host_limit=False)
            if bool(self.get_setting("only_tls_enabled", False)):
                extracted = [
                    c for c in extracted
                    if "socks" not in str(c.get("type", "")).lower()
                    and int(c.get("port") or 0) == 443
                    and _is_fake_tls_secret(c.get("secret", ""))
                ]
            if not extracted:
                return

            if bool(self.get_setting("offline_harvest_enabled", True)):
                self._update_offline_raw_pool(extracted)

            if not bool(self.get_setting("realtime_enabled", True)):
                return

            # Passive mode: when TG proxy is OFF, only cache raw candidates (avoid probing through VPN).
            try:
                from org.telegram.messenger import SharedConfig
                if not SharedConfig.isProxyEnabled():
                    return
            except Exception:
                return

            def _rt_worker():
                try:
                    alive = _batch_check_candidates(extracted, timeout_ms=2500)
                    if not alive:
                        return
                    if bool(self.get_setting("offline_harvest_enabled", True)) or bool(self.get_setting("doomsday_mode_enabled", True)):
                        self._update_doomsday_cache(alive)
                    if bool(self.get_setting("auto_add_enabled", False)) or bool(self.get_setting("auto_add_proxies", False)):
                        to_add = self._limit_proxies_per_host(alive)
                        links = [p.get("link") or p.get("url") for p in to_add if (p.get("link") or p.get("url"))]
                        if links and dex.loaded:
                            added = dex.call("pyAddAllProxies", json.dumps(links))
                            if added and int(added) > 0:
                                self._record_added_proxies(to_add)
                                self._enforce_proxy_limit()
                                if bool(self.get_setting("auto_sort_by_ping", True)):
                                    self._sort_tg_proxies_by_ping(silent=True)
                except Exception as ex:
                    self.log(f"realtime worker err: {ex}")

            threading.Thread(target=_rt_worker, daemon=True).start()
        except Exception:
            pass

    def _start_media_watchdog(self):
        if hasattr(self, "_media_watchdog_thread") and self._media_watchdog_thread and self._media_watchdog_thread.is_alive():
            return
        self._watchdog_running = True

        def loop():
            op_progress = {}
            no_conn_seconds = 0
            last_switch_time = 0.0
            last_stat_time = 0.0
            last_auto_enable_time = 0.0
            startup_time = time.time()
            was_paused = False
            resume_grace_until = 0.0
            last_net_sig = None
            net_change_grace_until = 0.0

            while getattr(self, "_watchdog_running", False) and not self._stop_event.is_set():
                if self._stop_event.wait(1.0):
                    break
                try:
                    now = time.time()
                    from org.telegram.messenger import SharedConfig, ApplicationLoader
                    proxy_enabled = bool(SharedConfig.isProxyEnabled())

                    is_paused = False
                    try:
                        is_paused = bool(ApplicationLoader.mainInterfacePaused)
                    except Exception:
                        pass
                    if is_paused:
                        was_paused = True
                        no_conn_seconds = 0
                        op_progress.clear()
                        continue
                    elif was_paused:
                        was_paused = False
                        resume_grace_until = now + 8.0
                        no_conn_seconds = 0
                        op_progress.clear()
                        continue

                    # Check real OS network availability and route changes (Wi-Fi <-> Mobile, VPN switch).
                    # Never switch proxies in an elevator / offline or right after the user changed network.
                    net_sig = _call_dex("pyGetNetworkSignature")
                    if not net_sig or net_sig == "unknown":
                        net_sig = "online" if self._is_network_available() else "none"
                    if net_sig == "none" or not self._is_network_available():
                        last_net_sig = "none"
                        no_conn_seconds = 0
                        op_progress.clear()
                        continue
                    if last_net_sig is not None and net_sig != last_net_sig:
                        last_net_sig = net_sig
                        net_change_grace_until = now + 15.0
                        no_conn_seconds = 0
                        op_progress.clear()
                        continue
                    last_net_sig = net_sig
                    if now < net_change_grace_until:
                        no_conn_seconds = 0
                        op_progress.clear()
                        continue

                    # Auto-enable proxy & search when Telegram has no connection and proxy is OFF
                    if not proxy_enabled:
                        op_progress.clear()
                        if (
                            (now - startup_time >= 12.0)
                            and (now >= resume_grace_until)
                            and bool(self.get_setting("auto_enable_no_conn", True))
                            and not getattr(self, "_is_quick_searching", False)
                        ):
                            if now - last_auto_enable_time >= 60.0:
                                conn_state = _call_dex("pyGetConnectionState")
                                # 1 == ConnectionStateConnecting (has network, failing to reach DC directly)
                                if conn_state == 1:
                                    no_conn_seconds += 1
                                    delay_sec = int(self.get_setting("auto_enable_no_conn_delay", 3))
                                    if no_conn_seconds >= delay_sec:
                                        no_conn_seconds = 0
                                        last_auto_enable_time = now
                                        threading.Thread(
                                            target=self._auto_enable_on_no_connection_worker,
                                            daemon=True,
                                            name="ProxyAutoEnableNoConn",
                                        ).start()
                                else:
                                    no_conn_seconds = 0
                            else:
                                no_conn_seconds = 0
                        else:
                            no_conn_seconds = 0
                        continue

                    no_conn_seconds = 0
                    if not bool(self.get_setting("auto_switch_enabled", True)) or not bool(self.get_setting("auto_switch_media", True)):
                        op_progress.clear()
                        continue

                    if now - last_switch_time < 15.0:
                        op_progress.clear()
                        continue

                    # Track each active transfer operation individually by identity hash.
                    # Finished files, avatars, stickers, and preloads are excluded on the Java side.
                    snap = _call_dex("pyGetMediaTransferSnapshot")
                    if not snap:
                        op_progress.clear()
                        continue

                    cur_ops = {}
                    for part in str(snap).split(","):
                        if ":" not in part:
                            continue
                        oid, b_str = part.split(":", 1)
                        try:
                            cur_ops[oid] = int(b_str)
                        except Exception:
                            pass
                    if not cur_ops:
                        op_progress.clear()
                        continue

                    # Drop finished/canceled ops so they never compare against a new transfer.
                    for oid in list(op_progress.keys()):
                        if oid not in cur_ops:
                            op_progress.pop(oid, None)

                    any_progress = False
                    for oid, b_val in cur_ops.items():
                        prev = op_progress.get(oid)
                        if prev is None:
                            op_progress[oid] = (b_val, now)
                        elif b_val > prev[0]:
                            op_progress[oid] = (b_val, now)
                            any_progress = True

                    if any_progress:
                        if now - last_stat_time >= 30.0:
                            last_stat_time = now
                            cur_key = self._get_current_active_proxy_key()
                            if cur_key:
                                self._record_proxy_stat(cur_key, success=True)
                        continue

                    timeout_sec = max(1, int(self.get_setting("media_stall_timeout_seconds", 8)))
                    # Only switch if ALL currently active ops have made ZERO progress for >= timeout_sec.
                    all_stalled = all((now - prev_ts) >= timeout_sec for _b, prev_ts in op_progress.values())
                    if all_stalled:
                        op_progress.clear()
                        last_switch_time = time.time()
                        cur_key = self._get_current_active_proxy_key()
                        if cur_key:
                            self._add_proxy_cooldown(cur_key)
                            self._record_proxy_stat(cur_key, success=False)
                        cooldown_json = json.dumps(self._get_active_cooldown_set())
                        strategy = int(self.get_setting("auto_switch_strategy", 0))
                        smart_json = json.dumps(self._get_smart_scores_dict()) if self.get_setting("smart_analysis_enabled", True) else ""
                        switched = _call_dex("pySwitchToNextProxy", cooldown_json, strategy, smart_json)
                        if switched:
                            if self._should_notify("notify_on_switch"):
                                run_on_ui_thread(
                                    lambda: BulletinHelper.show_info(L.g("media_stalled_switched"))
                                )
                            self._on_proxy_switched()
                except Exception:
                    pass

        t = threading.Thread(target=loop, daemon=True, name="ProxyMediaWatchdog")
        self._media_watchdog_thread = t
        t.start()

    def _stop_media_watchdog(self):
        self._watchdog_running = False

    def _start_startup_tasks(self):
        def worker():
            if self._stop_event.wait(8.0):
                return
            try:
                if bool(self.get_setting("offline_harvest_enabled", True)):
                    self._trigger_offline_harvest(force=False)
                from org.telegram.messenger import SharedConfig
                if not SharedConfig.isProxyEnabled():
                    return
                if self.get_setting("auto_clean_enabled", False) and self.get_setting("auto_clean_on_startup", False):
                    self._trigger_background_auto_clean()
                    if self._stop_event.wait(3.0):
                        return
                if self.get_setting("auto_add_enabled", False) and self.get_setting("auto_add_on_startup", False):
                    self._trigger_background_auto_scan(auto_add_on_finish=True)
            except Exception as e:
                self.log(f"Startup tasks error: {e}")

        threading.Thread(target=worker, daemon=True, name="ProxyStartupWorker").start()

    def _on_proxy_switched(self):
        try:
            from org.telegram.messenger import SharedConfig
            if not SharedConfig.isProxyEnabled():
                return
            if self.get_setting("auto_clean_enabled", False) and self.get_setting("auto_clean_on_switch", False):
                def _delayed_clean():
                    # Wait for VPN/proxy route transition to settle before probing saved proxies.
                    if self._stop_event.wait(12.0):
                        return
                    try:
                        from org.telegram.messenger import SharedConfig as _SC
                        if _SC.isProxyEnabled():
                            self._trigger_background_auto_clean()
                    except Exception:
                        pass
                threading.Thread(target=_delayed_clean, daemon=True, name="AutoCleanDelay").start()
            if self.get_setting("auto_add_enabled", False) and self.get_setting("auto_add_on_switch", False):
                self._trigger_background_auto_scan(auto_add_on_finish=True)
        except Exception as e:
            self.log(f"_on_proxy_switched error: {e}")

    def _trigger_background_auto_clean(self):
        if getattr(self, "_is_auto_cleaning", False):
            return
        try:
            from org.telegram.messenger import SharedConfig
            if not SharedConfig.isProxyEnabled():
                return
        except Exception:
            return

        self._is_auto_cleaning = True

        def worker():
            try:
                from org.telegram.messenger import SharedConfig
                if not SharedConfig.isProxyEnabled():
                    return
                if dex.loaded:
                    safe = bool(self.get_setting("safe_clean_enabled", True))
                    prot_keys = self._get_recently_added_keys() if safe else []
                    net_ctx = self._net_context_key()
                    # Dry-run first so background cleanup respects strikes_limit instead of deleting on one failure.
                    res_str = dex.call("pyRemoveDeadProxies", 2500, safe, json.dumps(prot_keys), True)
                    if res_str:
                        data = json.loads(str(res_str))
                        aborted = data.get("aborted", False)
                        kept = data.get("kept", 0)
                        deleted = 0
                        if not aborted:
                            alive_keys = data.get("aliveKeys") or []
                            dead_keys = data.get("deadKeys") or []
                            dead_links = data.get("deadLinks") or []
                            for k in alive_keys:
                                self._record_proxy_strike(str(k).lower(), True, ctx=net_ctx)
                            for idx, k in enumerate(dead_keys):
                                k_norm = str(k).lower()
                                reached_limit = self._record_proxy_strike(k_norm, False, ctx=net_ctx)
                                if reached_limit and idx < len(dead_links) and dead_links[idx]:
                                    if dex.call("pyRemoveProxyByLink", str(dead_links[idx])):
                                        deleted += 1
                            if deleted > 0 and self._should_notify("notify_on_clean"):
                                d_cnt = deleted
                                k_cnt = max(0, int(kept))
                                run_on_ui_thread(
                                    lambda: BulletinHelper.show_info(L.g("auto_cleaned_dead", d_cnt, k_cnt))
                                )
                            if bool(self.get_setting("auto_sort_by_ping", True)):
                                self._sort_tg_proxies_by_ping(silent=True)
            except Exception as e:
                self.log(f"Auto clean error: {e}")
            finally:
                self._is_auto_cleaning = False

        threading.Thread(target=worker, daemon=True, name="AutoCleanDeadWorker").start()

    def _trigger_background_auto_scan(self, auto_add_on_finish=True):
        if getattr(self, "_is_auto_scanning", False) or getattr(self, "_is_scanning", False):
            return
        try:
            from org.telegram.messenger import SharedConfig
            if not SharedConfig.isProxyEnabled():
                return
        except Exception:
            return

        self._is_auto_scanning = True

        def worker():
            try:
                from org.telegram.messenger import SharedConfig
                if not SharedConfig.isProxyEnabled():
                    return
                channels = [c for c in self._get_channels_config() if c.get("enabled", True)]
                if not channels:
                    return
                depth = self._get_depth_days()
                alive = self._perform_scan(channels, depth, max_batches=6)
                if alive:
                    whitelist = self._get_whitelist()
                    if whitelist:
                        alive = [p for p in alive if p.get("country_code", "").upper() in whitelist]
                if alive and auto_add_on_finish:
                    from org.telegram.messenger import SharedConfig
                    if not SharedConfig.isProxyEnabled():
                        return
                    links = [p.get("link") or p.get("url") for p in alive if (p.get("link") or p.get("url"))]
                    if links:
                        added = dex.call("pyAddAllProxies", json.dumps(links))
                        if added is not None and int(added) > 0:
                            self._record_added_proxies(alive)
                            self._enforce_proxy_limit()
                            if self._should_notify("notify_on_add"):
                                cnt = int(added)
                                run_on_ui_thread(
                                    lambda: BulletinHelper.show_info(L.g("auto_scan_added", cnt))
                                )
            except Exception as e:
                self.log(f"Auto scan error: {e}")
            finally:
                self._is_auto_scanning = False

        threading.Thread(target=worker, daemon=True, name="AutoScanWorker").start()

    def _load_saved_results(self):
        try:
            raw = self.get_setting("last_scan_results", "[]")
            self._last_results = json.loads(raw)
        except Exception:
            self._last_results = []

    def _save_results(self, results):
        self._last_results = results
        try:
            self.set_setting("last_scan_results", json.dumps(results))
            self.set_setting("last_scan_time", int(time.time()))
        except Exception:
            pass
        if results:
            self._update_doomsday_cache(results)

    def _get_doomsday_cache(self):
        raw = self.get_setting("doomsday_proxy_cache", "{}")
        now = int(time.time())
        ttl_7d = 7 * 86400
        try:
            data = json.loads(raw) if isinstance(raw, str) else (raw if isinstance(raw, dict) else {})
        except Exception:
            data = {}
        cleaned = {}
        for k, v in data.items():
            if not isinstance(v, dict):
                continue
            last_alive = int(v.get("last_alive_ts") or 0)
            if last_alive > 0 and (now - last_alive) < ttl_7d:
                cleaned[k] = v
        if len(cleaned) != len(data):
            try:
                self.set_setting("doomsday_proxy_cache", json.dumps(cleaned))
            except Exception:
                pass
        return cleaned

    def _save_doomsday_cache(self, cache):
        try:
            if len(cache) > 1500:
                items = sorted(cache.items(), key=lambda kv: (int(kv[1].get("last_alive_ts", 0)), -int(kv[1].get("ping", 9999))), reverse=True)[:1500]
                cache = dict(items)
            self.set_setting("doomsday_proxy_cache", json.dumps(cache))
        except Exception:
            pass

    def _update_doomsday_cache(self, proxies):
        if not proxies:
            return
        now = int(time.time())
        cache = self._get_doomsday_cache()
        changed = False
        for p in proxies:
            if not isinstance(p, dict):
                continue
            srv = str(p.get("server") or "").strip().lower()
            try:
                prt = int(p.get("port") or 0)
            except Exception:
                prt = 0
            link = str(p.get("link") or p.get("url") or "").strip()
            if not srv or prt <= 0 or not link:
                continue
            key = f"{srv}:{prt}"
            prev = cache.get(key, {})
            entry = {
                "server": srv,
                "port": prt,
                "link": link,
                "type": str(p.get("type") or prev.get("type") or "mtproto"),
                "secret": str(p.get("secret") or prev.get("secret") or ""),
                "user": str(p.get("user") or prev.get("user") or ""),
                "pass": str(p.get("pass") or prev.get("pass") or ""),
                "ping": int(p.get("ping") or prev.get("ping") or 0),
                "country_code": str(p.get("country_code") or prev.get("country_code") or ""),
                "flag": str(p.get("flag") or p.get("country_flag") or prev.get("flag") or ""),
                "first_seen_ts": int(prev.get("first_seen_ts") or now),
                "last_alive_ts": now,
            }
            cache[key] = entry
            changed = True
        if changed:
            self._save_doomsday_cache(cache)

    def _get_doomsday_candidates(self, only_tls=False):
        cache = self._get_doomsday_cache()
        if not cache:
            return []
        vals = sorted(
            cache.values(),
            key=lambda x: (int(x.get("last_alive_ts", 0)), -int(x.get("ping", 9999) or 9999)),
            reverse=True,
        )
        if only_tls:
            vals = [
                c for c in vals
                if "socks" not in str(c.get("type", "")).lower()
                and int(c.get("port") or 0) == 443
                and _is_fake_tls_secret(c.get("secret", ""))
            ]
        return vals

    def _get_offline_raw_pool(self):
        raw = self.get_setting("offline_raw_pool", "{}")
        now = int(time.time())
        ttl_7d = 7 * 86400
        try:
            data = json.loads(raw) if isinstance(raw, str) else (raw if isinstance(raw, dict) else {})
        except Exception:
            data = {}
        cleaned = {}
        for k, v in data.items():
            if not isinstance(v, dict):
                continue
            hts = int(v.get("harvested_ts") or 0)
            if hts > 0 and (now - hts) < ttl_7d:
                cleaned[k] = v
        if len(cleaned) != len(data):
            try:
                self.set_setting("offline_raw_pool", json.dumps(cleaned))
            except Exception:
                pass
        return cleaned

    def _save_offline_raw_pool(self, pool):
        try:
            if len(pool) > 500:
                items = sorted(pool.items(), key=lambda kv: int(kv[1].get("harvested_ts", 0)), reverse=True)[:500]
                pool = dict(items)
            self.set_setting("offline_raw_pool", json.dumps(pool))
        except Exception:
            pass

    def _update_offline_raw_pool(self, proxies):
        if not proxies:
            return
        now = int(time.time())
        pool = self._get_offline_raw_pool()
        changed = False
        for p in proxies:
            if not isinstance(p, dict):
                continue
            srv = str(p.get("server") or "").strip().lower()
            try:
                prt = int(p.get("port") or 0)
            except Exception:
                prt = 0
            link = str(p.get("link") or p.get("url") or "").strip()
            if not srv or prt <= 0 or not link:
                continue
            key = f"{srv}:{prt}:{str(p.get('secret') or '').lower()}"
            prev = pool.get(key, {})
            pool[key] = {
                "server": srv,
                "port": prt,
                "link": link,
                "url": link,
                "type": str(p.get("type") or prev.get("type") or "MTProto"),
                "secret": str(p.get("secret") or prev.get("secret") or ""),
                "user": str(p.get("user") or prev.get("user") or ""),
                "pass": str(p.get("pass") or prev.get("pass") or ""),
                "source": str(p.get("source") or prev.get("source") or ""),
                "msg_link": str(p.get("msg_link") or prev.get("msg_link") or ""),
                "harvested_ts": now,
            }
            changed = True
        if changed:
            self._save_offline_raw_pool(pool)

    def _get_offline_stored_candidates(self, only_tls=False):
        verified = []
        seen = set()

        def _add_item(item, bucket):
            if not isinstance(item, dict):
                return
            srv = str(item.get("server") or "").strip().lower()
            try:
                prt = int(item.get("port") or 0)
            except Exception:
                prt = 0
            link = str(item.get("link") or item.get("url") or "").strip()
            if not srv or prt <= 0 or not link:
                return
            if only_tls:
                if "socks" in str(item.get("type", "")).lower() or prt != 443 or not _is_fake_tls_secret(item.get("secret", "")):
                    return
            k = (str(item.get("type") or "MTProto").lower(), srv, prt, str(item.get("secret") or "").lower())
            if k in seen:
                return
            seen.add(k)
            c = dict(item)
            c["link"] = link
            c["url"] = link
            bucket.append(c)

        for x in (getattr(self, "_last_results", None) or []):
            _add_item(x, verified)
        for x in self._get_doomsday_candidates(only_tls=only_tls):
            _add_item(x, verified)
        verified = self._filter_candidates_dead_and_host(verified, apply_host_limit=False)
        verified = self._prioritize_candidates_smart(verified)

        raw_pool = list(self._get_offline_raw_pool().values())
        raw_pool.sort(key=lambda x: int(x.get("harvested_ts", 0)), reverse=True)
        raw_list = []
        for x in raw_pool:
            _add_item(x, raw_list)
        raw_list = self._filter_candidates_dead_and_host(raw_list, apply_host_limit=False)
        raw_list = self._prioritize_candidates_smart(raw_list)

        return verified + raw_list

    def _trigger_offline_harvest(self, force=False, notify=False):
        if not force and not bool(self.get_setting("offline_harvest_enabled", True)):
            return
        if getattr(self, "_is_offline_harvesting", False):
            return
        if not force:
            last_h = int(self.get_setting("last_offline_harvest_time", 0) or 0)
            if int(time.time()) - last_h < 1800:
                return
        if not self._is_network_available():
            if notify:
                run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("offline_harvest_no_conn")))
            return

        self._is_offline_harvesting = True
        if notify:
            run_on_ui_thread(lambda: BulletinHelper.show_info(L.g("offline_harvest_started")))

        def worker():
            try:
                from concurrent.futures import ThreadPoolExecutor, as_completed

                conn_state = _call_dex("pyGetConnectionState")
                is_tg_online = conn_state in (3, 5)
                all_ch = self._get_channels_config()
                enabled_channels = [c for c in all_ch if not isinstance(c, dict) or c.get("enabled", True)]
                if not enabled_channels:
                    return

                target_channels = []
                for ch in enabled_channels:
                    ch_name = ch.get("chat", "") if isinstance(ch, dict) else str(ch)
                    is_url = (isinstance(ch, dict) and ch.get("type") == "url") or str(ch_name).lower().startswith(("http://", "https://"))
                    if is_tg_online or is_url:
                        target_channels.append(ch)

                if not is_tg_online:
                    self._pending_offline_harvest = True

                if not target_channels:
                    if notify:
                        run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("offline_harvest_no_conn")))
                    return

                only_tls = bool(self.get_setting("only_tls_enabled", False))
                depth = self._get_depth_days()
                harvested = {}
                with ThreadPoolExecutor(max_workers=min(5, max(1, len(target_channels)))) as pool:
                    futs = [
                        pool.submit(self._fetch_channel_candidates, ch, depth, 3, 50, False, only_tls)
                        for ch in target_channels
                    ]
                    for fut in as_completed(futs):
                        try:
                            cands, _ = fut.result()
                            for p in cands:
                                k = (p["type"], p["server"].lower(), p["port"], p["secret"])
                                if k not in harvested:
                                    harvested[k] = p
                        except Exception:
                            pass

                cands_list = self._filter_candidates_dead_and_host(list(harvested.values()), apply_host_limit=False)
                if cands_list:
                    self._update_offline_raw_pool(cands_list)
                    # Only run live network checks when forced or when Telegram proxy is enabled.
                    # While proxy is OFF, keep harvesting strictly passive so VPN doesn't skew results.
                    proxy_on_now = False
                    try:
                        from org.telegram.messenger import SharedConfig
                        proxy_on_now = bool(SharedConfig.isProxyEnabled())
                    except Exception:
                        pass
                    if force or proxy_on_now:
                        cands_list = self._prioritize_candidates_smart(cands_list)
                        alive_all = []
                        to_verify = cands_list[:120]
                        for i in range(0, len(to_verify), 60):
                            chunk = to_verify[i:i + 60]
                            res = _batch_check_candidates(chunk, timeout_ms=2500)
                            if res:
                                alive_all.extend(res)
                        if alive_all:
                            alive_all.sort(key=lambda x: x.get("ping", 999999))
                            self._update_doomsday_cache(alive_all)
                            if not getattr(self, "_last_results", None):
                                self._save_results(alive_all)
                    if is_tg_online:
                        self._pending_offline_harvest = False
                    self.set_setting("last_offline_harvest_time", int(time.time()))

                if notify:
                    ver_cnt = len(self._get_doomsday_cache())
                    raw_cnt = len(self._get_offline_raw_pool())
                    run_on_ui_thread(lambda: BulletinHelper.show_success(L.g("offline_harvest_done", ver_cnt, raw_cnt)))
            except Exception as e:
                self.log(f"Offline harvest error: {e}")
            finally:
                self._is_offline_harvesting = False

        threading.Thread(target=worker, daemon=True, name="OfflineProxyHarvest").start()

    def _open_offline_vault_actions(self, *args):
        view = args[0] if args else None
        act, _frag = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        stored = self._get_offline_stored_candidates(only_tls=bool(self.get_setting("only_tls_enabled", False)))
        if not stored:
            BulletinHelper.show_info(L.g("offline_vault_empty"))
            return
        plugin = self
        b = AlertDialogBuilder(act)
        b.set_title(L.g("offline_vault_clear_confirm_title"))
        b.set_message(L.g("offline_vault_clear_confirm_msg", len(stored)))

        def on_clear(d, w):
            d.dismiss()
            plugin.set_setting("offline_raw_pool", "{}")
            plugin.set_setting("doomsday_proxy_cache", "{}")
            plugin._rebuild_settings_ui()
            BulletinHelper.show_info(L.g("offline_vault_cleared"))

        b.set_positive_button(L.g("offline_vault_clear_btn"), on_clear)
        b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        b.show()

    DEFAULT_BASE_CHANNELS = [
        {"url": "https://t.me/webproxy", "flag": 1},
        {"url": "https://t.me/ProxyMTProto", "flag": 1},
        {"url": "https://t.me/ProxyFree_Ru", "flag": 1},
        {"url": "https://t.me/RaViraNet/16", "flag": 1},
        {"url": "https://t.me/wildVF/65", "flag": 1},
        {"url": "https://t.me/urlsources/43266", "flag": 1},
        {"url": "https://t.me/urlsources/33189", "flag": 0},
    ]

    def _load_base_channels(self):
        cached = self.get_setting("cached_base_channels", None)
        if cached:
            try:
                data = _safe_json_loads(cached)
                if isinstance(data, list) and data:
                    return data
            except Exception:
                pass
        return list(self.DEFAULT_BASE_CHANNELS)

    def _preload_remote_configs(self):
        def _bg():
            # 1. Base channels
            if bool(self.get_setting("auto_update_sources", True)):
                try:
                    urls = [
                        "https://raw.githubusercontent.com/MaxExteraPlugins/proxy_manager/main/base_proxy.json",
                        "https://github.com/MaxExteraPlugins/proxy_manager/raw/main/base_proxy.json",
                    ]
                    for url in urls:
                        try:
                            text = _fetch_url_text(url)
                            if text:
                                data = _safe_json_loads(text)
                                if data:
                                    chs = data.get("base_channels", [])
                                    if chs and isinstance(chs, list):
                                        self.set_setting("cached_base_channels", json.dumps(chs))
                                        if not self.get_setting("channels_customized", False):
                                            new_cfg = []
                                            for t in chs:
                                                p = _parse_channel_token(t)
                                                if p and not any(c.get("chat") == p["chat"] and c.get("topic_id") == p["topic_id"] for c in new_cfg):
                                                    new_cfg.append(p)
                                            if new_cfg:
                                                self.set_setting("channels_config", json.dumps(new_cfg))
                                        break
                        except Exception as e:
                            self.log(f"Base channels fetch error for {url}: {e}")
                except Exception as e:
                    self.log(f"Preload base channels error: {e}")

            # 2. Sponsors
            try:
                urls = [
                    "https://raw.githubusercontent.com/MaxExteraPlugins/proxy_manager/main/proxy_sponsors.json",
                    "https://github.com/MaxExteraPlugins/proxy_manager/raw/main/proxy_sponsors.json",
                ]
                for url in urls:
                    try:
                        text = _fetch_url_text(url)
                        if text:
                            data = _safe_json_loads(text)
                            if data and "channels" in data:
                                chs = data.get("channels", [])
                                if chs and isinstance(chs, list):
                                    self._cached_sponsors = chs
                                    self.set_setting("cached_sponsors", json.dumps(chs))
                                    self.log(f"Sponsors updated successfully: {len(chs)} channels")
                                    break
                    except Exception as e:
                        self.log(f"Sponsors fetch error for {url}: {e}")
            except Exception as e:
                self.log(f"Preload sponsors error: {e}")

        threading.Thread(target=_bg, daemon=True).start()

    def _get_channels_config(self):
        raw = self.get_setting("channels_config", None)
        if raw:
            try:
                data = _safe_json_loads(raw)
                if isinstance(data, list) and data:
                    return data
            except Exception:
                pass

        base = self._load_base_channels()
        res = []
        for t in base:
            parsed = _parse_channel_token(t)
            if parsed and not any(c.get("chat") == parsed["chat"] and c.get("topic_id") == parsed["topic_id"] for c in res):
                res.append(parsed)
        if res:
            try:
                self.set_setting("channels_config", json.dumps(res))
            except Exception:
                pass
            return res

        legacy_str = self.get_setting("channels_input", "https://t.me/webproxy, https://t.me/ProxyMTProto, https://t.me/ProxyFree_Ru")
        tokens = re.split(r"[\s,;\n]+", legacy_str.strip())
        res = []
        for t in tokens:
            parsed = _parse_channel_token(t)
            if parsed and not any(c.get("chat") == parsed["chat"] and c.get("topic_id") == parsed["topic_id"] for c in res):
                res.append(parsed)
        return res

    def _set_channels_config(self, cfg_list):
        self.set_setting("channels_customized", True)
        self.set_setting("channels_config", json.dumps(cfg_list))
        tokens = []
        for c in cfg_list:
            if c.get("topic_id"):
                tokens.append(f"{c['chat']}:{c['topic_id']}")
            else:
                tokens.append(c["chat"])
        self.set_setting("channels_input", ", ".join(tokens))

    def _get_channel_tokens(self):
        return self._get_channels_config()

    def _set_channel_tokens(self, tokens):
        cfg = []
        for t in tokens:
            if isinstance(t, dict):
                cfg.append(t)
            else:
                p = _parse_channel_token(t)
                if p:
                    cfg.append(p)
        self._set_channels_config(cfg)

    def _get_depth_days(self):
        depth_idx = self.get_setting("search_depth", 0)
        depth_map = {0: 1, 1: 3, 2: 7}
        return depth_map.get(depth_idx, 1)

    def _show_loading_dialog(self, act):
        self._scan_minimized = False
        def show():
            try:
                alert_type = getattr(AlertDialogBuilder, "ALERT_TYPE_LOADING", None)
                if alert_type is not None:
                    builder = AlertDialogBuilder(act, alert_type)
                else:
                    builder = AlertDialogBuilder(act)
                builder.set_title(L.g("scan_progress_title"))
                init_msg = getattr(self, "_last_progress_message", None) or L.g("scan_progress_title")
                try:
                    builder.set_message(init_msg)
                except Exception:
                    pass
                builder.set_neutral_button(L.g("minimize"), lambda bld, w: self._minimize_scan(bld))
                builder.set_negative_button(L.g("cancel"), lambda bld, w: self._cancel_check(bld))
                dialog = builder.show()
                self._loading_dialog = dialog
                self._loading_builder = builder
                try:
                    raw = dialog.get_dialog() if hasattr(dialog, "get_dialog") else dialog
                    if hasattr(dialog, "set_progress"):
                        dialog.set_progress(self._progress)
                    if raw and hasattr(raw, "setProgress"):
                        raw.setProgress(self._progress)
                    if raw and hasattr(raw, "setCancelable"):
                        raw.setCancelable(False)
                    elif hasattr(dialog, "setCancelable"):
                        dialog.setCancelable(False)
                except Exception:
                    pass
            except Exception as e:
                self.log(f"Error showing loading dialog: {e}")
        run_on_ui_thread(show)

    def _minimize_scan(self, dialog):
        self._scan_minimized = True
        try:
            if dialog:
                dialog.dismiss()
        except Exception:
            pass
        self._loading_dialog = None
        self._loading_builder = None
        BulletinHelper.show_info(L.g("scan_minimized"))

    def _cancel_check(self, dialog):
        self._cancel_scan = True
        self._is_scanning = False
        self._scan_token = getattr(self, "_scan_token", 0) + 1
        try:
            if dialog:
                dialog.dismiss()
        except Exception:
            pass
        self._loading_dialog = None
        self._loading_builder = None
        BulletinHelper.show_info(L.g("scan_cancelled"))

    def _set_progress(self, percent, message):
        self._progress = max(0, min(int(percent), 100))
        self._last_progress_message = message
        def update():
            try:
                dlg = self._loading_dialog
                if dlg:
                    raw = dlg.get_dialog() if hasattr(dlg, "get_dialog") else dlg
                    try:
                        if hasattr(dlg, "set_progress"):
                            dlg.set_progress(self._progress)
                        elif hasattr(dlg, "setProgress"):
                            dlg.setProgress(self._progress)
                        if raw and hasattr(raw, "setProgress"):
                            raw.setProgress(self._progress)
                    except Exception:
                        pass
                    try:
                        if raw and hasattr(raw, "setMessage"):
                            raw.setMessage(message)
                        elif hasattr(dlg, "set_message"):
                            dlg.set_message(message)
                    except Exception:
                        pass
            except Exception:
                pass
        run_on_ui_thread(update)

    def _dismiss_loading_dialog(self):
        def _dismiss():
            try:
                if self._loading_dialog:
                    self._loading_dialog.dismiss()
                self._loading_dialog = None
                self._loading_builder = None
            except Exception:
                pass
        run_on_ui_thread(_dismiss)

    def create_settings(self):
        try:
            items = self._inner_create_settings()
            if hasattr(self, "_channel_helper"):
                items = self._channel_helper.append_settings(items)
            return items
        except Exception as e:
            self.log(f"proxy_manager create_settings error: {e}")
            return [
                Header(text=L.g("title")),
                Text(
                    text=L.g("settings_err"),
                    subtext=str(e),
                    icon="msg_info",
                ),
            ]

    INTERVAL_CHOICES = [
        (60, "1 час"),
        (120, "2 часа"),
        (360, "6 часов"),
        (720, "12 часов"),
        (1440, "1 день"),
        (4320, "3 дня"),
        (7200, "5 дней"),
        (10080, "7 дней"),
    ]

    COOLDOWN_CHOICES = [
        (300, "5 минут"),
        (900, "15 минут"),
        (1800, "30 минут"),
        (3600, "1 час"),
    ]

    MAX_COUNT_CHOICES = [10, 20, 30, 50, 100, 150, 200, 300]

    STRATEGY_CHOICES = [
        (0, "Наименьший пинг"),
        (1, "Случайный рабочий"),
        (2, "По порядку в списке"),
    ]

    LIMIT_POLICY_CHOICES = [
        (0, "Заменять нерабочие"),
        (1, "Заменять старые новыми"),
    ]

    MEDIA_STALL_CHOICES = [
        (3, "3 сек (Очень быстро)"),
        (5, "5 сек (Быстро)"),
        (8, "8 сек (По умолчанию)"),
        (12, "12 сек (Умеренно)"),
        (15, "15 сек (Медленно)"),
        (20, "20 сек (Для медленной сети)"),
    ]

    NO_CONN_DELAY_CHOICES = [
        (2, "2 сек (Быстро)"),
        (3, "3 сек (По умолчанию)"),
        (5, "5 сек"),
        (8, "8 сек"),
        (12, "12 сек"),
        (15, "15 сек"),
    ]

    def _pick_int_setting(self, key, title, choices, fmt_fn, *args):
        view = args[0] if args else None
        act, _ = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        b = AlertDialogBuilder(act)
        b.set_title(title)
        labels = [fmt_fn(v) for v in choices]
        plugin = self

        def on_pick(d, which):
            d.dismiss()
            if 0 <= which < len(choices):
                plugin.set_setting(key, int(choices[which]))
                plugin._rebuild_settings_ui()

        b.set_items(labels, on_pick)
        b.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        b.show()

    def _pick_str_setting(self, key, title, choices, on_done=None, *args):
        view = args[0] if args else None
        act, _ = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        b = AlertDialogBuilder(act)
        b.set_title(title)
        labels = [c[1] for c in choices]
        plugin = self

        def on_pick(d, which):
            d.dismiss()
            if 0 <= which < len(choices):
                plugin.set_setting(key, choices[which][0])
                if on_done:
                    try:
                        on_done()
                    except Exception:
                        pass
                plugin._rebuild_settings_ui()

        b.set_items(labels, on_pick)
        b.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        b.show()

    def _get_network_profiles(self):
        raw = self.get_setting("network_profiles", "[]")
        try:
            data = json.loads(raw) if isinstance(raw, str) else (raw if isinstance(raw, list) else [])
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save_network_profiles(self, profiles):
        try:
            self.set_setting("network_profiles", json.dumps(profiles))
        except Exception:
            pass

    def _apply_wizard_profile_settings(self):
        list_mode = str(self.get_setting("wizard_list_mode", "both"))
        uses_vpn = bool(self.get_setting("wizard_uses_vpn", False))
        conn_type = str(self.get_setting("wizard_conn_type", "mixed"))
        single_list = list_mode in ("black", "white")
        single_conn = conn_type in ("wifi", "mobile")
        if single_list and (not uses_vpn) and single_conn:
            self.set_setting("strikes_limit", 2)
        else:
            self.set_setting("strikes_limit", 4)

    def _calibrate_current_network(self, net_type, list_mode, vpn_on, label="", on_done=None):
        plugin = self

        def worker():
            tested = 0
            alive = 0
            avg_ping = 0
            try:
                proxies = plugin._get_current_telegram_proxies()
                if not proxies and getattr(plugin, "_last_results", None):
                    proxies = list(plugin._last_results[:10])
                sample = proxies[:10] if proxies else []
                tested = len(sample)
                if sample:
                    res = _batch_check_candidates(sample, timeout_ms=2500)
                    alive = len(res)
                    if alive > 0:
                        avg_ping = int(sum(int(p.get("ping", 0)) for p in res) / alive)
                        for p in res:
                            plugin._record_proxy_stat(p, success=True)
            except Exception as e:
                plugin.log(f"calibrate err: {e}")

            top_ports = []
            top_protos = []
            try:
                if alive > 0:
                    p_counts = {}
                    pr_counts = {}
                    for p in res:
                        prt = str(p.get("port") or "")
                        if prt:
                            p_counts[prt] = p_counts.get(prt, 0) + 1
                        feat = plugin._extract_proxy_features(p)
                        if feat and feat.get("proto"):
                            pr_counts[feat["proto"]] = pr_counts.get(feat["proto"], 0) + 1
                    top_ports = [k for k, _ in sorted(p_counts.items(), key=lambda x: x[1], reverse=True)[:3]]
                    top_protos = [k for k, _ in sorted(pr_counts.items(), key=lambda x: x[1], reverse=True)[:2]]
            except Exception:
                pass

            profiles = plugin._get_network_profiles()
            profiles.append({
                "label": label or f"Сеть #{len(profiles) + 1}",
                "net": net_type,
                "list_mode": list_mode,
                "vpn": bool(vpn_on),
                "tested_count": tested,
                "alive_count": alive,
                "avg_ping": avg_ping,
                "top_ports": top_ports,
                "top_protos": top_protos,
                "ts": int(time.time()),
            })
            plugin._save_network_profiles(profiles)
            if on_done:
                run_on_ui_thread(lambda: on_done(tested, alive, avg_ping))

        threading.Thread(target=worker, daemon=True).start()

    def _open_add_network_profile_dialog(self, view=None):
        act, _ = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        plugin = self
        st = {"net": "wifi", "list_mode": "both", "vpn": False}

        def ask_vpn():
            b3 = AlertDialogBuilder(act)
            b3.set_title("Шаг 3/3: VPN включён?")
            b3.set_items(["Без VPN", "С VPN"], lambda d, w: (
                d.dismiss(),
                st.update({"vpn": (w == 1)}),
                BulletinHelper.show_info("Анализирую сеть и прокси..."),
                plugin._calibrate_current_network(
                    st["net"], st["list_mode"], st["vpn"],
                    on_done=lambda t, a, p: (
                        BulletinHelper.show_success(f"Профиль добавлен ({a}/{t} ок, ~{p} мс)"),
                        self._rebuild_settings_ui(),
                    ),
                ),
            ))
            b3.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
            b3.show()

        def ask_list():
            b2 = AlertDialogBuilder(act)
            b2.set_title("Шаг 2/3: Какие списки работают?")
            opts = [("black", "Только Чёрные"), ("white", "Только Белые"), ("both", "И Чёрные, и Белые"), ("unknown", "Не знаю")]
            b2.set_items([o[1] for o in opts], lambda d, w: (d.dismiss(), st.update({"list_mode": opts[w][0]}), ask_vpn()))
            b2.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
            b2.show()

        b1 = AlertDialogBuilder(act)
        b1.set_title("Шаг 1/3: Тип сети")
        b1.set_items(["Wi-Fi", "Мобильная сеть"], lambda d, w: (d.dismiss(), st.update({"net": "wifi" if w == 0 else "mobile"}), ask_list()))
        b1.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        b1.show()

    def _on_network_profile_click(self, idx_p, view=None):
        act, _ = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        profiles = self._get_network_profiles()
        if not (0 <= idx_p < len(profiles)):
            return
        prof = profiles[idx_p]
        plugin = self
        b = AlertDialogBuilder(act)
        b.set_title(prof.get("label", f"Профиль #{idx_p + 1}"))
        b.set_items(["Перекалибровать сейчас", "Удалить профиль"], lambda d, w: (
            d.dismiss(),
            (
                BulletinHelper.show_info("Калибрую сеть..."),
                plugin._calibrate_current_network(
                    prof.get("net", "wifi"), prof.get("list_mode", "both"), prof.get("vpn", False),
                    label=prof.get("label", ""),
                    on_done=lambda t, a, p: (BulletinHelper.show_success(f"Обновлено: {a}/{t} ок"), plugin._rebuild_settings_ui()),
                ),
            ) if w == 0 else (
                profiles.pop(idx_p),
                plugin._save_network_profiles(profiles),
                plugin._rebuild_settings_ui(),
                BulletinHelper.show_info("Профиль удалён"),
            ),
        ))
        b.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        b.show()

    def _rebuild_settings_ui(self):
        def _do_bg():
            try:
                PluginsController = jclass("com.exteragram.messenger.plugins.PluginsController")
                PluginsController.getInstance().loadPluginSettings(__id__)
            except Exception as e:
                self.log(f"_rebuild_settings_ui loadPluginSettings err: {e}")
            try:
                def _fallback_ui():
                    try:
                        from client_utils import get_last_fragment
                        f = get_last_fragment()
                        if f is not None and hasattr(f, "rebuildUI"):
                            f.rebuildUI()
                    except Exception:
                        pass
                run_on_ui_thread(_fallback_ui)
            except Exception:
                pass
        try:
            threading.Thread(target=_do_bg, daemon=True, name="PM-ReloadSettings").start()
        except Exception:
            pass

    def _open_setup_wizard(self, start_step=None, act_arg=None):
        if getattr(self, "_wizard_dialog_open", False):
            return
        act, _ = _get_context_and_fragment(act_arg)
        if not act:
            act = _get_act()
        if not act:
            return

        try:
            Dialog = jclass("android.app.Dialog")
            R_android = jclass("android.R$style")
            FrameLayout = jclass("android.widget.FrameLayout")
            LinearLayout = jclass("android.widget.LinearLayout")
            ScrollView = jclass("android.widget.ScrollView")
            TextView = jclass("android.widget.TextView")
            EditText = jclass("android.widget.EditText")
            GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
            ValueAnimator = jclass("android.animation.ValueAnimator")
            ArgbEvaluator = jclass("android.animation.ArgbEvaluator")
            DecelerateInterpolator = jclass("android.view.animation.DecelerateInterpolator")
            Gravity = jclass("android.view.Gravity")
            TypedValue = jclass("android.util.TypedValue")
            Color = jclass("android.graphics.Color")
            LayoutHelper = jclass("org.telegram.ui.Components.LayoutHelper")
            dp = AndroidUtilities.dp
            pal = _M3Palette.resolve(act)

            dlg = Dialog(act, R_android.Theme_Black_NoTitleBar_Fullscreen)
            self._wizard_dialog_open = True
            self._wizard_dlg = dlg

            root = FrameLayout(act)
            root.setBackgroundColor(pal.surface)
            anim = None

            status_top = _m3_status_top()
            nav_bottom = _m3_nav_bottom()

            content_wrap = LinearLayout(act)
            content_wrap.setOrientation(LinearLayout.VERTICAL)
            content_wrap.setGravity(Gravity.CENTER)
            content_wrap.setClipToPadding(False)
            content_wrap.setPadding(dp(24), dp(64) + status_top, dp(24), dp(36) + nav_bottom)

            scroll = ScrollView(act)
            scroll.setFillViewport(True)
            scroll.setClipToPadding(False)
            scroll.setVerticalScrollBarEnabled(False)
            scroll.addView(content_wrap, FrameLayout.LayoutParams(-1, -1))
            root.addView(scroll, FrameLayout.LayoutParams(-1, -1))

            top_margin_dp = 14
            try:
                if status_top > 0 and AndroidUtilities.density > 0:
                    top_margin_dp = 12 + int(status_top / float(AndroidUtilities.density))
            except Exception:
                pass

            # Top-left "Back" M3 pill button
            View = jclass("android.view.View")
            back_tv = TextView(act)
            back_tv.setText("← Назад")
            back_tv.setAllCaps(False)
            back_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14)
            back_tv.setTextColor(pal.onSurfaceVariant)
            back_tv.setTypeface(AndroidUtilities.getTypeface(AndroidUtilities.TYPEFACE_ROBOTO_MEDIUM))
            back_tv.setPadding(dp(16), dp(9), dp(16), dp(9))
            back_tv.setBackground(_m3_ripple(pal.surfaceContainerHigh, pal.rippleOnSurface, 999, 999, 0))
            back_tv.setClickable(True)
            back_tv.setFocusable(True)
            back_tv.setVisibility(View.GONE)
            root.addView(back_tv, LayoutHelper.createFrame(-2, -2, Gravity.TOP | Gravity.LEFT, 16, top_margin_dp, 0, 0))

            # Top-right "Later" M3 pill button
            later_tv = TextView(act)
            later_tv.setText("Позже")
            later_tv.setAllCaps(False)
            later_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14)
            later_tv.setTextColor(pal.onSurfaceVariant)
            later_tv.setTypeface(AndroidUtilities.getTypeface(AndroidUtilities.TYPEFACE_ROBOTO_MEDIUM))
            later_tv.setPadding(dp(16), dp(9), dp(16), dp(9))
            later_tv.setBackground(_m3_ripple(pal.surfaceContainerHigh, pal.rippleOnSurface, 999, 999, 0))
            later_tv.setClickable(True)
            later_tv.setFocusable(True)

            _closing = [False]

            def _stop_anims():
                try:
                    content_wrap.animate().cancel()
                except Exception:
                    pass
                try:
                    if anim is not None:
                        anim.removeAllUpdateListeners()
                        anim.cancel()
                except Exception:
                    pass

            def _close_wizard():
                if _closing[0]:
                    return
                _closing[0] = True
                self._wizard_dialog_open = False
                _stop_anims()
                try:
                    if dlg.isShowing():
                        dlg.dismiss()
                except Exception:
                    pass

            later_tv.setOnClickListener(OnClickListener(lambda v: (_m3_haptic(v), _close_wizard())))
            root.addView(later_tv, LayoutHelper.createFrame(-2, -2, Gravity.TOP | Gravity.RIGHT, 0, top_margin_dp, 16, 0))

            class _OnDismiss(dynamic_proxy(jclass("android.content.DialogInterface$OnDismissListener"))):
                def onDismiss(self, _d):
                    self._wizard_dialog_open = False
                    self._wizard_dlg = None
                    self._wizard_dismiss_listener = None
                    _stop_anims()
                    try:
                        AndroidUtilities.runOnUIThread(_make_runnable(self._rebuild_settings_ui), 120)
                    except Exception:
                        pass

            self._wizard_dismiss_listener = _OnDismiss()
            dlg.setOnDismissListener(self._wizard_dismiss_listener)
            dlg.setContentView(root)
            dlg.show()

            plugin = self
            interp = DecelerateInterpolator()

            def _swap_content(build_fn):
                def _do():
                    content_wrap.removeAllViews()
                    build_fn()
                    content_wrap.setAlpha(0.0)
                    content_wrap.setTranslationY(float(dp(12)))
                    content_wrap.animate().alpha(1.0).translationY(0.0).setDuration(350).setInterpolator(interp).start()
                if content_wrap.getChildCount() > 0:
                    content_wrap.animate().alpha(0.0).setDuration(220).withEndAction(_make_runnable(_do)).start()
                else:
                    _do()

            def _make_title(txt):
                tv = TextView(act)
                tv.setText(txt)
                tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 24)
                tv.setTextColor(pal.onSurface)
                tv.setGravity(Gravity.CENTER)
                try:
                    tv.setTypeface(AndroidUtilities.bold())
                except Exception:
                    pass
                return tv

            def _make_sub(txt):
                tv = TextView(act)
                tv.setText(txt)
                tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 14.5)
                tv.setTextColor(pal.onSurfaceVariant)
                tv.setGravity(Gravity.CENTER)
                return tv

            def _make_choice_btn(txt, accent=False, on_tap=None):
                btn = TextView(act)
                btn.setText(txt)
                btn.setAllCaps(False)
                btn.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.5)
                btn.setGravity(Gravity.CENTER)
                btn.setPadding(dp(20), dp(15), dp(20), dp(15))
                btn.setClickable(True)
                btn.setFocusable(True)
                btn.setElevation(0.0)
                if accent:
                    btn.setTextColor(pal.onPrimary)
                    btn.setBackground(_m3_ripple(pal.primary, pal.rippleOnPrimary, 999, 999, 0))
                else:
                    btn.setTextColor(pal.onSurface)
                    btn.setBackground(_m3_ripple(pal.surfaceContainerHigh, pal.rippleOnSurface, 999, 999, 0))
                try:
                    btn.setTypeface(AndroidUtilities.getTypeface(AndroidUtilities.TYPEFACE_ROBOTO_MEDIUM))
                except Exception:
                    pass
                if on_tap:
                    btn.setOnClickListener(OnClickListener(lambda v: (_m3_haptic(v), on_tap())))
                return btn

            step_history = []
            current_step = [None]
            cal_state = {"queue": None, "idx": -1}

            def _update_back_btn():
                try:
                    has_back = bool(step_history) or (cal_state["queue"] is not None and cal_state["idx"] >= 0) or (current_step[0] is not None and current_step[0] > 1)
                    back_tv.setVisibility(View.VISIBLE if has_back else View.GONE)
                except Exception:
                    pass

            def _go_back():
                if cal_state["queue"] is not None and cal_state["idx"] >= 0:
                    if cal_state["idx"] > 0:
                        _run_cal_step(cal_state["queue"], cal_state["idx"] - 1)
                        return
                    else:
                        cal_state["queue"] = None
                        cal_state["idx"] = -1
                        _go_step(4, push_history=False)
                        return
                if step_history:
                    prev_id = step_history.pop()
                    _go_step(prev_id, push_history=False)
                else:
                    fallback_prev = {11: 1, 2: 1, 3: 2, 4: 3, 50: 4, 51: 50, 52: 50, 525: 52, 53: 525, 6: 53, 61: 6, 7: 6}.get(current_step[0])
                    if fallback_prev is not None:
                        _go_step(fallback_prev, push_history=False)
                    else:
                        _update_back_btn()

            back_tv.setOnClickListener(OnClickListener(lambda v: (_m3_haptic(v), _go_back())))

            def _go_step(step_id, push_history=True):
                cal_state["queue"] = None
                cal_state["idx"] = -1
                if push_history and current_step[0] is not None and current_step[0] != 0 and current_step[0] != step_id:
                    step_history.append(current_step[0])
                current_step[0] = int(step_id)
                _update_back_btn()
                plugin.set_setting("setup_step", int(step_id))
                if step_id == 0:
                    def _intro():
                        t = _make_title("Давайте настроим всё под вас")
                        t.setAlpha(0.0)
                        t.setTranslationY(float(dp(14)))
                        content_wrap.addView(t, LayoutHelper.createLinear(-1, -2))
                        t.animate().alpha(1.0).translationY(0.0).setDuration(900).setInterpolator(interp).start()
                        def _next():
                            time.sleep(2.1)
                            run_on_ui_thread(lambda: _go_step(1) if getattr(plugin, "_wizard_dialog_open", False) else None)
                        threading.Thread(target=_next, daemon=True).start()
                    _swap_content(_intro)
                elif step_id == 1:
                    def _s1():
                        content_wrap.addView(_make_title("Какой режим вам больше нравится?"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 12))
                        content_wrap.addView(_make_sub("Выберите удобный способ хранения прокси"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 26))
                        content_wrap.addView(_make_choice_btn("Несколько рабочих прокси за пазухой", True, lambda: (plugin.set_setting("proxy_limit_enabled", True), _go_step(11))), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 12))
                        content_wrap.addView(_make_choice_btn("Собирать все рабочие прокси", False, lambda: (plugin.set_setting("proxy_limit_enabled", False), _go_step(50))), LayoutHelper.createLinear(-1, -2))
                    _swap_content(_s1)
                elif step_id == 11:
                    def _s11():
                        content_wrap.addView(_make_title("Сколько прокси хотите?"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        cur_lim = int(plugin.get_setting("proxy_max_count", 30))
                        val_tv = _make_sub(f"Выбрано: {cur_lim} прокси")
                        content_wrap.addView(val_tv, LayoutHelper.createLinear(-1, -2, 0, 0, 0, 18))
                        try:
                            from com.exteragram.messenger.preferences.components import AltSeekbar
                            class _WizDrag(dynamic_proxy(AltSeekbar.OnDrag)):
                                def run(self, val):
                                    v = max(5, min(300, int(val)))
                                    plugin.set_setting("proxy_max_count", v)
                                    val_tv.setText(f"Выбрано: {v} прокси")
                            sb = AltSeekbar(act, _WizDrag(), 5, 300, "Макс. прокси", "5", "300")
                            sb.setProgress(float(cur_lim))
                            sb.setBackground(_m3_shape(pal.surfaceContainer, 20, 20, 0))
                            content_wrap.addView(sb, LayoutHelper.createLinear(-1, -2, 0, 0, 0, 22))
                        except Exception:
                            pass
                        content_wrap.addView(_make_choice_btn("Далее", True, lambda: _go_step(50)), LayoutHelper.createLinear(-1, -2))
                    _swap_content(_s11)
                elif step_id in (2, 3, 4):
                    # Legacy manual network/VPN/calibration steps removed — VPN mode is auto-detected.
                    _go_step(50, push_history=False)
                    return
                elif step_id == 50:
                    def _s50():
                        content_wrap.addView(_make_title("Автопереподключение прокси"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_sub("Автоматически искать и переключать рабочий прокси при проблемах со связью?"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 22))
                        content_wrap.addView(_make_choice_btn("Да, включить (рекомендуется)", True, lambda: (plugin.set_setting("auto_switch_enabled", True), plugin.set_setting("auto_connect_on_enable", True), _go_step(51))), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_choice_btn("Нет, только вручную", False, lambda: (plugin.set_setting("auto_switch_enabled", False), _go_step(52))), LayoutHelper.createLinear(-1, -2))
                    _swap_content(_s50)
                elif step_id == 51:
                    def _s51():
                        content_wrap.addView(_make_title("Когда переподключать?"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 22))
                        content_wrap.addView(_make_choice_btn("При потере связи и зависании медиа (рекомендуется)", True, lambda: (plugin.set_setting("auto_enable_no_conn", True), plugin.set_setting("auto_switch_media", True), _go_step(52))), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_choice_btn("Только при потере соединения", False, lambda: (plugin.set_setting("auto_enable_no_conn", True), plugin.set_setting("auto_switch_media", False), _go_step(52))), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_choice_btn("Только при зависании медиа", False, lambda: (plugin.set_setting("auto_enable_no_conn", False), plugin.set_setting("auto_switch_media", True), _go_step(52))), LayoutHelper.createLinear(-1, -2))
                    _swap_content(_s51)
                elif step_id == 52:
                    def _s52():
                        content_wrap.addView(_make_title("Режим судного дня"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_sub("Есть ли в вашем регионе частые блокировки? В этом режиме все найденные рабочие прокси хранятся в кэше до 7 дней без ответа на случай, если каналы перестанут открываться."), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 22))
                        content_wrap.addView(_make_choice_btn("Да, включить дополнительные гарантии", True, lambda: (plugin.set_setting("doomsday_mode_enabled", True), _go_step(525))), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_choice_btn("Нет, обычный режим", False, lambda: (plugin.set_setting("doomsday_mode_enabled", False), _go_step(525))), LayoutHelper.createLinear(-1, -2))
                    _swap_content(_s52)
                elif step_id == 525:
                    def _s525():
                        content_wrap.addView(_make_title("Собирать прокси про запас?"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_sub("Плагин будет тихо сохранять ссылки из каналов в кэш, пока прокси в Telegram выключен (например, когда вы с VPN). Если потом не будет связи — плагин проверит и подключит рабочий из запаса."), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 22))
                        content_wrap.addView(_make_choice_btn("Да, собирать и хранить про запас (рекомендуется)", True, lambda: (plugin.set_setting("offline_harvest_enabled", True), plugin.set_setting("doomsday_mode_enabled", True), _go_step(526))), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_choice_btn("Нет, искать только вручную", False, lambda: (plugin.set_setting("offline_harvest_enabled", False), _go_step(526))), LayoutHelper.createLinear(-1, -2))
                    _swap_content(_s525)
                elif step_id == 526:
                    def _s526():
                        content_wrap.addView(_make_title("Удалять нерабочие прокси?"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_sub("Плагин может сам убирать прокси из списка только после нескольких сбоев подряд, не трогая свежие и рабочий прокси."), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 22))
                        content_wrap.addView(_make_choice_btn("Да, удалять безопасно (рекомендуется)", True, lambda: (plugin.set_setting("auto_clean_enabled", True), plugin.set_setting("safe_clean_enabled", True), plugin.set_setting("auto_clean_on_switch", True), _go_step(527))), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_choice_btn("Нет, удалять только вручную", False, lambda: (plugin.set_setting("auto_clean_enabled", False), _go_step(527))), LayoutHelper.createLinear(-1, -2))
                    _swap_content(_s526)
                elif step_id == 527:
                    def _s527():
                        content_wrap.addView(_make_title("Уведомления (баннеры)"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_sub("Какие всплывающие уведомления показывать внизу экрана?"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 22))
                        content_wrap.addView(_make_choice_btn("Только важные (рекомендуется)", True, lambda: (plugin.set_setting("notification_mode", 1), _go_step(528))), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_choice_btn("Все уведомления", False, lambda: (plugin.set_setting("notification_mode", 0), _go_step(528))), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_choice_btn("Тихий режим (без уведомлений)", False, lambda: (plugin.set_setting("notification_mode", 2), _go_step(528))), LayoutHelper.createLinear(-1, -2))
                    _swap_content(_s527)
                elif step_id == 528:
                    def _s528():
                        content_wrap.addView(_make_title("Флаги и тип прокси"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_sub("Показывать флаг страны и тип (TLS / SOCKS5) рядом с прокси в списке Telegram?"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 22))
                        content_wrap.addView(_make_choice_btn("Да, показывать (рекомендуется)", True, lambda: (plugin.set_setting("show_proxy_badges", True), _go_step(53))), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_choice_btn("Нет, оставить стандартный вид", False, lambda: (plugin.set_setting("show_proxy_badges", False), _go_step(53))), LayoutHelper.createLinear(-1, -2))
                    _swap_content(_s528)
                elif step_id == 53:
                    def _s53():
                        content_wrap.addView(_make_title("Обновления"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_sub("Автоматически обновлять рекомендуемые базы каналов и источников прокси?"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 22))
                        content_wrap.addView(_make_choice_btn("Да, обновлять автоматически (рекомендуется)", True, lambda: (plugin.set_setting("auto_update_sources", True), _go_step(6))), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_choice_btn("Нет, обновлять вручную", False, lambda: (plugin.set_setting("auto_update_sources", False), _go_step(6))), LayoutHelper.createLinear(-1, -2))
                    _swap_content(_s53)
                elif step_id == 6:
                    def _s6():
                        content_wrap.addView(_make_title("Отлично! Откуда брать прокси?"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 22))
                        content_wrap.addView(_make_choice_btn("Рекомендуемые каналы", True, lambda: _go_step(7)), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 12))
                        content_wrap.addView(_make_choice_btn("У меня есть свои источники", False, lambda: _go_step(61)), LayoutHelper.createLinear(-1, -2))
                    _swap_content(_s6)
                elif step_id == 61:
                    def _s61():
                        content_wrap.addView(_make_title("Укажите ваши источники"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_sub("Вставьте ссылки на каналы, чаты или GitHub по одной в строке"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 16))
                        ed = EditText(act)
                        ed.setHint("@channel\nhttps://t.me/...\nhttps://github.com/...")
                        ed.setMinLines(4)
                        ed.setMaxLines(7)
                        _m3_style_input(ed, pal)
                        content_wrap.addView(ed, LayoutHelper.createLinear(-1, -2, 0, 0, 0, 14))

                        def _save_sources_and_next():
                            raw_txt = str(ed.getText() or "").strip()
                            tokens = []
                            for ln in re.split(r"[\n,;]+", raw_txt):
                                parsed = _parse_channel_token(ln)
                                if parsed:
                                    tokens.append(parsed)
                            if tokens:
                                plugin._set_channels_config(tokens)
                            _go_step(7)

                        content_wrap.addView(_make_choice_btn("Сохранить и продолжить", True, _save_sources_and_next), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_choice_btn("Перейти в Telegram (скопировать ссылки)", False, lambda: _close_wizard()), LayoutHelper.createLinear(-1, -2))
                    _swap_content(_s61)
                elif step_id == 7:
                    def _s7():
                        content_wrap.addView(_make_title("Готово!"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                        content_wrap.addView(_make_sub("Proxy Manager настроен под вашу сеть. Вы всегда можете изменить параметры в настройках плагина."), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 26))

                        def _finish_wizard():
                            plugin.set_setting("setup_completed", True)
                            plugin.set_setting("setup_step", 7)
                            _close_wizard()
                            plugin._rebuild_settings_ui()
                            if bool(plugin.get_setting("offline_harvest_enabled", True)):
                                plugin._trigger_offline_harvest(force=True)

                        content_wrap.addView(_make_choice_btn("Открыть настройки", True, _finish_wizard), LayoutHelper.createLinear(-1, -2))
                    _swap_content(_s7)

            def _start_calibration_queue():
                conn_t = str(plugin.get_setting("wizard_conn_type", "mixed"))
                uses_vpn = bool(plugin.get_setting("wizard_uses_vpn", False))
                nets = ["wifi"] if conn_t == "wifi" else (["mobile"] if conn_t == "mobile" else ["wifi", "mobile"])
                vpns = [True, False] if uses_vpn else [False]
                queue = []
                for v in vpns:
                    for n in nets:
                        queue.append((n, v))
                _run_cal_step(queue, 0)

            def _run_cal_step(queue, idx_q):
                if idx_q >= len(queue):
                    cal_state["queue"] = None
                    cal_state["idx"] = -1
                    _go_step(50, push_history=False)
                    return
                cal_state["queue"] = queue
                cal_state["idx"] = idx_q
                _update_back_btn()
                net_t, vpn_on = queue[idx_q]
                net_lbl = "Wi-Fi" if net_t == "wifi" else "мобильную сеть"
                vpn_lbl = " и включите VPN" if vpn_on else (" и выключите VPN" if bool(plugin.get_setting("wizard_uses_vpn", False)) else "")

                def _cal_ui():
                    content_wrap.addView(_make_title("Давайте настроимся!"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                    content_wrap.addView(_make_sub(f"Шаг {idx_q + 1} из {len(queue)}: включите {net_lbl}{vpn_lbl}"), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 24))
                    status_tv = _make_sub("")
                    content_wrap.addView(status_tv, LayoutHelper.createLinear(-1, -2, 0, 0, 0, 16))

                    def _on_done_tap():
                        status_tv.setText("Анализирую сеть и прокси...")
                        plugin._calibrate_current_network(
                            net_t,
                            str(plugin.get_setting("wizard_list_mode", "both")),
                            vpn_on,
                            on_done=lambda t, a, p: _run_cal_step(queue, idx_q + 1),
                        )

                    content_wrap.addView(_make_choice_btn("Сделал", True, _on_done_tap), LayoutHelper.createLinear(-1, -2, 0, 0, 0, 10))
                    content_wrap.addView(_make_choice_btn("Пропустить", False, lambda: _run_cal_step(queue, idx_q + 1)), LayoutHelper.createLinear(-1, -2))

                _swap_content(_cal_ui)

            init_step = int(start_step) if start_step is not None else int(self.get_setting("setup_step", 0))
            _go_step(init_step)
        except Exception as e:
            self._wizard_dialog_open = False
            self.log(f"_open_setup_wizard err: {e}")

    def _format_interval(self, mins):
        try:
            mins = int(mins)
        except Exception:
            mins = 360
        for val, label in self.INTERVAL_CHOICES:
            if val == mins:
                return label
        if mins < 60:
            return f"{mins} мин"
        elif mins < 1440:
            return f"{mins // 60} ч"
        else:
            return f"{mins // 1440} дн"

    def _show_interval_picker(self, setting_key, title, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        cur_val = self.get_setting(setting_key, 360)
        options = [c[1] for c in self.INTERVAL_CHOICES]

        b = AlertDialogBuilder(act)
        b.set_title(title)

        plugin = self
        def on_choice(d, which):
            d.dismiss()
            if 0 <= which < len(plugin.INTERVAL_CHOICES):
                val = plugin.INTERVAL_CHOICES[which][0]
                plugin.set_setting(setting_key, val)
                plugin._rebuild_settings_ui()
                run_on_ui_thread(lambda: BulletinHelper.show_info(f"{title}: {plugin.INTERVAL_CHOICES[which][1]}"))

        b.set_items(options, on_choice)
        b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        b.show()

    def _show_cooldown_picker(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        options = [c[1] for c in self.COOLDOWN_CHOICES]

        b = AlertDialogBuilder(act)
        b.set_title(L.g("proxy_cooldown_duration_title"))

        plugin = self
        def on_choice(d, which):
            d.dismiss()
            if 0 <= which < len(plugin.COOLDOWN_CHOICES):
                val = plugin.COOLDOWN_CHOICES[which][0]
                plugin.set_setting("proxy_cooldown_duration", val)
                plugin._rebuild_settings_ui()
                run_on_ui_thread(lambda: BulletinHelper.show_info(f"{L.g('proxy_cooldown_duration_title')}: {plugin.COOLDOWN_CHOICES[which][1]}"))

        b.set_items(options, on_choice)
        b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        b.show()

    def _get_no_conn_delay_label(self):
        val = int(self.get_setting("auto_enable_no_conn_delay", 3))
        for sec, label in self.NO_CONN_DELAY_CHOICES:
            if sec == val:
                return label
        return f"{val} сек"

    def _show_no_conn_delay_picker(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        options = [label for _, label in self.NO_CONN_DELAY_CHOICES]
        b = AlertDialogBuilder(act)
        b.set_title(L.g("auto_enable_no_conn_delay_title"))
        plugin = self
        def on_choice(d, which):
            d.dismiss()
            if 0 <= which < len(plugin.NO_CONN_DELAY_CHOICES):
                val, label = plugin.NO_CONN_DELAY_CHOICES[which]
                plugin.set_setting("auto_enable_no_conn_delay", val)
                plugin._rebuild_settings_ui()
                run_on_ui_thread(lambda: BulletinHelper.show_info(f"{L.g('auto_enable_no_conn_delay_title')}: {label}"))
        b.set_items(options, on_choice)
        b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        b.show()

    def _get_media_stall_timeout_label(self):
        val = int(self.get_setting("media_stall_timeout_seconds", 8))
        for sec, label in self.MEDIA_STALL_CHOICES:
            if sec == val:
                return label
        return f"{val} сек"

    def _show_media_stall_timeout_picker(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        options = [label for _, label in self.MEDIA_STALL_CHOICES]
        b = AlertDialogBuilder(act)
        b.set_title(L.g("media_stall_timeout_title"))
        plugin = self
        def on_choice(d, which):
            d.dismiss()
            if 0 <= which < len(plugin.MEDIA_STALL_CHOICES):
                val = plugin.MEDIA_STALL_CHOICES[which][0]
                plugin.set_setting("media_stall_timeout_seconds", val)
                plugin._rebuild_settings_ui()
                run_on_ui_thread(lambda: BulletinHelper.show_info(f"{L.g('media_stall_timeout_title')}: {plugin.MEDIA_STALL_CHOICES[which][1]}"))

        b.set_items(options, on_choice)
        b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        b.show()

    def _show_strategy_picker(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        options = [
            L.g("strategy_lowest_ping"),
            L.g("strategy_random"),
            L.g("strategy_sequential"),
        ]

        b = AlertDialogBuilder(act)
        b.set_title(L.g("auto_switch_strategy_title"))

        plugin = self
        def on_choice(d, which):
            d.dismiss()
            if 0 <= which < len(options):
                plugin.set_setting("auto_switch_strategy", which)
                plugin._rebuild_settings_ui()
                run_on_ui_thread(lambda: BulletinHelper.show_info(f"{L.g('auto_switch_strategy_title')}: {options[which]}"))

        b.set_items(options, on_choice)
        b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        b.show()

    def _show_max_count_picker(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return

        options = [f"{c} прокси" for c in self.MAX_COUNT_CHOICES]
        options.append(L.g("custom_number"))

        b = AlertDialogBuilder(act)
        b.set_title(L.g("proxy_max_count_title"))

        plugin = self
        def on_choice(d, which):
            d.dismiss()
            if which < len(plugin.MAX_COUNT_CHOICES):
                val = plugin.MAX_COUNT_CHOICES[which]
                plugin.set_setting("proxy_max_count", val)
                plugin._enforce_proxy_limit()
                plugin._rebuild_settings_ui()
                run_on_ui_thread(lambda: BulletinHelper.show_info(f"{L.g('proxy_max_count_title')}: {val}"))
            else:
                plugin._show_custom_max_count_input(act)

        b.set_items(options, on_choice)
        b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        b.show()

    def _show_custom_max_count_input(self, act):
        from android.widget import EditText as AndroidEditText, LinearLayout
        from org.telegram.ui.ActionBar import Theme

        lay = LinearLayout(act)
        lay.setOrientation(LinearLayout.VERTICAL)
        lay.setPadding(AndroidUtilities.dp(24), AndroidUtilities.dp(12), AndroidUtilities.dp(24), AndroidUtilities.dp(12))

        pal = _M3Palette.resolve(act)
        field = AndroidEditText(act)
        field.setHint("30")
        field.setInputType(2)
        field.setText(str(self.get_setting("proxy_max_count", 30)))
        _m3_style_input(field, pal)
        lay.addView(field)

        b = AlertDialogBuilder(act)
        b.set_title(L.g("enter_number"))
        b.set_view(lay)

        plugin = self
        def on_ok(d, w):
            d.dismiss()
            try:
                num = int(str(field.getText().toString()).strip())
                if num > 0:
                    plugin.set_setting("proxy_max_count", num)
                    plugin._enforce_proxy_limit()
                    try:
                        from client_utils import get_last_fragment
                        f = get_last_fragment()
                        if f and hasattr(f, "rebuildUI"):
                            f.rebuildUI()
                    except Exception:
                        pass
                    run_on_ui_thread(lambda: BulletinHelper.show_info(f"{L.g('proxy_max_count_title')}: {num}"))
            except Exception as e:
                plugin.log(f"custom max count error: {e}")

        b.set_positive_button(L.g("save"), on_ok)
        b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        b.show()

    def _show_limit_policy_picker(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        options = [
            L.g("policy_replace_dead"),
            L.g("policy_replace_oldest"),
        ]

        b = AlertDialogBuilder(act)
        b.set_title(L.g("proxy_limit_policy_title"))

        plugin = self
        def on_choice(d, which):
            d.dismiss()
            if 0 <= which < len(options):
                plugin.set_setting("proxy_limit_policy", which)
                plugin._enforce_proxy_limit()
                plugin._rebuild_settings_ui()
                run_on_ui_thread(lambda: BulletinHelper.show_info(f"{L.g('proxy_limit_policy_title')}: {options[which]}"))

        b.set_items(options, on_choice)
        b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        b.show()

    def _enforce_proxy_limit(self, recently_added_keys=None, **kwargs):
        if not bool(self.get_setting("proxy_limit_enabled", False)):
            return 0
        try:
            max_count = int(self.get_setting("proxy_max_count", 50))
            if not isinstance(recently_added_keys, (list, set, tuple)):
                recently_added_keys = self._get_recently_added_keys()
            prot_json = json.dumps(list(recently_added_keys) if recently_added_keys else [])
            if dex.loaded:
                removed = dex.call("pyEnforceProxyLimit", max_count, 0, prot_json)
                if removed and int(removed) > 0:
                    self.log(f"Enforced proxy limit: removed {removed} proxies (max: {max_count})")
                    return int(removed)
        except Exception as e:
            self.log(f"enforce_proxy_limit error: {e}")
        return 0

    def _get_proxy_key(self, proxy_obj):
        if not proxy_obj:
            return ""
        if isinstance(proxy_obj, str):
            return proxy_obj.strip().lower()
        if isinstance(proxy_obj, dict):
            s = proxy_obj.get("server") or proxy_obj.get("address") or proxy_obj.get("ip") or ""
            p = proxy_obj.get("port", 443)
            return f"{str(s).lower()}:{p}" if s else ""
        try:
            s = getattr(proxy_obj, "settings", proxy_obj)
            addr = getattr(s, "getAddress", lambda: "")()
            port = getattr(s, "getPort", lambda: 443)()
            if addr:
                return f"{str(addr).lower()}:{port}"
        except Exception:
            pass
        return ""

    def _get_current_active_proxy_key(self):
        try:
            from com.exteragram.messenger.proxy import ProxyController
            pc = ProxyController.getInstance()
            cur = pc.getCurrentProxy()
            if cur:
                return self._get_proxy_key(cur)
        except Exception:
            pass
        return ""

    def _add_proxy_cooldown(self, proxy_obj, duration=None):
        if not bool(self.get_setting("proxy_cooldown_enabled", True)):
            return
        if duration is None:
            duration = int(self.get_setting("proxy_cooldown_duration", 900))
        key = self._get_proxy_key(proxy_obj)
        if not key:
            return
        if not hasattr(self, "_cooldown_dict") or not isinstance(self._cooldown_dict, dict):
            self._cooldown_dict = {}
        now = time.time()
        self._cooldown_dict[key] = now + duration
        self.log(f"Proxy added to cooldown ({duration}s): {key}")

    def _is_proxy_in_cooldown(self, proxy_obj):
        if not bool(self.get_setting("proxy_cooldown_enabled", True)):
            return False
        if not hasattr(self, "_cooldown_dict") or not isinstance(self._cooldown_dict, dict):
            return False
        key = self._get_proxy_key(proxy_obj)
        if not key or key not in self._cooldown_dict:
            return False
        now = time.time()
        if now > self._cooldown_dict[key]:
            del self._cooldown_dict[key]
            return False
        return True

    def _get_active_cooldown_set(self):
        if not bool(self.get_setting("proxy_cooldown_enabled", True)):
            return []
        if not hasattr(self, "_cooldown_dict") or not isinstance(self._cooldown_dict, dict):
            return []
        now = time.time()
        expired = [k for k, v in self._cooldown_dict.items() if now > v]
        for k in expired:
            del self._cooldown_dict[k]
        return list(self._cooldown_dict.keys())

    def _get_smart_stats(self):
        try:
            stats = self.get_setting("smart_proxy_stats", {})
            if not isinstance(stats, dict):
                stats = {}
            if "protocols" not in stats: stats["protocols"] = {}
            if "ports" not in stats: stats["ports"] = {}
            if "subnets" not in stats: stats["subnets"] = {}
            if "proxies" not in stats: stats["proxies"] = {}
            return stats
        except Exception:
            return {"protocols": {}, "ports": {}, "subnets": {}, "proxies": {}}

    def _extract_proxy_features(self, proxy_obj):
        if not proxy_obj:
            return None
        proto = "MTProto"
        server = ""
        port = 443
        secret = ""

        if isinstance(proxy_obj, dict):
            proto = proxy_obj.get("type") or "MTProto"
            server = proxy_obj.get("server") or proxy_obj.get("address") or proxy_obj.get("ip") or ""
            port = proxy_obj.get("port", 443)
            secret = proxy_obj.get("secret") or ""
        elif isinstance(proxy_obj, str):
            s = proxy_obj.strip()
            if "://" in s or "tg://proxy" in s or "t.me/proxy" in s:
                p_dict = self._parse_proxy_link(s)
                if p_dict:
                    return self._extract_proxy_features(p_dict)
            elif ":" in s:
                parts = s.split(":")
                server = parts[0]
                try: port = int(parts[1])
                except: port = 443
            else:
                server = s
        else:
            try:
                ps = getattr(proxy_obj, "settings", proxy_obj)
                server = getattr(ps, "getAddress", lambda: "")() or ""
                port = getattr(ps, "getPort", lambda: 443)() or 443
                secret = getattr(ps, "getSecret", lambda: "")() or ""
                pt = getattr(ps, "getType", lambda: None)()
                if pt and "SOCKS" in str(pt).upper():
                    proto = "SOCKS5"
                elif pt and "HTTP" in str(pt).upper():
                    proto = "HTTP"
                else:
                    proto = "MTProto"
            except Exception:
                pass

        server = str(server).strip().lower()
        try:
            port = int(port)
        except Exception:
            port = 443
        port_str = str(port)

        if "socks" in str(proto).lower():
            proto_key = "SOCKS5"
        elif "http" in str(proto).lower():
            proto_key = "HTTP"
        else:
            proto_key = "MTProto"

        subnet = ""
        if server:
            ip_parts = server.split(".")
            if len(ip_parts) == 4 and all(p.isdigit() for p in ip_parts):
                subnet = f"{ip_parts[0]}.{ip_parts[1]}.{ip_parts[2]}"
            else:
                domain_parts = server.split(".")
                if len(domain_parts) >= 2:
                    subnet = ".".join(domain_parts[-2:])
                else:
                    subnet = server

        key = f"{server}:{port}" if server else ""
        return {
            "proto": proto_key,
            "port": port_str,
            "subnet": subnet,
            "key": key,
            "server": server,
            "secret": str(secret or "")
        }

    def _record_proxy_stat(self, proxy_obj, success=True):
        if not bool(self.get_setting("smart_analysis_enabled", True)):
            return
        features = self._extract_proxy_features(proxy_obj)
        if not features or not features.get("key"):
            return
        try:
            stats = self._get_smart_stats()
            tag = "s" if success else "f"

            def inc(category, k):
                if not k: return
                k = str(k)
                if k not in stats[category]:
                    stats[category][k] = {"s": 0, "f": 0}
                entry = stats[category][k]
                entry[tag] = entry.get(tag, 0) + 1
                if entry[tag] > 100:
                    entry["s"] = int(entry["s"] * 0.8)
                    entry["f"] = int(entry["f"] * 0.8)

            inc("protocols", features["proto"])
            inc("ports", features["port"])
            inc("subnets", features["subnet"])
            inc("proxies", features["key"])

            self.set_setting("smart_proxy_stats", stats)
        except Exception as e:
            self.log(f"record_proxy_stat error: {e}")

    def _calculate_smart_score(self, proxy_obj, stats=None):
        if not bool(self.get_setting("smart_analysis_enabled", True)):
            return 1.0
        features = self._extract_proxy_features(proxy_obj)
        if not features:
            return 1.0
        if stats is None:
            stats = self._get_smart_stats()

        def get_multiplier(category, k, weight_range=1.0, base=0.5):
            if not k: return 1.0
            data = stats.get(category, {}).get(str(k))
            if not data: return 1.0
            s = data.get("s", 0)
            f = data.get("f", 0)
            if s + f == 0: return 1.0
            ratio = float(s + 1.0) / float(s + f + 2.0)
            return base + (ratio * weight_range)

        w_proto = get_multiplier("protocols", features["proto"], weight_range=1.0, base=0.5)
        w_port = get_multiplier("ports", features["port"], weight_range=1.2, base=0.4)
        w_sub = get_multiplier("subnets", features["subnet"], weight_range=0.8, base=0.6)

        w_direct = 1.0
        proxy_data = stats.get("proxies", {}).get(features["key"])
        if proxy_data:
            ps = proxy_data.get("s", 0)
            pf = proxy_data.get("f", 0)
            if ps > pf:
                w_direct = 1.25
            elif pf > ps:
                w_direct = 0.6

        if features["proto"] == "MTProto" and features["port"] == "443":
            sec = features.get("secret", "").lower()
            if sec.startswith("ee") or len(sec) > 32:
                w_port *= 1.15

        score = w_proto * w_port * w_sub * w_direct
        score = max(0.1, min(3.5, score))
        return round(score, 2)

    def _get_smart_scores_dict(self):
        scores = {}
        try:
            from com.exteragram.messenger.proxy import ProxyController
            pc = ProxyController.getInstance()
            saved = pc.getProxyList()
            if saved and saved.size() > 0:
                stats = self._get_smart_stats()
                for pi in _iter_java_list(saved):
                    ps = getattr(pi, "settings", None)
                    if ps:
                        addr = str(ps.getAddress() or "").strip().lower()
                        port = ps.getPort()
                        if addr:
                            k1 = f"{addr}:{port}"
                            sc = self._calculate_smart_score(pi, stats=stats)
                            scores[k1] = sc
                            scores[addr] = sc
        except Exception as e:
            self.log(f"get_smart_scores_dict error: {e}")
        return scores

    def _prioritize_candidates_smart(self, candidates, prefer_ports=None, prefer_protos=None):
        """Reorder candidates by smart score and optional preferred ports/protocols without dropping any."""
        if not candidates or not bool(self.get_setting("smart_analysis_enabled", True)):
            return list(candidates)
        stats = self._get_smart_stats()
        p_ports = set(str(x) for x in (prefer_ports or []))
        p_protos = set(str(x) for x in (prefer_protos or []))

        def _rank(c):
            sc = self._calculate_smart_score(c, stats=stats)
            feat = self._extract_proxy_features(c) or {}
            boost = 0.0
            if p_ports and str(feat.get("port", "")) in p_ports:
                boost += 2.0
            if p_protos and str(feat.get("proto", "")) in p_protos:
                boost += 1.5
            return sc + boost

        return sorted(candidates, key=_rank, reverse=True)

    def _record_channel_stat(self, ch_item, alive_count):
        if not bool(self.get_setting("smart_analysis_enabled", True)):
            return
        url = str(ch_item.get("url", "") if isinstance(ch_item, dict) else ch_item).strip()
        if not url:
            return
        try:
            stats = self._get_smart_stats()
            ch_map = stats.setdefault("channels", {})
            cur = ch_map.get(url, {"s": 0, "f": 0})
            if alive_count > 0:
                cur["s"] = min(100, int(cur.get("s", 0)) + min(5, int(alive_count)))
            else:
                cur["f"] = min(100, int(cur.get("f", 0)) + 1)
            ch_map[url] = cur
            self.set_setting("smart_proxy_stats", stats)
        except Exception:
            pass

    def _sort_channels_by_priority(self, channels):
        if not channels or not bool(self.get_setting("smart_analysis_enabled", True)):
            return list(channels)
        stats = self._get_smart_stats()
        ch_map = stats.get("channels", {})

        def _ch_score(ch):
            url = str(ch.get("url", "") if isinstance(ch, dict) else ch).strip()
            entry = ch_map.get(url)
            if not entry:
                return 0.6
            s = float(entry.get("s", 0))
            f = float(entry.get("f", 0))
            return (s + 1.0) / (s + f + 2.0)

        return sorted(channels, key=_ch_score, reverse=True)

    def _get_smart_stats_summary(self):
        try:
            stats = self._get_smart_stats()
            ports_data = stats.get("ports", {})
            best_port = None
            best_port_ratio = -1
            for p, d in ports_data.items():
                s, f = d.get("s", 0), d.get("f", 0)
                if s > 0:
                    r = s / (s + f)
                    if r > best_port_ratio or (r == best_port_ratio and s > ports_data.get(str(best_port), {}).get("s", 0)):
                        best_port = p
                        best_port_ratio = r

            proto_data = stats.get("protocols", {})
            total_s = sum(d.get("s", 0) for d in proto_data.values())
            total_f = sum(d.get("f", 0) for d in proto_data.values())

            if total_s + total_f == 0:
                return L.g("smart_stats_empty")

            parts = []
            if total_s + total_f > 0:
                pct = int((total_s / (total_s + total_f)) * 100)
                parts.append(f"Успех: {pct}% ({total_s})")
            if best_port:
                parts.append(f"Топ-порт: {best_port}")
            sub_count = len([k for k, v in stats.get("subnets", {}).items() if v.get("s", 0) > 0])
            if sub_count > 0:
                parts.append(f"Подсетей: {sub_count}")

            return " | ".join(parts) if parts else L.g("smart_stats_empty")
        except Exception:
            return ""

    def _show_smart_stats_dialog(self, *args):
        try:
            from client_utils import get_last_fragment
            frag = get_last_fragment()
            act = frag.getParentActivity() if frag else None
            if not act:
                return

            stats = self._get_smart_stats()
            proto_data = stats.get("protocols", {})
            ports_data = stats.get("ports", {})
            subnets_data = stats.get("subnets", {})

            lines = []
            lines.append("Протоколы:")
            if proto_data:
                for pr, d in proto_data.items():
                    s, f = d.get("s", 0), d.get("f", 0)
                    tot = s + f
                    pct = int((s / tot) * 100) if tot > 0 else 0
                    lines.append(f" • {pr}: {pct}% ({s} раб. / {f} сбоев)")
            else:
                lines.append(" • Нет данных")

            lines.append("\nПорты:")
            sorted_ports = sorted(ports_data.items(), key=lambda x: (x[1].get("s", 0), -x[1].get("f", 0)), reverse=True)[:5]
            if sorted_ports:
                for pt, d in sorted_ports:
                    s, f = d.get("s", 0), d.get("f", 0)
                    tot = s + f
                    pct = int((s / tot) * 100) if tot > 0 else 0
                    lines.append(f" • Порт {pt}: {pct}% ({s} раб. / {f} сбоев)")
            else:
                lines.append(" • Нет данных")

            lines.append("\nЛучшие подсети:")
            sorted_subs = sorted(subnets_data.items(), key=lambda x: x[1].get("s", 0), reverse=True)[:5]
            good_subs = [x for x in sorted_subs if x[1].get("s", 0) > 0]
            if good_subs:
                for sb, d in good_subs:
                    s, f = d.get("s", 0), d.get("f", 0)
                    lines.append(f" • {sb}: {s} раб. / {f} сбоев")
            else:
                lines.append(" • Нет данных")

            b = AlertDialogBuilder(act)
            b.set_title(L.g("smart_stats_dialog_title"))
            b.set_message("\n".join(lines))

            plugin = self
            def on_reset(d, w):
                d.dismiss()
                plugin.set_setting("smart_proxy_stats", {})
                run_on_ui_thread(lambda: BulletinHelper.show_info(L.g("smart_stats_reset_done")))
                try:
                    if frag and hasattr(frag, "rebuildUI"):
                        frag.rebuildUI()
                except Exception:
                    pass

            b.set_neutral_button(L.g("smart_stats_reset"), on_reset)
            b.set_positive_button(L.g("close"), lambda d, w: d.dismiss())
            b.show()
        except Exception as e:
            self.log(f"show_smart_stats_dialog error: {e}")

    def _record_added_proxies(self, proxies_list):
        if not proxies_list:
            return
        try:
            history = self.get_setting("added_proxies_history", {})
            if not isinstance(history, dict):
                history = {}
            now = int(time.time())
            history = {k: v for k, v in history.items() if now - v < 86400}
            for p in proxies_list:
                if not p:
                    continue
                server = p.get("server") or p.get("address") or p.get("ip") or ""
                port = p.get("port", 443)
                if server:
                    key = f"{str(server).lower()}:{port}"
                    history[key] = now
                    history[str(server).lower()] = now
            self.set_setting("added_proxies_history", history)
        except Exception as e:
            self.log(f"record_added_proxies error: {e}")

    def _get_recently_added_keys(self):
        try:
            history = self.get_setting("added_proxies_history", {})
            if not isinstance(history, dict):
                return []
            now = int(time.time())
            return [k for k, v in history.items() if now - v < 900]
        except Exception:
            return []

    def _start_periodic_worker(self):
        if getattr(self, "_periodic_worker_started", False):
            return
        self._periodic_worker_started = True

        plugin = self
        def periodic_loop():
            while getattr(plugin, "_periodic_worker_started", False) and not plugin._stop_event.is_set():
                try:
                    if plugin._stop_event.wait(30.0):
                        break
                    now = int(time.time())

                    if bool(plugin.get_setting("adaptive_timer", True)) and not plugin._is_network_available():
                        continue
                    if bool(plugin.get_setting("skip_when_screen_off", True)) and not plugin._is_screen_interactive():
                        plugin._missed_bg_scan = True
                        continue

                    # Periodic offline reserve harvest (works even when TG proxy is OFF)
                    if bool(plugin.get_setting("offline_harvest_enabled", True)):
                        last_h = int(plugin.get_setting("last_offline_harvest_time", 0) or 0)
                        if now - last_h >= 3600:
                            plugin._trigger_offline_harvest(force=False)

                    # Periodic auto-add
                    if plugin.get_setting("auto_add_enabled", False) and plugin.get_setting("auto_add_periodic_enabled", False):
                        interval = int(plugin.get_setting("auto_add_interval_minutes", 360)) * 60
                        last_add = int(plugin.get_setting("last_periodic_add_time", 0))
                        if now - last_add >= interval:
                            plugin.set_setting("last_periodic_add_time", now)
                            plugin._trigger_background_auto_scan(auto_add_on_finish=True)

                    # Periodic auto-clean
                    if plugin.get_setting("auto_clean_enabled", False) and plugin.get_setting("auto_clean_periodic_enabled", False):
                        interval = int(plugin.get_setting("auto_clean_interval_minutes", 360)) * 60
                        last_clean = int(plugin.get_setting("last_periodic_clean_time", 0))
                        if now - last_clean >= interval:
                            plugin.set_setting("last_periodic_clean_time", now)
                            plugin._trigger_background_auto_clean()

                except Exception as e:
                    plugin.log(f"Periodic worker error: {e}")

        threading.Thread(target=periodic_loop, daemon=True, name="ProxyManagerPeriodic").start()

    def _should_notify(self, specific_key):
        mode = int(self.get_setting("notification_mode", 1))
        if mode == 2: # Silent
            return False
        if mode == 0: # All
            return True
        # mode == 1: Important only (media stall, proxy fail, switch errors)
        return specific_key in ("notify_on_switch", "notify_switch_stall")
    def _inner_create_settings(self):
        if not hasattr(self, "_last_results") or self._last_results is None:
            self._last_results = []
            self._load_saved_results()
        if not hasattr(self, "_is_scanning"):
            self._is_scanning = False

        if not bool(self.get_setting("setup_completed", False)):
            step = int(self.get_setting("setup_step", 0))
            btn_title = "Продолжить настройку" if step > 0 else "Начать настройку"
            return [
                Header(text="Первичная настройка Proxy Manager"),
                Text(
                    text=btn_title,
                    subtext="Завершите настройку под вашу сеть, чтобы открыть все параметры",
                    icon="msg_instant",
                    accent=True,
                    on_click=lambda *args: self._open_setup_wizard(act_arg=args[0] if args else None),
                ),
            ]

        plugin = self

        def make_master_toggle(key, extra_action=None):
            def on_toggle(val):
                plugin.set_setting(key, bool(val))
                if extra_action:
                    try:
                        extra_action(val)
                    except Exception:
                        pass
                plugin._rebuild_settings_ui()
            return on_toggle

        items = []

        # Основной экран: максимально просто для обычного пользователя.
        channels_cfg = self._get_channels_config()
        active_ch = sum(1 for c in channels_cfg if c.get("enabled", True))
        ver_cnt = len(self._get_doomsday_cache())
        raw_cnt = len(self._get_offline_raw_pool())
        stored_cnt = len(self._get_offline_stored_candidates(only_tls=bool(self.get_setting("only_tls_enabled", False))))

        items.append(Header(text=L.g("header_basic_search")))
        items.append(
            Text(
                text=L.g("manage_channels_title"),
                subtext=f"{active_ch}/{len(channels_cfg)}",
                icon="msg_channel",
                on_click=lambda *args: self._on_manage_channels_click(*args),
                create_sub_fragment=lambda: self._create_channels_sub_fragment(),
            )
        )
        items.append(
            Text(
                text=L.g("start_scan"),
                icon="msg_search",
                accent=True,
                on_click=lambda *args: self._on_start_scan_clicked(*args),
            )
        )
        items.append(
            Text(
                text=L.g("offline_vault_title", stored_cnt),
                subtext=L.g("offline_vault_sub", ver_cnt, raw_cnt),
                icon="msg_archive",
                on_click=lambda *args: self._open_offline_vault_actions(*args),
            )
        )

        items.append(Divider())

        items.append(Header(text=L.g("header_basic_auto")))
        items.append(
            Switch(
                key="auto_enable_no_conn",
                text=L.g("basic_no_conn_title"),
                default=True,
                subtext=L.g("basic_no_conn_sub"),
                icon="msg_instant",
            )
        )
        items.append(
            Switch(
                key="auto_switch_media",
                text=L.g("basic_media_switch_title"),
                default=True,
                subtext=L.g("basic_media_switch_sub"),
                icon="msg_photos",
            )
        )
        items.append(
            Switch(
                key="auto_clean_enabled",
                text=L.g("basic_auto_clean_title"),
                default=False,
                subtext=L.g("basic_auto_clean_sub"),
                icon="msg_delete",
            )
        )
        items.append(
            Text(
                text=L.g("notification_mode_title"),
                subtext=self._get_notification_mode_label(),
                icon="msg_notifications",
                on_click=self._show_notification_mode_picker,
            )
        )

        items.append(Divider())

        items.append(Header(text=L.g("header_basic_more")))
        items.append(
            Text(
                text=L.g("open_tg_proxy"),
                icon="msg_settings",
                on_click=lambda *args: self._open_telegram_proxy_settings(*args),
            )
        )
        items.append(
            Text(
                text=L.g("clean_dead_btn"),
                icon="msg_clear",
                on_click=lambda *args: self._on_clean_click(*args),
            )
        )
        items.append(
            Text(
                text=L.g("advanced_settings_title"),
                subtext=L.g("advanced_settings_sub"),
                icon="msg_list",
                create_sub_fragment=lambda: self._create_advanced_settings_sub_fragment(),
            )
        )

        # Полезные каналы (MaxExteraPlugins всегда добавляется после них в create_settings)
        try:
            act, _ = _get_context_and_fragment()
            if not act:
                act = _get_act()
            if act:
                sponsors_view = self._build_sponsors_cards_view(act)
                if sponsors_view:
                    items.append(Divider())
                    items.append(Header(text=L.g("sponsors_header")))
                    items.append(Custom(view=sponsors_view))
        except Exception as e:
            self.log(f"sponsors card error: {e}")

        return items

    def _create_advanced_settings_sub_fragment(self):
        plugin = self

        def make_master_toggle(key, extra_action=None):
            def on_toggle(val):
                plugin.set_setting(key, bool(val))
                if extra_action:
                    try:
                        extra_action(val)
                    except Exception:
                        pass
                plugin._rebuild_settings_ui()
            return on_toggle

        items = []

        def _add_slider(setting_key, title, min_v, max_v, cur_v, left_lbl=None, right_lbl=None, mult=1, fallback_click=None, fallback_sub=""):
            view = None
            try:
                from com.exteragram.messenger.preferences.components import AltSeekbar
                from client_utils import get_last_fragment
                f_cur = get_last_fragment()
                act_cur = f_cur.getParentActivity() if f_cur else _get_act()
                if act_cur:
                    class _Drag(dynamic_proxy(AltSeekbar.OnDrag)):
                        def run(self, val):
                            v = max(int(min_v), min(int(max_v), int(round(float(val)))))
                            plugin.set_setting(setting_key, v * mult)
                    view = AltSeekbar(
                        act_cur,
                        _Drag(),
                        int(min_v),
                        int(max_v),
                        title,
                        str(left_lbl if left_lbl is not None else min_v),
                        str(right_lbl if right_lbl is not None else max_v),
                    )
                    clamped = max(int(min_v), min(int(max_v), int(cur_v)))
                    view.setProgress(float(clamped))
            except Exception:
                view = None
            if view is not None:
                items.append(Custom(view=view))
            else:
                items.append(
                    Text(
                        text=title,
                        subtext=fallback_sub or f"{cur_v}",
                        icon="msg_recent",
                        on_click=fallback_click,
                    )
                )

        # 1. Фильтры поиска
        cur_depth = self._get_depth_days()
        depth_sub = L.g("depth_1") if cur_depth == 1 else (L.g("depth_3") if cur_depth == 3 else L.g("depth_7"))
        max_host = int(self.get_setting("max_per_host", 2))

        items.append(Header(text=L.g("adv_header_filters")))
        items.append(
            Text(
                text=L.g("search_depth"),
                subtext=depth_sub,
                icon="msg_calendar2",
                on_click=lambda *args: self._on_depth_click(*args),
            )
        )
        items.append(
            Text(
                text=L.g("country_whitelist_title"),
                subtext=self._get_whitelist_summary(),
                icon="msg_language",
                on_click=self._show_whitelist_picker,
            )
        )
        items.append(
            Switch(
                key="only_tls_enabled",
                text=L.g("only_tls_title"),
                default=False,
                subtext=L.g("adv_only_tls_sub"),
                icon="msg_secret",
            )
        )
        _add_slider(
            "max_per_host",
            L.g("adv_max_host_title"),
            0,
            10,
            max_host,
            left_lbl="0",
            right_lbl="10",
            fallback_sub=L.g("adv_max_host_none") if max_host == 0 else L.g("adv_max_host_val", max_host),
        )
        items.append(
            Switch(
                key="realtime_enabled",
                text=L.g("adv_realtime_title"),
                default=True,
                subtext=L.g("adv_realtime_sub"),
                icon="msg_instant",
            )
        )

        def _on_offline_harvest_toggle(val):
            self.set_setting("offline_harvest_enabled", bool(val))
            if val:
                self._trigger_offline_harvest(force=True, notify=True)

        items.append(
            Switch(
                key="offline_harvest_enabled",
                text=L.g("offline_harvest_title"),
                default=True,
                subtext=L.g("offline_harvest_sub"),
                icon="msg_saved",
                on_change=_on_offline_harvest_toggle,
            )
        )

        items.append(Divider())

        # 2. Автодобавление и очистка
        auto_add_active = bool(self.get_setting("auto_add_enabled", False))
        auto_clean_active = bool(self.get_setting("auto_clean_enabled", False))
        limit_active = bool(self.get_setting("proxy_limit_enabled", False))

        items.append(Header(text=L.g("adv_header_auto_clean")))
        items.append(
            Switch(
                key="auto_add_enabled",
                text=L.g("auto_add_master"),
                default=False,
                icon="msg_download",
                on_change=make_master_toggle("auto_add_enabled"),
            )
        )
        if auto_add_active:
            items.append(
                Text(
                    text=L.g("adv_add_triggers_title"),
                    subtext=self._get_auto_add_triggers_summary(),
                    icon="msg_settings",
                    on_click=self._show_auto_add_triggers_picker,
                )
            )
            if self.get_setting("auto_add_periodic_enabled", False):
                add_mins = self.get_setting("auto_add_interval_minutes", 360)
                items.append(
                    Text(
                        text=L.g("auto_add_interval_title"),
                        subtext=self._format_interval(add_mins),
                        icon="msg_recent",
                        on_click=lambda *args: self._show_interval_picker("auto_add_interval_minutes", L.g("auto_add_interval_title"), *args),
                    )
                )

        if auto_clean_active:
            items.append(
                Switch(
                    key="safe_clean_enabled",
                    text=L.g("safe_clean_title"),
                    default=True,
                    icon="msg_secret",
                )
            )
            items.append(
                Text(
                    text=L.g("adv_clean_triggers_title"),
                    subtext=self._get_auto_clean_triggers_summary(),
                    icon="msg_settings",
                    on_click=self._show_auto_clean_triggers_picker,
                )
            )
            if self.get_setting("auto_clean_periodic_enabled", False):
                clean_mins = self.get_setting("auto_clean_interval_minutes", 360)
                items.append(
                    Text(
                        text=L.g("auto_clean_interval_title"),
                        subtext=self._format_interval(clean_mins),
                        icon="msg_recent",
                        on_click=lambda *args: self._show_interval_picker("auto_clean_interval_minutes", L.g("auto_clean_interval_title"), *args),
                    )
                )

        def on_limit_master_change(val):
            if val:
                threading.Thread(target=self._enforce_proxy_limit, daemon=True).start()

        items.append(
            Switch(
                key="proxy_limit_enabled",
                text=L.g("proxy_limit_title"),
                default=False,
                icon="msg_list",
                on_change=make_master_toggle("proxy_limit_enabled", on_limit_master_change),
            )
        )
        if limit_active:
            max_cnt = int(self.get_setting("proxy_max_count", 50))
            alt_seekbar_view = None
            try:
                from com.exteragram.messenger.preferences.components import AltSeekbar
                class _LimitDrag(dynamic_proxy(AltSeekbar.OnDrag)):
                    def run(self, val):
                        v = int(val)
                        if v < 5: v = 5
                        if v > 300: v = 300
                        plugin.set_setting("proxy_max_count", v)

                from client_utils import get_last_fragment
                f = get_last_fragment()
                act = f.getParentActivity() if f else None
                if act:
                    alt_seekbar_view = AltSeekbar(
                        act,
                        _LimitDrag(),
                        5,
                        300,
                        L.g("proxy_max_count_title"),
                        "5",
                        "300",
                    )
                    alt_seekbar_view.setProgress(float(max_cnt))
            except Exception:
                alt_seekbar_view = None

            if alt_seekbar_view is not None:
                items.append(Custom(view=alt_seekbar_view))
            else:
                items.append(
                    Text(
                        text=L.g("proxy_max_count_title"),
                        subtext=f"{max_cnt}",
                        icon="msg_list",
                        on_click=lambda *args: self._show_max_count_picker(*args),
                    )
                )

        str_lim = int(self.get_setting("strikes_limit", 3))
        dead_ttl = int(self.get_setting("dead_ttl_hours", 24))
        dead_cnt = len(self._get_dead_cache())
        doomsday_cnt = len(self._get_doomsday_cache())
        _add_slider(
            "strikes_limit",
            L.g("adv_strikes_title"),
            1,
            10,
            str_lim,
            left_lbl="1",
            right_lbl="10",
            fallback_sub=L.g("adv_strikes_sub", str_lim),
        )
        items.append(
            Text(
                text=L.g("adv_dead_cache_title", dead_cnt),
                subtext=L.g("adv_dead_cache_sub", dead_ttl),
                icon="msg_clear",
                on_click=lambda *args: self._clear_dead_cache(),
            )
        )
        items.append(
            Switch(
                key="doomsday_mode_enabled",
                text=L.g("adv_doomsday_title"),
                default=True,
                subtext=L.g("adv_doomsday_sub", doomsday_cnt),
                icon="msg_saved",
            )
        )
        items.append(
            Switch(
                key="auto_sort_by_ping",
                text=L.g("adv_autosort_title"),
                default=True,
                subtext=L.g("adv_autosort_sub"),
                icon="msg_list",
            )
        )

        items.append(Divider())

        # 3. Переключение прокси
        auto_switch_active = bool(self.get_setting("auto_switch_enabled", True))

        def on_auto_switch_master_change(val):
            if dex.loaded:
                dex.call("pySetAutoConnect", bool(val) and bool(plugin.get_setting("auto_connect_on_enable", True)))

        def on_auto_conn_sub_change(val):
            if dex.loaded:
                dex.call("pySetAutoConnect", bool(val) and bool(plugin.get_setting("auto_switch_enabled", True)))

        items.append(Header(text=L.g("adv_header_switch")))
        items.append(
            Switch(
                key="auto_switch_enabled",
                text=L.g("auto_switch_master"),
                default=True,
                icon="msg_download",
                on_change=make_master_toggle("auto_switch_enabled", on_auto_switch_master_change),
            )
        )
        if auto_switch_active:
            items.append(
                Switch(
                    key="auto_connect_on_enable",
                    text=L.g("auto_connect_enable"),
                    default=True,
                    icon="msg_link2",
                    on_change=on_auto_conn_sub_change,
                )
            )
            _nc_d = int(self.get_setting("auto_enable_no_conn_delay", 3))
            _add_slider(
                "auto_enable_no_conn_delay",
                L.g("auto_enable_no_conn_delay_title"),
                1,
                30,
                _nc_d,
                left_lbl="1s",
                right_lbl="30s",
                fallback_click=lambda *args: self._show_no_conn_delay_picker(*args),
                fallback_sub=f"{_nc_d}s",
            )
            _ms_t = int(self.get_setting("media_stall_timeout_seconds", 8))
            _add_slider(
                "media_stall_timeout_seconds",
                L.g("media_stall_timeout_title"),
                1,
                30,
                _ms_t,
                left_lbl="1s",
                right_lbl="30s",
                fallback_click=lambda *args: self._show_media_stall_timeout_picker(*args),
                fallback_sub=f"{_ms_t}s",
            )
            cur_strat = int(self.get_setting("auto_switch_strategy", 0))
            strat_label = L.g("strategy_lowest_ping") if cur_strat == 0 else (L.g("strategy_random") if cur_strat == 1 else L.g("strategy_sequential"))
            items.append(
                Text(
                    text=L.g("auto_switch_strategy_title"),
                    subtext=strat_label,
                    icon="msg_list",
                    on_click=lambda *args: self._show_strategy_picker(*args),
                )
            )
            cooldown_active = bool(self.get_setting("proxy_cooldown_enabled", True))
            items.append(
                Switch(
                    key="proxy_cooldown_enabled",
                    text=L.g("proxy_cooldown_title"),
                    default=True,
                    icon="msg_block",
                    on_change=make_master_toggle("proxy_cooldown_enabled"),
                )
            )
            if cooldown_active:
                cur_cd_min = max(1, int(round(int(self.get_setting("proxy_cooldown_duration", 900)) / 60.0)))
                _add_slider(
                    "proxy_cooldown_duration",
                    L.g("proxy_cooldown_duration_title"),
                    1,
                    60,
                    cur_cd_min,
                    left_lbl="1m",
                    right_lbl="60m",
                    mult=60,
                    fallback_click=lambda *args: self._show_cooldown_picker(*args),
                    fallback_sub=f"{cur_cd_min}m",
                )
            items.append(
                Switch(
                    key="smart_analysis_enabled",
                    text=L.g("smart_analysis_title"),
                    default=True,
                    icon="msg_info",
                )
            )

        items.append(Divider())

        # 4. Экономия ресурсов
        items.append(Header(text=L.g("adv_header_perf")))
        items.append(
            Switch(
                key="adaptive_timer",
                text=L.g("adv_adaptive_title"),
                default=True,
                subtext=L.g("adv_adaptive_sub"),
                icon="msg_instant",
            )
        )
        items.append(
            Switch(
                key="skip_when_screen_off",
                text=L.g("adv_screen_off_title"),
                default=True,
                subtext=L.g("adv_screen_off_sub"),
                icon="msg_recent",
            )
        )

        items.append(Divider())

        # 5. Данные и обслуживание
        items.append(Header(text=L.g("adv_header_data")))
        items.append(
            Text(
                text=L.g("import_title"),
                icon="msg_download",
                on_click=lambda *args: self._on_import_click(*args),
            )
        )
        items.append(
            Text(
                text=L.g("export_title"),
                icon="msg_share",
                on_click=lambda *args: self._on_export_click(*args),
            )
        )
        items.append(
            Text(
                text=L.g("results_title", len(self._last_results)),
                icon="msg_link2",
                on_click=lambda *args: self._open_cached_results_sheet(*args),
            )
        )
        items.append(
            Text(
                text=L.g("tools_opt_dedup"),
                icon="msg_delete",
                on_click=lambda *args: self._deduplicate_tg_proxies(show_toast=True),
            )
        )
        items.append(
            Switch(
                key="show_proxy_badges",
                text=L.g("adv_badges_title"),
                default=True,
                subtext=L.g("adv_badges_sub"),
                icon="msg_language",
            )
        )
        items.append(
            Text(
                text=L.g("net_ctx_vpn") if self._is_vpn_active() else L.g("net_ctx_direct"),
                subtext=L.g("net_ctx_sub"),
                icon="msg_permissions",
            )
        )
        items.append(
            Text(
                text=L.g("wizard_rerun"),
                icon="msg_settings",
                on_click=lambda *args: (self.set_setting("setup_completed", False), self.set_setting("setup_step", 0), self._open_setup_wizard(start_step=0, act_arg=args[0] if args else None)),
            )
        )

        return items

    def _get_sponsors_list(self):
        if hasattr(self, "_cached_sponsors") and self._cached_sponsors:
            return self._cached_sponsors
        raw = self.get_setting("cached_sponsors", None)
        if raw:
            try:
                data = _safe_json_loads(raw)
                if isinstance(data, list) and data:
                    self._cached_sponsors = data
                    return data
            except Exception:
                pass
        return [
            {
                "title": {"ru": "Тест 1", "en": "Test 1"},
                "description": {"ru": "Крутой первый", "en": "Cool first"},
                "icon": "punipuni_ayu/1",
                "url": "https://t.me/MaxExteraPlugins",
            },
            {
                "title": {"ru": "Тест 2", "en": "Test 2"},
                "description": {"ru": "Крутой второй", "en": "Cool second"},
                "icon": "punipuni_ayu/2",
                "url": "https://t.me/itNotMax",
            },
        ]

    def _fetch_sponsors_remote(self):
        urls = [
            "https://raw.githubusercontent.com/MaxExteraPlugins/proxy_manager/main/proxy_sponsors.json",
            "https://github.com/MaxExteraPlugins/proxy_manager/raw/main/proxy_sponsors.json",
        ]
        for url in urls:
            try:
                text = _fetch_url_text(url)
                if text:
                    data = _safe_json_loads(text)
                    if data and "channels" in data:
                        chs = data.get("channels", [])
                        if chs and isinstance(chs, list):
                            self._cached_sponsors = chs
                            self.set_setting("cached_sponsors", json.dumps(chs))
                            return chs
            except Exception as e:
                self.log(f"fetch_sponsors_remote error for {url}: {e}")
        return None

    def _build_sponsors_cards_view(self, act):
        try:
            from android.widget import HorizontalScrollView, LinearLayout
            from android.view import Gravity
            from org.telegram.messenger import AndroidUtilities

            scroll = HorizontalScrollView(act)
            scroll.setHorizontalScrollBarEnabled(False)
            scroll.setClipToPadding(False)

            row = LinearLayout(act)
            row.setOrientation(LinearLayout.HORIZONTAL)
            row.setGravity(Gravity.CENTER_VERTICAL)
            dp = AndroidUtilities.dp
            row.setPadding(dp(16), dp(8), dp(16), dp(8))
            scroll.addView(row, LinearLayout.LayoutParams(-2, -2))

            sponsors = self._get_sponsors_list()
            self._populate_sponsor_cards(row, sponsors, act)

            def _refresh():
                fresh = self._fetch_sponsors_remote()
                if fresh:
                    run_on_ui_thread(lambda: self._populate_sponsor_cards(row, fresh, act))

            threading.Thread(target=_refresh, daemon=True).start()
            return scroll
        except Exception as e:
            self.log(f"build_sponsors_cards_view error: {e}")
            return None

    def _populate_sponsor_cards(self, container, sponsors, act):
        if not container or not act or not sponsors:
            return
        try:
            container.removeAllViews()
            from android.widget import LinearLayout, TextView, ImageView
            from android.view import Gravity, View
            from android.util import TypedValue
            from android.graphics.drawable import GradientDrawable
            from org.telegram.messenger import AndroidUtilities, R
            from org.telegram.ui.ActionBar import Theme
            from org.telegram.ui.Components import BackupImageView, LayoutHelper

            dp = AndroidUtilities.dp
            pal = _M3Palette.resolve(act)

            for item in sponsors:
                if not isinstance(item, dict):
                    continue
                title_obj = item.get("title", {})
                if isinstance(title_obj, dict):
                    title_text = title_obj.get("ru" if L.is_ru() else "en") or title_obj.get("en") or title_obj.get("ru") or ""
                else:
                    title_text = str(title_obj or "")

                desc_obj = item.get("description", {})
                if isinstance(desc_obj, dict):
                    desc_text = desc_obj.get("ru" if L.is_ru() else "en") or desc_obj.get("en") or desc_obj.get("ru") or ""
                else:
                    desc_text = str(desc_obj or "")

                icon_str = str(item.get("icon") or "")
                url = str(item.get("url") or "")

                card = LinearLayout(act)
                card.setOrientation(LinearLayout.VERTICAL)
                card.setGravity(Gravity.CENTER_HORIZONTAL)
                card.setPadding(dp(16), dp(16), dp(16), dp(14))
                card.setElevation(0.0)
                card.setClickable(True)
                card.setFocusable(True)
                try:
                    card.setBackground(_m3_ripple(pal.surfaceContainer, pal.rippleOnSurface, 24, 24, 0))
                except Exception:
                    pass

                avatar = BackupImageView(act)
                avatar.setRoundRadius(dp(24))
                avatar.setAspectFit(True)
                card.addView(avatar, LayoutHelper.createLinear(130, 130, Gravity.CENTER_HORIZONTAL, 0, 0, 0, 10))
                _load_sponsor_icon(avatar, icon_str, title_text, url)

                name = TextView(act)
                name.setText(title_text)
                name.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15.5)
                name.setGravity(Gravity.CENTER)
                name.setSingleLine(True)
                try:
                    name.setTextColor(pal.onSurface)
                    name.setTypeface(AndroidUtilities.bold())
                except Exception:
                    pass
                card.addView(name, LayoutHelper.createLinear(-1, -2, Gravity.CENTER_HORIZONTAL, 0, 0, 0, 4))

                d = TextView(act)
                d.setText(desc_text)
                d.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13)
                d.setGravity(Gravity.CENTER)
                try:
                    d.setTextColor(pal.onSurfaceVariant)
                except Exception:
                    pass
                card.addView(d, LayoutHelper.createLinear(-1, -2, Gravity.CENTER_HORIZONTAL, 0, 0, 0, 12))

                try:
                    btn_row = LinearLayout(act)
                    btn_row.setOrientation(LinearLayout.HORIZONTAL)
                    btn_row.setGravity(Gravity.CENTER)
                    btn_row.setPadding(dp(14), dp(9), dp(14), dp(9))
                    btn_row.setClickable(True)
                    btn_row.setFocusable(True)
                    try:
                        btn_row.setBackground(_m3_ripple(pal.primaryContainer, pal.rippleOnContainer, 999, 999, 0))
                    except Exception:
                        pass

                    icon_v = ImageView(act)
                    icon_v.setScaleType(ImageView.ScaleType.CENTER_INSIDE)
                    try:
                        res_id = getattr(R.drawable, "msg_channel")
                        from androidx.core.content import ContextCompat
                        drawable = ContextCompat.getDrawable(act, res_id)
                        if drawable is not None:
                            drawable.setTint(pal.onPrimaryContainer)
                            icon_v.setImageDrawable(drawable)
                    except Exception:
                        pass
                    btn_row.addView(icon_v, LayoutHelper.createLinear(18, 18, Gravity.CENTER_VERTICAL, 0, 0, 6, 0))

                    tv = TextView(act)
                    tv.setText(L.g("open_channel"))
                    tv.setAllCaps(False)
                    tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13)
                    tv.setMaxLines(2)
                    tv.setHorizontallyScrolling(False)
                    tv.setGravity(Gravity.CENTER)
                    try:
                        tv.setTextColor(pal.onPrimaryContainer)
                        tv.setTypeface(AndroidUtilities.getTypeface(AndroidUtilities.TYPEFACE_ROBOTO_MEDIUM))
                    except Exception:
                        pass
                    btn_row.addView(tv, LinearLayout.LayoutParams(-2, -2))

                    def _open(v=None, u=url):
                        _m3_haptic(v)
                        if u:
                            try:
                                from org.telegram.messenger.browser import Browser
                                Browser.openUrl(act, u)
                            except Exception:
                                pass

                    _set_click_listener(btn_row, _open)
                    _set_click_listener(card, _open)
                    card.addView(btn_row, LayoutHelper.createLinear(-1, -2))
                except Exception:
                    pass

                lp = LinearLayout.LayoutParams(dp(260), -2)
                lp.rightMargin = dp(12)
                container.addView(card, lp)

            container.requestLayout()
        except Exception as e:
            self.log(f"populate_sponsor_cards error: {e}")

    def _open_cached_results_sheet(self, *args):
        try:
            from android.widget import Toast
            view = args[0] if args else None
            act, f = _get_context_and_fragment(view)
            if not act:
                act = _get_act()
            if not act:
                return
            results = self._last_results or self._load_saved_results()
            if not results:
                Toast.makeText(act, L.g("no_cached_results"), Toast.LENGTH_SHORT).show()
                return
            self._show_results_bottom_sheet(
                results, len(self._get_channels_config()), len(results)
            )
        except Exception as e:
            self.log(f"open_cached_results error: {e}")

    def _on_depth_click(self, *args):
        try:
            view = args[0] if args else None
            act, _ = _get_context_and_fragment(view)
            if not act:
                act = _get_act()
            if not act:
                return
            builder = AlertDialogBuilder(act)
            builder.set_title(L.g("search_depth"))
            builder.set_message(L.g("search_depth_sub"))
            opts = [L.g("depth_1"), L.g("depth_3"), L.g("depth_7")]
            cur_depth = self._get_depth_days()
            cur_idx = 0 if cur_depth == 1 else (1 if cur_depth == 3 else 2)

            display_opts = []
            for i, opt in enumerate(opts):
                if i == cur_idx:
                    display_opts.append(f"{opt}  ✓")
                else:
                    display_opts.append(opt)

            def on_selected(d, which):
                d.dismiss()
                self.set_setting("search_depth", which)
                plugin._rebuild_settings_ui()

            builder.set_items(display_opts, on_selected)
            builder.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
            builder.show()
        except Exception as e:
            self.log(f"on_depth_click error: {e}")

    def _open_telegram_proxy_settings(self, *args):
        try:
            view = args[0] if args else None
            act, f = _get_context_and_fragment(view)
            if f is not None:
                from org.telegram.ui import ProxyListActivity
                f.presentFragment(ProxyListActivity())
        except Exception as e:
            self.log(f"open_tg_proxy error: {e}")

    def _on_start_scan_clicked(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if not act:
            act = _get_act()

        if self._is_scanning:
            if act is not None:
                self._show_loading_dialog(act)
            else:
                BulletinHelper.show_info(L.g("scan_in_progress"))
            return

        all_ch = self._get_channels_config()
        channels = [c for c in all_ch if c.get("enabled", True)]
        if not channels:
            BulletinHelper.show_error(L.g("no_channels"))
            return

        self._scan_token = getattr(self, "_scan_token", 0) + 1
        cur_token = self._scan_token
        self._is_scanning = True
        self._cancel_scan = False
        self._progress = 5
        self._last_progress_message = L.g("scan_progress_title")

        if act is not None:
            self._show_loading_dialog(act)

        threading.Thread(
            target=self._run_scan_worker,
            args=(channels, self._get_depth_days(), cur_token),
            daemon=True,
        ).start()

    def _resolve_channel_peer(self, ch_name, timeout=8.0):
        account = int(UserConfig.selectedAccount)
        mc = MessagesController.getInstance(account)
        try:
            did = int(ch_name)
            peer = mc.getInputPeer(jlong(did))
            if peer is not None:
                chat_obj = mc.getChat(jlong(-did if did < 0 else did))
                return peer, chat_obj
        except Exception:
            pass

        clean_ch = str(ch_name or "").lstrip("@").strip()
        if not clean_ch:
            return None, None
        cache_key = clean_ch.lower()
        peer_cache = getattr(self, "_peer_cache", None)
        if peer_cache is None:
            peer_cache = {}
            self._peer_cache = peer_cache
        if cache_key in peer_cache:
            cached_peer, cached_chat = peer_cache[cache_key]
            if cached_peer is not None:
                return cached_peer, cached_chat

        try:
            cached_obj = mc.getUserOrChat(clean_ch)
            if cached_obj is not None and not getattr(cached_obj, "min", False):
                p = mc.getInputPeer(cached_obj)
                if p is not None and (getattr(p, "access_hash", 0) != 0 or getattr(p, "chat_id", 0) != 0):
                    peer_cache[cache_key] = (p, cached_obj)
                    return p, cached_obj
        except Exception:
            pass

        req = _tl_new_compat("org.telegram.tlgen.TLMethod_contacts_resolveUsername", "org.telegram.tgnet.TLRPC$TL_contacts_resolveUsername")
        req.username = clean_ch
        resp, err = _send_sync_request(req, timeout=timeout)
        if resp is not None and getattr(resp, "chats", None) and resp.chats.size() > 0:
            chat = resp.chats.get(0)
            mc.putChats(resp.chats, False)
            peer = mc.getInputPeer(chat)
            if peer is not None:
                peer_cache[cache_key] = (peer, chat)
                return peer, chat
        return None, None

    def _fetch_channel_candidates(self, ch_entry, depth_days=1, max_batches=12, limit=50, is_quick=False, only_tls=False):
        ch_name = ch_entry.get("chat", "") if isinstance(ch_entry, dict) else str(ch_entry)
        topic_id = ch_entry.get("topic_id") if isinstance(ch_entry, dict) else None
        display_name = ch_entry.get("display", ch_name) if isinstance(ch_entry, dict) else ch_name
        if not ch_name:
            return [], 0

        if (isinstance(ch_entry, dict) and ch_entry.get("type") == "url") or str(ch_name).lower().startswith(("http://", "https://")):
            try:
                url_cands = _fetch_url_proxy_candidates(ch_name, display_name)
                if only_tls:
                    url_cands = [
                        c for c in url_cands
                        if "socks" not in str(c.get("type", "")).lower()
                        and int(c.get("port") or 0) == 443
                        and _is_fake_tls_secret(c.get("secret", ""))
                    ]
                return (url_cands[:limit] if is_quick else url_cands), 0
            except Exception as ex:
                self.log(f"URL source scan error {ch_name}: {ex}")
                return [], 0

        account = int(UserConfig.selectedAccount)
        mc = MessagesController.getInstance(account)
        now = int(time.time())
        ch_flag = ch_entry.get("flag", 1) if isinstance(ch_entry, dict) else 1
        try:
            ch_flag = int(ch_flag)
        except Exception:
            ch_flag = 1

        if is_quick:
            channel_cutoff = 0
            channel_max_batches = max_batches
        elif ch_flag == 0:
            channel_cutoff = 0
            channel_max_batches = 25
        elif ch_flag == 101:
            channel_cutoff = now - 1 * 86400
            channel_max_batches = max_batches
        elif ch_flag == 103:
            channel_cutoff = now - 3 * 86400
            channel_max_batches = max_batches
        elif ch_flag == 107:
            channel_cutoff = now - 7 * 86400
            channel_max_batches = max_batches
        else:
            channel_cutoff = now - depth_days * 86400
            channel_max_batches = max_batches

        req_timeout = 6.0 if is_quick else 10.0
        peer, chat = self._resolve_channel_peer(ch_name, timeout=req_timeout)
        if peer is None:
            return [], 0

        is_forum = False
        if chat is not None:
            try:
                ChatObject = jclass("org.telegram.messenger.ChatObject")
                is_forum = bool(ChatObject.isForum(chat))
            except Exception:
                try:
                    is_forum = bool(getattr(chat, "forum", False))
                except Exception:
                    pass

        all_candidates = {}
        msgs_checked = 0

        def _collect_msg(m_obj):
            proxies = _extract_proxy_candidates_from_message(m_obj)
            m_id = getattr(m_obj, "id", None)
            msg_link = _build_msg_link(ch_name, topic_id, m_id)
            added_here = 0
            for p in proxies:
                if only_tls:
                    p_type = str(p.get("type", "MTProto")).lower()
                    port = int(p.get("port") or 443)
                    if "socks" in p_type or port != 443 or not _is_fake_tls_secret(p.get("secret", "")):
                        continue
                p["source"] = display_name
                if msg_link:
                    p["msg_link"] = msg_link
                key = (p["type"], p["server"].lower(), p["port"], p["secret"])
                if key not in all_candidates:
                    all_candidates[key] = p
                    added_here += 1
            return added_here

        found_single = False
        if topic_id is not None and int(topic_id) > 0:
            tid = int(topic_id)
            try:
                input_chan = None
                if hasattr(peer, "channel_id") and getattr(peer, "channel_id", 0) != 0:
                    input_chan = _tl_new_compat("org.telegram.tlgen.TLGen_InputChannel_inputChannel", "org.telegram.tgnet.TLRPC$TL_inputChannel")
                    input_chan.channel_id = peer.channel_id
                    input_chan.access_hash = getattr(peer, "access_hash", 0)
                elif chat is not None and hasattr(mc, "getInputChannel"):
                    input_chan = mc.getInputChannel(chat)

                if input_chan is not None:
                    ch_req = _tl_new_compat("org.telegram.tlgen.TLMethod_channels_getMessages", "org.telegram.tgnet.TLRPC$TL_channels_getMessages")
                    ch_req.channel = input_chan
                    from java.lang import Integer
                    ch_req.id = ArrayList()
                    _im = _tl_new_compat("org.telegram.tlgen.TLGen_InputMessage_inputMessageID") if "tlgen." in str(ch_req.getClass().getName()) else None
                    if _im is not None:
                        _im.id = int(tid)
                        ch_req.id.add(_im)
                    else:
                        ch_req.id.add(Integer.valueOf(tid))
                    m_resp, _ = _send_sync_request(ch_req, timeout=req_timeout)
                    if m_resp is not None and getattr(m_resp, "messages", None):
                        for sm in _iter_java_list(m_resp.messages):
                            if getattr(sm, "id", None) is not None:
                                msgs_checked += 1
                                if _collect_msg(sm) > 0:
                                    found_single = True
            except Exception as ex:
                self.log(f"Fetch via TL_channels_getMessages error: {ex}")

            if not found_single:
                try:
                    single_req = _tl_new_compat("org.telegram.tlgen.TLMethod_messages_getHistory", "org.telegram.tgnet.TLRPC$TL_messages_getHistory")
                    single_req.peer = peer
                    single_req.offset_id = tid
                    single_req.offset_date = 0
                    single_req.add_offset = -5
                    single_req.limit = 10
                    single_req.max_id = 0
                    single_req.min_id = 0
                    single_req.hash = 0
                    s_resp, _ = _send_sync_request(single_req, timeout=req_timeout)
                    if s_resp is not None and getattr(s_resp, "messages", None):
                        for sm in _iter_java_list(s_resp.messages):
                            sm_id = getattr(sm, "id", None)
                            if sm_id == tid or (sm_id is not None and abs(sm_id - tid) <= 1):
                                msgs_checked += 1
                                if _collect_msg(sm) > 0:
                                    found_single = True
                except Exception as ex:
                    self.log(f"Fetch single post around {topic_id} error: {ex}")

            # Single channel post (non-forum) already found proxies in quick mode -> done immediately
            if is_quick and found_single and not is_forum:
                return list(all_candidates.values()), msgs_checked

        offset_id = 0
        stop_channel = False
        empty_reply_batches = 0
        for batch_idx in range(channel_max_batches):
            if stop_channel or (not is_quick and self._cancel_scan):
                break

            h_resp = None
            h_err = None
            if topic_id is not None and int(topic_id) > 0:
                hist_req = _tl_new_compat("org.telegram.tlgen.TLMethod_messages_getReplies", "org.telegram.tgnet.TLRPC$TL_messages_getReplies")
                hist_req.peer = peer
                hist_req.msg_id = int(topic_id)
                hist_req.offset_id = offset_id
                hist_req.offset_date = 0
                hist_req.add_offset = 0
                hist_req.limit = limit
                hist_req.max_id = 0
                hist_req.min_id = 0
                hist_req.hash = 0
                h_resp, h_err = _send_sync_request(hist_req, timeout=req_timeout)

            if h_err is not None or h_resp is None:
                if topic_id is not None and int(topic_id) > 0:
                    if ch_flag == 0 or found_single or batch_idx > 0 or is_forum:
                        break
                hist_req = _tl_new_compat("org.telegram.tlgen.TLMethod_messages_getHistory", "org.telegram.tgnet.TLRPC$TL_messages_getHistory")
                hist_req.peer = peer
                hist_req.offset_id = offset_id
                hist_req.offset_date = 0
                hist_req.add_offset = 0
                hist_req.limit = limit
                hist_req.max_id = 0
                hist_req.min_id = 0
                hist_req.hash = 0
                h_resp, h_err = _send_sync_request(hist_req, timeout=req_timeout)

            if h_err is not None or h_resp is None:
                break

            msgs = getattr(h_resp, "messages", None)
            if not msgs or msgs.size() == 0:
                break

            msgs_checked += msgs.size()
            batch_added = 0
            for m in _iter_java_list(msgs):
                m_date = getattr(m, "date", 0)
                if batch_idx > 0 and channel_cutoff > 0 and m_date < channel_cutoff:
                    stop_channel = True
                    break
                batch_added += _collect_msg(m)
                offset_id = getattr(m, "id", offset_id)

            if topic_id is not None and int(topic_id) > 0 and not is_forum:
                if batch_added == 0:
                    empty_reply_batches += 1
                    if empty_reply_batches >= 2 or found_single:
                        break
                else:
                    empty_reply_batches = 0

        return list(all_candidates.values()), msgs_checked

    def _perform_scan(self, channels, depth_days, max_batches=None, progress_cb=None):
        from concurrent.futures import ThreadPoolExecutor, as_completed

        enabled_channels = [c for c in (channels or []) if not isinstance(c, dict) or c.get("enabled", True)]
        if not enabled_channels:
            return []

        if max_batches is None:
            eff_batches = 2 if depth_days <= 1 else (4 if depth_days <= 3 else 6)
        else:
            eff_batches = int(max_batches)

        all_candidates = {}
        checked_msgs_total = 0
        only_tls = bool(self.get_setting("only_tls_enabled", False))
        lock = threading.Lock()
        done_ch = 0
        total_ch = len(enabled_channels)

        def _scan_one(ch_entry):
            if self._cancel_scan:
                return [], 0, ch_entry
            cands, m_cnt = self._fetch_channel_candidates(
                ch_entry, depth_days=depth_days, max_batches=eff_batches, limit=50, is_quick=False, only_tls=only_tls
            )
            return cands, m_cnt, ch_entry

        workers = min(5, max(1, total_ch))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(_scan_one, ch) for ch in enabled_channels]
            for fut in as_completed(futs):
                if self._cancel_scan:
                    break
                try:
                    cands, m_cnt, ch_entry = fut.result()
                except Exception as e:
                    self.log(f"Scan worker channel error: {e}")
                    cands, m_cnt, ch_entry = [], 0, {}
                with lock:
                    done_ch += 1
                    checked_msgs_total += m_cnt
                    for p in cands:
                        key = (p["type"], p["server"].lower(), p["port"], p["secret"])
                        if key not in all_candidates:
                            all_candidates[key] = p
                    if progress_cb:
                        disp = ch_entry.get("display", ch_entry.get("chat", "")) if isinstance(ch_entry, dict) else str(ch_entry)
                        progress_cb(done_ch, total_ch, disp, checked_msgs_total, len(all_candidates))

        candidates_list = self._filter_candidates_dead_and_host(list(all_candidates.values()), apply_host_limit=False)
        candidates_list = self._prioritize_candidates_smart(candidates_list)
        # Round-robin interleave by source and place MTProto/SOCKS5 before WebProxy so first chunks are fast
        by_src = {}
        for c in candidates_list:
            by_src.setdefault(str(c.get("source") or ""), []).append(c)
        interleaved = []
        src_lists = list(by_src.values())
        idx_rr = 0
        while True:
            added_rr = False
            for sl in src_lists:
                if idx_rr < len(sl):
                    interleaved.append(sl[idx_rr])
                    added_rr = True
            if not added_rr:
                break
            idx_rr += 1
        non_web = [c for c in interleaved if str(c.get("type") or "").lower() != "webproxy"]
        web_only = [c for c in interleaved if str(c.get("type") or "").lower() == "webproxy"]
        candidates_list = non_web + web_only
        scan_cap = 100 if depth_days <= 1 else (160 if depth_days <= 3 else 220)
        if len(candidates_list) > scan_cap:
            candidates_list = candidates_list[:scan_cap]
        self._last_candidates_count = len(candidates_list)
        if not candidates_list or self._cancel_scan:
            return []

        if progress_cb:
            progress_cb(-1, total_ch, 0, 0, len(candidates_list))

        alive_proxies = []
        total_cands = len(candidates_list)
        chunk_size = 16
        for start_i in range(0, total_cands, chunk_size):
            if self._cancel_scan:
                break
            chunk = candidates_list[start_i:start_i + chunk_size]
            res_chunk = _batch_check_candidates(chunk, timeout_ms=2500)
            if res_chunk:
                alive_proxies.extend(res_chunk)
            if progress_cb:
                done_cnt = min(start_i + len(chunk), total_cands)
                progress_cb(-1, total_ch, len(alive_proxies), done_cnt, total_cands)

        alive_proxies.sort(key=lambda x: x.get("ping", 999999))
        alive_proxies = self._limit_proxies_per_host(alive_proxies)
        _enrich_proxies_with_country(alive_proxies)
        whitelist = self._get_whitelist()
        if whitelist and alive_proxies:
            wl_matched = [p for p in alive_proxies if p.get("country_code", "").upper() in whitelist]
            if wl_matched:
                alive_proxies = wl_matched
            else:
                unknowns = [p for p in alive_proxies if not p.get("country_code")]
                if len(unknowns) == len(alive_proxies):
                    alive_proxies = unknowns
                else:
                    alive_proxies = []
        return alive_proxies

    def _run_scan_worker(self, channels, depth_days, scan_token=None):
        try:
            total_ch = len(channels)
            def update_progress(cur, total, ch_name, msgs_cnt, found_cnt):
                if scan_token is not None and scan_token != getattr(self, "_scan_token", None):
                    return
                if cur == -1:
                    pct = 80 + int((msgs_cnt / max(1, found_cnt)) * 18)
                    text = L.g("scan_progress_ping", msgs_cnt, found_cnt)
                    if isinstance(ch_name, int):
                        text = f"{text}\nНайдено рабочих: {ch_name}" if L.is_ru() else f"{text}\nWorking found: {ch_name}"
                else:
                    pct = 5 + int(((cur - 1) / max(1, total)) * 75)
                    text = L.g("scan_progress_msg", cur, total, ch_name, msgs_cnt, found_cnt)
                self._set_progress(pct, text)

            first_name = channels[0].get("display", channels[0].get("chat", ""))
            if scan_token is None or scan_token == getattr(self, "_scan_token", None):
                self._set_progress(5, L.g("scan_progress_msg", 1, total_ch, first_name, 0, 0))

            # Start dead proxy cleanup immediately in parallel with scanning
            if self.get_setting("auto_clean_enabled", False) and self.get_setting("auto_clean_after_scan", False):
                self._trigger_background_auto_clean()

            alive_proxies = self._perform_scan(channels, depth_days, progress_cb=update_progress)

            if not alive_proxies and (bool(self.get_setting("doomsday_mode_enabled", True)) or bool(self.get_setting("offline_harvest_enabled", True))):
                stored_cands = self._get_offline_stored_candidates(only_tls=bool(self.get_setting("only_tls_enabled", False)))
                if stored_cands:
                    alive_proxies = _batch_check_candidates(stored_cands[:120], timeout_ms=2500) or []

            if scan_token is not None and scan_token != getattr(self, "_scan_token", None):
                return
            if self._cancel_scan:
                return

            self._set_progress(100, L.g("scan_dialog_title"))
            time.sleep(0.3)
            self._dismiss_loading_dialog()

            if self._cancel_scan:
                return

            if not alive_proxies:
                cand_cnt = getattr(self, "_last_candidates_count", 0)
                err_msg = L.g("no_alive_proxies", cand_cnt) if cand_cnt > 0 else L.g("no_proxies_found")
                run_on_ui_thread(
                    lambda: BulletinHelper.show_error(err_msg)
                )
                return

            self._save_results(alive_proxies)

            auto_add = (self.get_setting("auto_add_enabled", False) and self.get_setting("auto_add_after_scan", False)) or self.get_setting("auto_add_proxies", False)
            if auto_add:
                links = [p.get("link") or p.get("url") for p in alive_proxies if (p.get("link") or p.get("url"))]
                if links and dex.loaded:
                    dex.call("pyAddAllProxies", json.dumps(links))
                    self._record_added_proxies(alive_proxies)
                    self._enforce_proxy_limit()
                    if bool(self.get_setting("auto_sort_by_ping", True)):
                        self._sort_tg_proxies_by_ping(silent=True)

            run_on_ui_thread(
                lambda: self._show_results_bottom_sheet(
                    alive_proxies, len(channels), len(alive_proxies)
                )
            )

        except Exception as e:
            self.log(f"General scan worker error: {e}")
            if scan_token is None or scan_token == getattr(self, "_scan_token", None):
                self._dismiss_loading_dialog()
        finally:
            if scan_token is None or scan_token == getattr(self, "_scan_token", None):
                self._is_scanning = False

    def _handle_proxy_toggled_on(self, settings):
        needs_working = False
        if settings is None:
            needs_working = True
        else:
            try:
                if not settings.isValid():
                    needs_working = True
                else:
                    addr = str(settings.getAddress())
                    port = int(settings.getPort())
                    stype = "MTProto" if settings.getType() and "MTPROTO" in str(settings.getType()).upper() else "SOCKS5"
                    ping = -1
                    if dex.loaded:
                        ping = dex.call("pyCheckProxy", stype, addr, port, 700)
                    if ping < 0:
                        needs_working = True
            except Exception:
                needs_working = True

        if not needs_working:
            return

        threading.Thread(target=self._auto_connect_worker, daemon=True).start()

    def _auto_enable_on_no_connection_worker(self):
        if getattr(self, "_is_quick_searching", False) or getattr(self, "_is_auto_connecting", False) or getattr(self, "_is_auto_enabling", False):
            return
        self._is_auto_enabling = True
        try:
            from org.telegram.messenger import SharedConfig
            if SharedConfig.isProxyEnabled():
                return

            # 1. Try saved proxies in Telegram first
            if dex.loaded and dex.call("pyTryEnableAliveSavedProxy", 2200):
                run_on_ui_thread(lambda: BulletinHelper.show_info(L.g("auto_enable_no_conn_triggered")))
                self._on_proxy_switched()
                return

            # 2. Try plugin offline reserve (verified cache + harvested raw pool)
            only_tls = bool(self.get_setting("only_tls_enabled", False))
            stored = self._get_offline_stored_candidates(only_tls=only_tls)
            if stored:
                whitelist = self._get_whitelist()
                for i in range(0, min(len(stored), 180), 40):
                    chunk = stored[i:i + 40]
                    best = None
                    if not whitelist and dex.loaded:
                        w_str = dex.call("pyBatchCheckFirstAlive", json.dumps(chunk), 2500, False)
                        if w_str:
                            try:
                                best = json.loads(str(w_str))
                            except Exception:
                                best = None
                    else:
                        alive_cached = _batch_check_candidates(chunk, timeout_ms=2500)
                        if alive_cached:
                            if whitelist:
                                _enrich_proxies_with_country(alive_cached)
                                wl_matched = [p for p in alive_cached if p.get("country_code", "").upper() in whitelist]
                                if wl_matched:
                                    best = wl_matched[0]
                                else:
                                    unknowns = [p for p in alive_cached if not p.get("country_code")]
                                    if len(unknowns) == len(alive_cached):
                                        best = unknowns[0]
                            else:
                                best = alive_cached[0]
                    if best:
                        link = best.get("link") or best.get("url", "")
                        if link and _py_apply_proxy(link):
                            self._update_doomsday_cache([best])
                            run_on_ui_thread(lambda: BulletinHelper.show_info(L.g("auto_enable_no_conn_triggered")))
                            self._on_proxy_switched()
                            return

            # 3. Fallback: trigger quick search (which also handles offline URL sources)
            run_on_ui_thread(lambda: BulletinHelper.show_info(L.g("auto_enable_no_conn_triggered")))
            self._quick_search_and_connect()
        except Exception as e:
            self.log(f"auto_enable_on_no_connection error: {e}")
        finally:
            self._is_auto_enabling = False

    def _quick_fetch_channel_candidates(self, ch_item, limit=25, max_batches=1, only_tls=False):
        cands, _ = self._fetch_channel_candidates(
            ch_item, depth_days=1, max_batches=max_batches, limit=limit, is_quick=True, only_tls=only_tls
        )
        return cands

    def _quick_search_and_connect(self):
        if getattr(self, "_is_quick_searching", False) or getattr(self, "_is_scanning", False):
            run_on_ui_thread(lambda: BulletinHelper.show_info(L.g("quick_search_in_progress")))
            return
        self._is_quick_searching = True

        def run():
            try:
                from concurrent.futures import ThreadPoolExecutor, as_completed

                run_on_ui_thread(lambda: BulletinHelper.show_info(L.g("quick_search_searching")))

                # If proxy is currently OFF and Telegram is stuck connecting, try an alive saved proxy first
                # so Telegram can connect and fetch fresh proxies from channels if needed
                try:
                    from org.telegram.messenger import SharedConfig
                    if not SharedConfig.isProxyEnabled() and dex.loaded:
                        conn_state = dex.call("pyGetConnectionState")
                        if conn_state not in (3, 5):
                            if dex.call("pyTryEnableAliveSavedProxy", 2200):
                                for _ in range(8):
                                    time.sleep(0.25)
                                    st_now = dex.call("pyGetConnectionState")
                                    if st_now in (3, 5):
                                        break
                except Exception:
                    pass

                conn_state = _call_dex("pyGetConnectionState")
                is_tg_online = conn_state in (3, 5)

                all_ch = self._get_channel_tokens()
                channels = [c for c in all_ch if not isinstance(c, dict) or c.get("enabled", True)]
                stored_cands = self._get_offline_stored_candidates(only_tls=bool(self.get_setting("only_tls_enabled", False)))
                if not channels and not stored_cands:
                    run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("no_channels")))
                    return
                channels = self._sort_channels_by_priority(channels)

                only_tls = bool(self.get_setting("only_tls_enabled", False))
                whitelist = self._get_whitelist()
                winner = None

                def _pick_from_batch(cands, timeout_ms=2500, skip_added=True):
                    if not cands:
                        return None
                    if not whitelist and dex.loaded:
                        w_str = dex.call("pyBatchCheckFirstAlive", json.dumps(cands), timeout_ms, skip_added)
                        if w_str:
                            try:
                                parsed_w = json.loads(str(w_str))
                                if parsed_w:
                                    return parsed_w
                            except Exception:
                                pass
                        return None
                    batch_alive = _batch_check_candidates(cands, timeout_ms=timeout_ms)
                    if not batch_alive:
                        return None
                    if skip_added and dex.loaded:
                        batch_alive = [p for p in batch_alive if not _call_dex("pyIsProxyAdded", p.get("link") or p.get("url", ""))]
                    if not batch_alive:
                        return None
                    if whitelist:
                        _enrich_proxies_with_country(batch_alive)
                        wl_matched = [p for p in batch_alive if p.get("country_code", "").upper() in whitelist]
                        if wl_matched:
                            return wl_matched[0]
                        unknowns = [p for p in batch_alive if not p.get("country_code")]
                        if len(unknowns) == len(batch_alive):
                            return unknowns[0]
                        return None
                    return batch_alive[0]

                def _check_stored_reserve():
                    if not stored_cands:
                        return None
                    for i in range(0, min(len(stored_cands), 160), 40):
                        w = _pick_from_batch(stored_cands[i:i + 40], timeout_ms=2500, skip_added=True)
                        if w:
                            return w
                    cur_key = self._get_current_active_proxy_key()
                    stored_no_cur = [
                        c for c in stored_cands
                        if self._get_proxy_key(c) != cur_key and not self._is_proxy_in_cooldown(c)
                    ]
                    for i in range(0, min(len(stored_no_cur), 160), 40):
                        w = _pick_from_batch(stored_no_cur[i:i + 40], timeout_ms=2500, skip_added=False)
                        if w:
                            return w
                    return None

                # When TG has NO connection, check stored plugin offline reserve FIRST (no waiting on dead RPCs)
                if not is_tg_online:
                    winner = _check_stored_reserve()

                # Only fetch TG RPC channels if TG actually has connection; URL sources work anytime
                fetch_channels = []
                for ch in channels:
                    ch_name = ch.get("chat", "") if isinstance(ch, dict) else str(ch)
                    is_url = (isinstance(ch, dict) and ch.get("type") == "url") or str(ch_name).lower().startswith(("http://", "https://"))
                    if is_tg_online or is_url:
                        fetch_channels.append(ch)

                # Pass 1: parallel fetch latest 30 msgs from all reachable channels (~1s total),
                # then test prioritized MTProto/SOCKS5 candidates first so WebProxy never blocks fast channels
                seen_checked = set()
                fallback_pool = []
                if not winner and fetch_channels:
                    per_ch_results = []
                    with ThreadPoolExecutor(max_workers=min(6, max(1, len(fetch_channels)))) as pool:
                        fut_map = {
                            pool.submit(self._quick_fetch_channel_candidates, ch, 30, 1, only_tls): ch
                            for ch in fetch_channels
                        }
                        for fut in as_completed(fut_map):
                            ch_item = fut_map[fut]
                            try:
                                cands = fut.result() or []
                            except Exception:
                                cands = []
                            cands = self._filter_candidates_dead_and_host(cands, apply_host_limit=False)
                            fresh = []
                            for c in cands:
                                ck = (c.get("type", ""), str(c.get("server", "")).lower(), int(c.get("port") or 0), c.get("secret", ""))
                                if ck not in seen_checked:
                                    seen_checked.add(ck)
                                    fresh.append(c)
                            if fresh:
                                per_ch_results.append((ch_item, fresh))
                            else:
                                self._record_channel_stat(ch_item, 0)

                    # Round-robin merge across channels so every source gets represented immediately
                    merged_p1 = []
                    rr_i = 0
                    while True:
                        added_rr = False
                        for _ch, ch_cands in per_ch_results:
                            if rr_i < len(ch_cands):
                                merged_p1.append(ch_cands[rr_i])
                                added_rr = True
                        if not added_rr:
                            break
                        rr_i += 1

                    if merged_p1:
                        if bool(self.get_setting("offline_harvest_enabled", True)):
                            self._update_offline_raw_pool(merged_p1)
                        merged_p1 = self._prioritize_candidates_smart(merged_p1)
                        p1_fast = [c for c in merged_p1 if str(c.get("type") or "").lower() != "webproxy"]
                        p1_web = [c for c in merged_p1 if str(c.get("type") or "").lower() == "webproxy"]
                        ordered_p1 = p1_fast + p1_web[:8]
                        fallback_pool.extend(merged_p1)
                        for i in range(0, len(ordered_p1), 40):
                            winner = _pick_from_batch(ordered_p1[i:i + 40], timeout_ms=2500, skip_added=True)
                            if winner:
                                win_src = str(winner.get("source") or "")
                                for ch_item, _ in per_ch_results:
                                    if str(ch_item.get("display", ch_item.get("chat", ""))) == win_src:
                                        self._record_channel_stat(ch_item, 1)
                                break

                # Pass 2: deeper parallel fallback (up to 3 batches x 50 msgs per channel)
                if not winner and fetch_channels:
                    deep_cands = []
                    with ThreadPoolExecutor(max_workers=min(5, max(1, len(fetch_channels)))) as pool:
                        fut_map = {
                            pool.submit(self._quick_fetch_channel_candidates, ch, 50, 3, only_tls): ch
                            for ch in fetch_channels
                        }
                        for fut in as_completed(fut_map):
                            try:
                                cands = fut.result() or []
                            except Exception:
                                cands = []
                            cands = self._filter_candidates_dead_and_host(cands, apply_host_limit=False)
                            for c in cands:
                                ck = (c.get("type", ""), str(c.get("server", "")).lower(), int(c.get("port") or 0), c.get("secret", ""))
                                if ck not in seen_checked:
                                    seen_checked.add(ck)
                                    deep_cands.append(c)
                    if deep_cands:
                        if bool(self.get_setting("offline_harvest_enabled", True)):
                            self._update_offline_raw_pool(deep_cands)
                        deep_cands = self._prioritize_candidates_smart(deep_cands)
                        fallback_pool.extend(deep_cands)
                        winner = _pick_from_batch(deep_cands[:120], timeout_ms=3000, skip_added=True)

                # When TG was online and live channels had no new proxy, try stored reserve as fallback
                if not winner and is_tg_online:
                    winner = _check_stored_reserve()

                # Pass 3: if all new proxies failed, allow connecting to an alive already-saved proxy (excluding current)
                if not winner and fallback_pool:
                    cur_key = self._get_current_active_proxy_key()
                    pool_no_cur = [
                        c for c in fallback_pool
                        if self._get_proxy_key(c) != cur_key and not self._is_proxy_in_cooldown(c)
                    ]
                    if pool_no_cur:
                        winner = _pick_from_batch(pool_no_cur[:60], timeout_ms=2500, skip_added=False)

                if not winner:
                    run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("quick_search_none_found")))
                    return

                best = winner
                self._record_proxy_stat(best, success=True)
                self._update_doomsday_cache([best])
                self._enforce_proxy_limit(to_add_count=1)

                link = best.get("link") or best.get("url", "")
                applied = _py_apply_proxy(link)
                if applied:
                    server = best.get("server", "")
                    port = best.get("port", "")
                    ping = best.get("ping", 0)
                    flag = best.get("flag") or best.get("country_flag", "")
                    label = f"{flag} {server}:{port}".strip()
                    run_on_ui_thread(
                        lambda: BulletinHelper.show_success(
                            L.g("quick_search_success", label, ping)
                        )
                    )
                    self._on_proxy_switched()
                else:
                    run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("auto_connect_failed")))
            except Exception as e:
                self.log(f"quick_search error: {e}")
                run_on_ui_thread(lambda: BulletinHelper.show_error(str(e)))
            finally:
                self._is_quick_searching = False

        threading.Thread(target=run, daemon=True, name="ProxyQuickSearch").start()

    def _auto_connect_worker(self):
        if not bool(self.get_setting("auto_switch_enabled", True)) or not bool(self.get_setting("auto_connect_on_enable", True)):
            return
        if self._is_auto_connecting:
            return
        self._is_auto_connecting = True
        try:
            if self._should_notify("notify_on_switch"):
                run_on_ui_thread(lambda: BulletinHelper.show_info(L.g("auto_finding_proxy")))

            try:
                from com.exteragram.messenger.proxy import ProxyController
                pc = ProxyController.getInstance()
                saved = pc.getProxyList()
                if saved and saved.size() > 0:
                    candidates = []
                    for pi in _iter_java_list(saved):
                        s = getattr(pi, "settings", None)
                        if s and s.isValid():
                            t_str = str(s.getType() or "").upper()
                            stype = "WebProxy" if "WEB" in t_str else ("MTProto" if "MTPROTO" in t_str else "SOCKS5")
                            candidates.append({
                                "type": stype,
                                "server": str(s.getAddress()),
                                "port": int(s.getPort()),
                                "secret": str(s.getSecret() or ""),
                                "url": str(s.getLink() or ""),
                                "link": str(s.getLink() or ""),
                            })
                    if candidates:
                        avail = [c for c in candidates if not self._is_proxy_in_cooldown(c)]
                        if not avail:
                            avail = candidates
                        alive = _batch_check_candidates(avail, timeout_ms=2500)
                        if alive:
                            for c in alive:
                                self._record_proxy_stat(c, success=True)
                            alive_set = {self._get_proxy_key(c) for c in alive}
                            for c in avail:
                                if self._get_proxy_key(c) not in alive_set:
                                    self._record_proxy_stat(c, success=False)

                            smart_enabled = bool(self.get_setting("smart_analysis_enabled", True))
                            strategy = int(self.get_setting("auto_switch_strategy", 0))
                            if strategy == 0:
                                if smart_enabled:
                                    alive.sort(key=lambda x: float(x.get("ping", 999999)) / max(0.1, self._calculate_smart_score(x)))
                                else:
                                    alive.sort(key=lambda x: x.get("ping", 999999))
                                best = alive[0]
                            elif strategy == 1:
                                import random
                                if smart_enabled and len(alive) > 1:
                                    weights = [max(0.1, self._calculate_smart_score(x)) for x in alive]
                                    best = random.choices(alive, weights=weights, k=1)[0]
                                else:
                                    best = random.choice(alive)
                            else:
                                if smart_enabled:
                                    best = max(alive, key=lambda x: self._calculate_smart_score(x))
                                else:
                                    best = alive[0]

                            cur_p = self._get_current_active_proxy_key()
                            if cur_p:
                                self._add_proxy_cooldown(cur_p)

                            if _py_apply_proxy(best["url"]):
                                if self._should_notify("notify_on_switch"):
                                    run_on_ui_thread(
                                        lambda: BulletinHelper.show_success(
                                            L.g("auto_connected_saved", best["server"], best["port"], best["ping"])
                                        )
                                    )
                                self._on_proxy_switched()
                                return
            except Exception as e:
                self.log(f"auto_connect saved check error: {e}")

            stored_cands = self._get_offline_stored_candidates(only_tls=bool(self.get_setting("only_tls_enabled", False)))
            if stored_cands:
                for i in range(0, min(len(stored_cands), 120), 60):
                    alive = _batch_check_candidates(stored_cands[i:i + 60], timeout_ms=2500)
                    if alive:
                        alive.sort(key=lambda x: x.get("ping", 999999))
                        best = alive[0]
                        if _py_apply_proxy(best.get("link") or best.get("url", "")):
                            if self._should_notify("notify_on_switch"):
                                run_on_ui_thread(
                                    lambda: BulletinHelper.show_success(
                                        L.g("auto_connected_saved", best["server"], best["port"], best["ping"])
                                    )
                                )
                            self._on_proxy_switched()
                            return

            channels = self._get_channel_tokens()
            if not channels:
                if self._should_notify("notify_on_switch"):
                    run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("auto_connect_failed")))
                return

            alive = self._perform_scan(channels, depth_days=1, max_batches=4)
            if alive:
                alive.sort(key=lambda x: x.get("ping", 999999))
                best = alive[0]
                if _py_apply_proxy(best["url"]):
                    if self._should_notify("notify_on_switch"):
                        run_on_ui_thread(
                            lambda: BulletinHelper.show_success(
                                L.g("auto_connected_found", best["server"], best["port"], best["ping"])
                            )
                        )
                    self._on_proxy_switched()
                    return

            if self._should_notify("notify_on_switch"):
                run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("auto_connect_failed")))
        finally:
            self._is_auto_connecting = False

    def _get_current_telegram_proxies(self):
        if dex.loaded:
            try:
                res_str = dex.call("pyExportProxies")
                if res_str:
                    return json.loads(str(res_str))
            except Exception as e:
                self.log(f"dex pyExportProxies error: {e}")

        try:
            from com.exteragram.messenger.proxy import ProxyController
            pc = ProxyController.getInstance()
            list_obj = pc.getProxyList()
            if not list_obj or list_obj.size() == 0:
                return []
            res = []
            for pi in _iter_java_list(list_obj):
                if pi is None:
                    continue
                s = getattr(pi, "settings", None)
                if s is None:
                    continue
                stype = "MTProto" if s.getType() and "MTPROTO" in str(s.getType()).upper() else "SOCKS5"
                link = str(s.getLink() or "")
                if not link:
                    srv = str(s.getAddress() or "")
                    prt = int(s.getPort())
                    sec = str(s.getSecret() or "")
                    if stype == "MTProto":
                        link = f"tg://proxy?server={srv}&port={prt}&secret={sec}"
                    else:
                        link = f"tg://socks?server={srv}&port={prt}"
                res.append({
                    "type": stype,
                    "server": str(s.getAddress() or ""),
                    "port": int(s.getPort()),
                    "secret": str(s.getSecret() or ""),
                    "link": link,
                })
            return res
        except Exception as e:
            self.log(f"get_current_telegram_proxies error: {e}")
            return []

    def _on_export_click(self, *args):
        proxies = self._get_current_telegram_proxies()
        if not proxies:
            BulletinHelper.show_error(L.g("no_tg_proxies"))
            return

        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if act is None:
            links = [p["link"] for p in proxies if p.get("link")]
            AndroidUtilities.addToClipboard("\n".join(links))
            BulletinHelper.show_success(L.g("export_copied", len(links)))
            return

        builder = AlertDialogBuilder(act)
        builder.set_title(L.g("export_title"))
        builder.set_message(L.g("export_dialog_msg", len(proxies)))

        items = [
            L.g("export_opt_copy"),
            L.g("export_opt_txt"),
            L.g("export_opt_saved"),
            L.g("export_opt_share"),
        ]

        def on_select(d, which):
            d.dismiss()
            if which == 0:
                links = [p["link"] for p in proxies if p.get("link")]
                AndroidUtilities.addToClipboard("\n".join(links))
                BulletinHelper.show_success(L.g("export_copied", len(links)))
            elif which == 1:
                self._export_to_txt_file(proxies)
            elif which == 2:
                self._export_to_saved_messages(proxies)
            elif which == 3:
                self._export_share_intent(proxies, act)

        builder.set_items(items, on_select)
        builder.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        builder.show()

    def _export_to_txt_file(self, proxies):
        try:
            links = [p["link"] for p in proxies if p.get("link")]
            if not links:
                BulletinHelper.show_error(L.g("no_tg_proxies"))
                return

            ts = int(time.time())
            date_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))
            lines = [
                f"# Proxy Manager Export",
                f"# Date: {date_str}",
                f"# Proxies count: {len(links)}",
                "",
            ]
            for p in proxies:
                stype = p.get("type", "Proxy")
                server = p.get("server", "")
                port = p.get("port", "")
                link = p.get("link", "")
                lines.append(f"# {stype} • {server}:{port}")
                lines.append(link)
                lines.append("")

            file_data = "\n".join(lines)
            file_name = f"proxies_{ts}.txt"

            saved_path = None
            try:
                from android.os import Environment
                pub_downloads = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
                if pub_downloads and pub_downloads.exists():
                    p = os.path.join(str(pub_downloads.getAbsolutePath()), file_name)
                    with open(p, "w", encoding="utf-8") as f:
                        f.write(file_data)
                    saved_path = p
            except Exception:
                saved_path = None

            if not saved_path:
                ctx = ApplicationLoader.applicationContext
                ext_dir = ctx.getExternalFilesDir(None)
                target_dir = str(ext_dir.getAbsolutePath()) if ext_dir else str(ctx.getCacheDir().getAbsolutePath())
                p = os.path.join(target_dir, file_name)
                with open(p, "w", encoding="utf-8") as f:
                    f.write(file_data)
                saved_path = p

            run_on_ui_thread(
                lambda: BulletinHelper.show_success(L.g("file_saved_success", file_name))
            )
        except Exception as e:
            self.log(f"export_to_txt_file error: {e}")
            run_on_ui_thread(lambda: BulletinHelper.show_error(str(e)))

    def _export_to_saved_messages(self, proxies):
        try:
            links = [p["link"] for p in proxies if p.get("link")]
            if not links:
                BulletinHelper.show_error(L.g("no_tg_proxies"))
                return

            ts = int(time.time())
            file_name = f"proxies_{ts}.txt"
            ctx = ApplicationLoader.applicationContext
            cache_dir = ctx.getCacheDir().getAbsolutePath()
            fpath = os.path.join(str(cache_dir), file_name)

            date_str = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))
            lines = [
                f"# Proxy Manager Export",
                f"# Date: {date_str}",
                f"# Proxies count: {len(links)}",
                "",
            ]
            for p in proxies:
                lines.append(p.get("link", ""))
            with open(fpath, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))

            my_id = int(UserConfig.getInstance(int(UserConfig.selectedAccount)).getClientUserId())
            send_document(my_id, fpath, caption=L.g("export_caption", len(links)))
            run_on_ui_thread(lambda: BulletinHelper.show_success(L.g("saved_msgs_success")))
        except Exception as e:
            self.log(f"export_to_saved_messages error: {e}")
            run_on_ui_thread(lambda: BulletinHelper.show_error(str(e)))

    def _export_share_intent(self, proxies, act):
        links = [p["link"] for p in proxies if p.get("link")]
        links_text = "\n".join(links)
        try:
            from android.content import Intent
            intent = Intent(Intent.ACTION_SEND)
            intent.setType("text/plain")
            intent.putExtra(Intent.EXTRA_TEXT, links_text)
            chooser = Intent.createChooser(intent, L.g("export_title"))
            act.startActivity(chooser)
        except Exception as e:
            self.log(f"Share intent error: {e}")
            AndroidUtilities.addToClipboard(links_text)
            BulletinHelper.show_success(L.g("export_copied", len(proxies)))

    def _on_clean_click(self, *args):
        proxies = self._get_current_telegram_proxies()
        if not proxies:
            BulletinHelper.show_error(L.g("no_tg_proxies"))
            return

        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if act is None:
            return

        builder = AlertDialogBuilder(act)
        builder.set_title(L.g("clean_dialog_title"))

        items = [
            L.g("clean_opt_remove_dead"),
            L.g("clean_opt_keep_top"),
            L.g("clean_opt_delete_all"),
        ]

        def on_select(d, which):
            d.dismiss()
            if which == 0:
                self._start_remove_dead_proxies()
            elif which == 1:
                self._show_keep_top_dialog(act)
            elif which == 2:
                self._confirm_delete_all_proxies(len(proxies), act)

        builder.set_items(items, on_select)
        builder.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        builder.show()

    def _start_remove_dead_proxies(self):
        BulletinHelper.show_info(L.g("clean_checking"))

        plugin = self

        def worker():
            try:
                if dex.loaded:
                    res_str = dex.call("pyRemoveDeadProxies", 3500, False, "[]")
                    if res_str:
                        data = json.loads(str(res_str))
                        d_val = int(data.get("deleted", 0))
                        kept = int(data.get("kept", 0))
                        if d_val > 0 and bool(plugin.get_setting("auto_sort_by_ping", True)):
                            plugin._sort_tg_proxies_by_ping(silent=True)
                        run_on_ui_thread(
                            lambda: BulletinHelper.show_success(L.g("clean_removed_dead_result", d_val, kept))
                        )
                        return

                import socket as _sock
                from concurrent.futures import ThreadPoolExecutor, as_completed
                from com.exteragram.messenger.proxy import ProxyController
                from org.telegram.messenger import NotificationCenter

                pc = ProxyController.getInstance()
                plist = pc.getProxyList()
                if plist is None or plist.size() == 0:
                    run_on_ui_thread(lambda: BulletinHelper.show_success(L.g("clean_removed_dead_result", 0, 0)))
                    return

                cur = pc.getCurrentProxy()
                snapshot = list(_iter_java_list(plist))

                def _check_pi(pi):
                    if pi is None:
                        return False
                    if pi == cur:
                        return True
                    s = getattr(pi, "settings", None)
                    if s is None or not s.isValid():
                        return False
                    srv = str(s.getAddress() or "").strip()
                    if "/" in srv:
                        srv = srv.split("/", 1)[0]
                    prt = int(s.getPort() or 443)
                    if prt <= 0:
                        prt = 443
                    if not srv:
                        return False

                    stype = str(s.getType() or "").upper()
                    try:
                        sock = _sock.create_connection((srv, prt), timeout=2.5)
                        try:
                            sock.settimeout(2.5)
                            if "SOCKS" in stype:
                                sock.sendall(b"\x05\x02\x00\x02")
                                resp = sock.recv(2)
                                if len(resp) < 2 or resp[0] != 5 or resp[1] == 0xFF:
                                    return False
                        finally:
                            try:
                                sock.close()
                            except Exception:
                                pass
                    except Exception:
                        return False
                    return True

                results_map = {}
                workers = min(16, max(1, len(snapshot)))
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    fut_map = {pool.submit(_check_pi, pi): idx for idx, pi in enumerate(snapshot)}
                    for fut in as_completed(fut_map):
                        idx = fut_map[fut]
                        try:
                            results_map[idx] = bool(fut.result())
                        except Exception:
                            results_map[idx] = False

                to_delete = []
                kept = 0
                for idx, pi in enumerate(snapshot):
                    is_alive = results_map.get(idx, False)
                    s = getattr(pi, "settings", None) if pi is not None else None
                    key = f"{str(s.getAddress() or '').lower()}:{int(s.getPort())}" if s is not None else ""
                    if is_alive:
                        kept += 1
                        if key:
                            plugin._record_proxy_strike(key, True)
                    else:
                        to_delete.append((pi, key))

                deleted_cnt = [0]
                if to_delete:
                    done_ev = threading.Event()

                    def _do_del():
                        try:
                            for pi, key in to_delete:
                                try:
                                    pc.deleteProxy(pi)
                                    deleted_cnt[0] += 1
                                    if key:
                                        plugin._record_proxy_strike(key, False)
                                except Exception:
                                    pass
                            pc.saveProxyList()
                            try:
                                NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.proxySettingsChanged)
                            except Exception:
                                pass
                        finally:
                            done_ev.set()

                    run_on_ui_thread(_do_del)
                    done_ev.wait(timeout=10.0)

                if deleted_cnt[0] > 0 and bool(plugin.get_setting("auto_sort_by_ping", True)):
                    plugin._sort_tg_proxies_by_ping(silent=True)

                d_val = deleted_cnt[0]
                run_on_ui_thread(
                    lambda: BulletinHelper.show_success(L.g("clean_removed_dead_result", d_val, kept))
                )
            except Exception as e:
                err_s = str(e)
                self.log(f"Remove dead error: {err_s}")
                run_on_ui_thread(lambda msg=err_s: BulletinHelper.show_error(msg))

        threading.Thread(target=worker, daemon=True).start()

    def _show_keep_top_dialog(self, act):
        if act is None:
            return
        builder = AlertDialogBuilder(act)
        builder.set_title(L.g("clean_prompt_keep_count"))
        options = ["3", "5", "10", "15", "20"]

        def on_pick(d, which):
            d.dismiss()
            count = int(options[which])
            self._start_keep_top_proxies(count)

        builder.set_items(options, on_pick)
        builder.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        builder.show()

    def _start_keep_top_proxies(self, keep_count):
        try:
            from org.telegram.messenger import SharedConfig
            if not SharedConfig.isProxyEnabled():
                BulletinHelper.show_error(L.g("clean_proxy_disabled"))
                return
        except Exception:
            pass

        BulletinHelper.show_info(L.g("clean_checking"))

        def worker():
            try:
                kept = 0
                deleted = 0
                aborted = False
                if dex.loaded:
                    res_str = dex.call("pyKeepTopProxies", keep_count, 3500)
                    if res_str:
                        data = json.loads(str(res_str))
                        deleted = data.get("deleted", 0)
                        kept = data.get("kept", 0)
                        aborted = data.get("aborted", False)

                if aborted:
                    run_on_ui_thread(
                        lambda: BulletinHelper.show_error(L.g("clean_aborted"))
                    )
                else:
                    run_on_ui_thread(
                        lambda: BulletinHelper.show_success(
                            L.g("clean_kept_top_result", kept, deleted)
                        )
                    )
            except Exception as e:
                self.log(f"Keep top error: {e}")
                run_on_ui_thread(lambda: BulletinHelper.show_error(str(e)))

        threading.Thread(target=worker, daemon=True).start()

    def _confirm_delete_all_proxies(self, count, act):
        if act is None:
            return
        builder = AlertDialogBuilder(act)
        builder.set_title(L.g("clean_opt_delete_all"))

        working_count = 0
        try:
            from com.exteragram.messenger.proxy import ProxyController
            pc = ProxyController.getInstance()
            plist = pc.getProxyList()
            if plist:
                for pi in _iter_java_list(plist):
                    av = getattr(pi, "available", False)
                    avTime = getattr(pi, "availableCheckTime", 0)
                    if av and avTime > 0:
                        working_count += 1
        except Exception:
            pass

        if working_count > 0:
            msg = f"⚠️ Внимание! В Telegram сейчас есть {working_count} РАБОЧИХ прокси (всего {count}).\n\nВы действительно хотите удалить ВСЕ сохраненные прокси, включая рабочие?"
        else:
            msg = L.g("clean_confirm_delete_all", count)

        builder.set_message(msg)

        def on_confirm(d, w):
            d.dismiss()
            try:
                if dex.loaded:
                    dex.call("pyClearAllProxies")
                else:
                    from com.exteragram.messenger.proxy import ProxyController
                    from org.telegram.messenger import NotificationCenter, MessagesController, SharedConfig
                    from org.telegram.tgnet import ConnectionsManager
                    pc = ProxyController.getInstance()
                    plist = list(_iter_java_list(pc.getProxyList()))
                    for pi in plist:
                        try:
                            pc.deleteProxy(pi)
                        except Exception:
                            pass
                    pc.clearAll()
                    SharedConfig.currentProxy = None
                    try:
                        ed = MessagesController.getGlobalMainSettings().edit()
                        ed.putBoolean("proxy_enabled", False)
                        ed.apply()
                        ConnectionsManager.setProxySettings(False, None)
                    except Exception:
                        pass
                    pc.saveProxyList()
                    try:
                        NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.proxySettingsChanged)
                    except Exception:
                        pass
                BulletinHelper.show_success(L.g("clean_all_deleted"))
            except Exception as e:
                self.log(f"Clear all error: {e}")
                BulletinHelper.show_error(str(e))

        builder.set_positive_button(L.g("clean_opt_delete_all"), on_confirm)
        builder.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        builder.show()

    COMMON_COUNTRIES = [
        ("DE", "Германия"),
        ("NL", "Нидерланды"),
        ("FI", "Финляндия"),
        ("RU", "Россия"),
        ("US", "США"),
        ("GB", "Великобритания"),
        ("FR", "Франция"),
        ("SE", "Швеция"),
        ("CH", "Швейцария"),
        ("PL", "Польша"),
        ("TR", "Турция"),
        ("KZ", "Казахстан"),
        ("UA", "Украина"),
        ("BY", "Беларусь"),
        ("AE", "ОАЭ"),
        ("SG", "Сингапур"),
        ("JP", "Япония"),
        ("KR", "Южная Корея"),
        ("CA", "Канада"),
        ("AT", "Австрия"),
        ("CZ", "Чехия"),
        ("NO", "Норвегия"),
        ("RO", "Румыния"),
    ]

    def _get_whitelist(self):
        wl = self.get_setting("country_whitelist", [])
        if not isinstance(wl, list):
            return []
        return [str(c).upper().strip() for c in wl if str(c).strip()]

    def _get_whitelist_summary(self):
        wl = self._get_whitelist()
        if not wl:
            return L.g("country_whitelist_all")
        parts = []
        for code in wl[:4]:
            flag = _get_flag_emoji(code)
            name = _get_country_name_ru(code)
            parts.append(f"{flag} {name}" if flag else name)
        if len(wl) > 4:
            parts.append(f"(+{len(wl) - 4})")
        return ", ".join(parts)

    def _create_multi_choice_dialog(self, act, title, items, checked_states, on_save_cb, on_reset_cb=None, neutral_btn=None, subtitles=None):
        try:
            from android.widget import ScrollView, LinearLayout
            from org.telegram.ui.ActionBar import Theme
            from ui.alert import AlertDialogBuilder
            from org.telegram.messenger import AndroidUtilities

            scroll = ScrollView(act)
            scroll.setVerticalScrollBarEnabled(True)

            container = LinearLayout(act)
            container.setOrientation(LinearLayout.VERTICAL)
            container.setPadding(0, AndroidUtilities.dp(8), 0, AndroidUtilities.dp(8))

            cells = []
            has_tg_cells = True
            try:
                from org.telegram.ui.Cells import CheckBoxCell
            except Exception:
                has_tg_cells = False

            if has_tg_cells:
                for i, (label, is_checked) in enumerate(zip(items, checked_states)):
                    sub = subtitles[i] if (subtitles and i < len(subtitles)) else ""
                    need_divider = (i < len(items) - 1)
                    try:
                        cell = CheckBoxCell(act, 1)
                        cell.setText(str(label), str(sub) if sub else "", bool(is_checked), need_divider)
                        cell.setChecked(bool(is_checked), False)
                        cell.setBackground(Theme.getSelectorDrawable(False))
                        try:
                            if hasattr(cell, "getCheckBoxRound") and cell.getCheckBoxRound():
                                cell.getCheckBoxRound().setColor(
                                    Theme.key_switch2TrackChecked,
                                    Theme.key_radioBackground,
                                    Theme.key_checkboxCheck
                                )
                        except Exception:
                            pass
                    except Exception:
                        cell = CheckBoxCell(act, 1, 21, True, None)
                        cell.setText(str(label), str(sub) if sub else "", bool(is_checked), need_divider)
                        cell.setChecked(bool(is_checked), False)
                        cell.setBackground(Theme.getSelectorDrawable(False))

                    def make_toggle(target_cell):
                        return lambda: target_cell.setChecked(not target_cell.isChecked(), True)

                    _set_click_listener(cell, make_toggle(cell))
                    container.addView(cell)
                    cells.append(cell)
            else:
                # Fallback to M3 segmented tonal rows if CheckBoxCell is unavailable
                from android.widget import TextView, CheckBox
                from android.view import Gravity
                pal = _M3Palette.resolve(act)
                n_items = len(items)
                container.setPadding(AndroidUtilities.dp(14), AndroidUtilities.dp(8), AndroidUtilities.dp(14), AndroidUtilities.dp(8))
                for i, (label, is_checked) in enumerate(zip(items, checked_states)):
                    row = LinearLayout(act)
                    row.setOrientation(LinearLayout.HORIZONTAL)
                    row.setGravity(Gravity.CENTER_VERTICAL)
                    row.setPadding(AndroidUtilities.dp(16), AndroidUtilities.dp(11), AndroidUtilities.dp(14), AndroidUtilities.dp(11))
                    row.setClickable(True)
                    row.setFocusable(True)
                    top_r = 20 if i == 0 else 6
                    bot_r = 20 if i == n_items - 1 else 6
                    row.setBackground(_m3_ripple(pal.surfaceContainer, pal.rippleOnSurface, top_r, bot_r, 0))

                    cb = CheckBox(act)
                    cb.setChecked(bool(is_checked))
                    cb.setClickable(False)
                    cb.setFocusable(False)

                    tv = TextView(act)
                    tv.setText(label)
                    tv.setTextSize(15)
                    tv.setTextColor(pal.onSurface)
                    tv.setPadding(0, 0, AndroidUtilities.dp(10), 0)

                    lp_tv = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0)
                    tv.setLayoutParams(lp_tv)

                    row.addView(tv)
                    row.addView(cb)
                    cells.append(cb)

                    def make_toggle_cb(target_cb, target_row):
                        return lambda: (_m3_haptic(target_row), target_cb.setChecked(not target_cb.isChecked()))

                    _set_click_listener(row, make_toggle_cb(cb, row))
                    r_lp = LinearLayout.LayoutParams(-1, -2)
                    if i < n_items - 1:
                        r_lp.bottomMargin = AndroidUtilities.dp(2)
                    container.addView(row, r_lp)

            scroll.addView(container)

            builder = AlertDialogBuilder(act)
            builder.set_title(title)
            builder.set_view(scroll)

            def on_confirm(d, w):
                d.dismiss()
                final_states = [c.isChecked() for c in cells]
                on_save_cb(final_states)

            builder.set_positive_button(L.g("save"), on_confirm)
            if neutral_btn:
                n_label, n_cb = neutral_btn
                builder.set_neutral_button(n_label, lambda d, w: [d.dismiss(), n_cb()])
            elif on_reset_cb:
                builder.set_neutral_button(L.g("country_whitelist_reset"), lambda d, w: [d.dismiss(), on_reset_cb()])
            builder.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
            builder.show()
        except Exception as e:
            self.log(f"create_multi_choice_dialog error: {e}")

    def _show_whitelist_picker(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return

        cur_wl = set(self._get_whitelist())
        labels = []
        checked = []
        codes = []
        for code, name in self.COMMON_COUNTRIES:
            flag = _get_flag_emoji(code)
            label = f"{flag} {name} ({code})".strip() if flag else f"{name} ({code})"
            labels.append(label)
            checked.append(code in cur_wl)
            codes.append(code)

        plugin = self
        def on_save(final_states):
            selected = [codes[i] for i in range(len(final_states)) if final_states[i]]
            plugin.set_setting("country_whitelist", selected)
            try:
                from client_utils import get_last_fragment
                f = get_last_fragment()
                if f and hasattr(f, "rebuildUI"):
                    f.rebuildUI()
            except Exception:
                pass
            run_on_ui_thread(lambda: BulletinHelper.show_info(f"{L.g('country_whitelist_title')}: {plugin._get_whitelist_summary()}"))

        def on_reset():
            plugin.set_setting("country_whitelist", [])
            try:
                from client_utils import get_last_fragment
                f = get_last_fragment()
                if f and hasattr(f, "rebuildUI"):
                    f.rebuildUI()
            except Exception:
                pass
            run_on_ui_thread(lambda: BulletinHelper.show_info(L.g("country_whitelist_all")))

        self._create_multi_choice_dialog(
            act=act,
            title=L.g("country_whitelist_dialog_title"),
            items=labels,
            checked_states=checked,
            on_save_cb=on_save,
            on_reset_cb=on_reset,
        )

    def _get_auto_add_triggers_summary(self):
        parts = []
        if self.get_setting("auto_add_after_scan", False):
            parts.append("После скана")
        if self.get_setting("auto_add_on_startup", False):
            parts.append("При запуске")
        if self.get_setting("auto_add_on_switch", False):
            parts.append("При смене")
        if self.get_setting("auto_add_periodic_enabled", False):
            inv = self._format_interval(self.get_setting("auto_add_interval_minutes", 360))
            parts.append(f"По расписанию ({inv})")
        return ", ".join(parts) if parts else "Не настроено (выключено)"

    def _show_triggers_with_interval_dialog(self, act, title, keys, labels, interval_key, interval_title):
        try:
            from android.widget import ScrollView, LinearLayout
            from org.telegram.ui.ActionBar import Theme
            from ui.alert import AlertDialogBuilder
            from org.telegram.messenger import AndroidUtilities
            from org.telegram.ui.Cells import CheckBoxCell, TextSettingsCell

            scroll = ScrollView(act)
            scroll.setVerticalScrollBarEnabled(True)

            container = LinearLayout(act)
            container.setOrientation(LinearLayout.VERTICAL)
            container.setPadding(0, AndroidUtilities.dp(8), 0, AndroidUtilities.dp(8))

            checked = [bool(self.get_setting(k, False)) for k in keys]
            cur_interval = [int(self.get_setting(interval_key, 360))]
            cells = []
            interval_cell_holder = [None]

            def update_interval_cell():
                ic = interval_cell_holder[0]
                if ic is None:
                    return
                inv_str = self._format_interval(cur_interval[0])
                try:
                    ic.setTextAndValue("Интервал расписания", inv_str, False)
                    ic.setAlpha(1.0 if checked[3] else 0.45)
                except Exception:
                    pass

            for i, label in enumerate(labels):
                try:
                    cell = CheckBoxCell(act, 1)
                    cell.setText(str(label), "", bool(checked[i]), True)
                    cell.setChecked(bool(checked[i]), False)
                    cell.setBackground(Theme.getSelectorDrawable(False))
                    try:
                        if hasattr(cell, "getCheckBoxRound") and cell.getCheckBoxRound():
                            cell.getCheckBoxRound().setColor(
                                Theme.key_switch2TrackChecked,
                                Theme.key_radioBackground,
                                Theme.key_checkboxCheck,
                            )
                    except Exception:
                        pass
                except Exception:
                    cell = CheckBoxCell(act, 1, 21, True, None)
                    cell.setText(str(label), "", bool(checked[i]), True)
                    cell.setChecked(bool(checked[i]), False)
                    cell.setBackground(Theme.getSelectorDrawable(False))

                def make_toggle(idx, target_cell):
                    def on_click():
                        new_val = not target_cell.isChecked()
                        target_cell.setChecked(new_val, True)
                        checked[idx] = new_val
                        if idx == 3:
                            update_interval_cell()
                    return on_click

                _set_click_listener(cell, make_toggle(i, cell))
                container.addView(cell)
                cells.append(cell)

            # Native Telegram TextSettingsCell for picking schedule interval directly
            ic = TextSettingsCell(act)
            ic.setBackground(Theme.getSelectorDrawable(False))
            interval_cell_holder[0] = ic
            update_interval_cell()

            plugin = self
            def on_interval_click():
                b_int = AlertDialogBuilder(act)
                b_int.set_title(interval_title)
                opts = [c[1] for c in plugin.INTERVAL_CHOICES]
                def on_pick(d2, which2):
                    d2.dismiss()
                    if 0 <= which2 < len(plugin.INTERVAL_CHOICES):
                        cur_interval[0] = plugin.INTERVAL_CHOICES[which2][0]
                        if not checked[3]:
                            checked[3] = True
                            try:
                                cells[3].setChecked(True, True)
                            except Exception:
                                pass
                        update_interval_cell()
                b_int.set_items(opts, on_pick)
                b_int.set_negative_button(L.g("cancel"), lambda d2, w2: d2.dismiss())
                b_int.show()

            _set_click_listener(ic, on_interval_click)
            container.addView(ic)

            scroll.addView(container)

            b = AlertDialogBuilder(act)
            b.set_title(title)
            b.set_view(scroll)

            def on_save(d, w):
                d.dismiss()
                for i, k in enumerate(keys):
                    plugin.set_setting(k, bool(checked[i]))
                plugin.set_setting(interval_key, int(cur_interval[0]))
                plugin._rebuild_settings_ui()

            b.set_positive_button(L.g("save"), on_save)
            b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
            b.show()
        except Exception as e:
            self.log(f"triggers dialog error: {e}")

    def _show_auto_add_triggers_picker(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        keys = ["auto_add_after_scan", "auto_add_on_startup", "auto_add_on_switch", "auto_add_periodic_enabled"]
        labels = [
            L.g("trigger_after_scan"),
            L.g("trigger_on_startup"),
            L.g("trigger_on_switch"),
            L.g("trigger_periodic"),
        ]
        self._show_triggers_with_interval_dialog(
            act, L.g("triggers_title"), keys, labels,
            "auto_add_interval_minutes", L.g("auto_add_interval_title"),
        )

    def _get_auto_clean_triggers_summary(self):
        parts = []
        if self.get_setting("auto_clean_after_scan", False):
            parts.append("После скана")
        if self.get_setting("auto_clean_on_startup", False):
            parts.append("При запуске")
        if self.get_setting("auto_clean_on_switch", False):
            parts.append("При смене")
        if self.get_setting("auto_clean_periodic_enabled", False):
            inv = self._format_interval(self.get_setting("auto_clean_interval_minutes", 360))
            parts.append(f"По расписанию ({inv})")
        return ", ".join(parts) if parts else "Не настроено (выключено)"

    def _show_auto_clean_triggers_picker(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        keys = ["auto_clean_after_scan", "auto_clean_on_startup", "auto_clean_on_switch", "auto_clean_periodic_enabled"]
        labels = [
            L.g("trigger_after_scan"),
            L.g("trigger_on_startup"),
            L.g("trigger_on_switch"),
            L.g("trigger_periodic"),
        ]
        self._show_triggers_with_interval_dialog(
            act, L.g("triggers_title"), keys, labels,
            "auto_clean_interval_minutes", L.g("auto_clean_interval_title"),
        )

    def _get_notification_mode_label(self):
        cur_mode = int(self.get_setting("notification_mode", 1))
        if cur_mode == 0:
            return L.g("notification_mode_all")
        elif cur_mode == 2:
            return L.g("notification_mode_silent")
        else:
            return L.g("notification_mode_important")

    def _show_notification_mode_picker(self, *args):
        from client_utils import get_last_fragment
        frag = get_last_fragment()
        act = frag.getParentActivity() if frag else None
        if not act:
            return

        opts = [
            L.g("notification_mode_important"),
            L.g("notification_mode_all"),
            L.g("notification_mode_silent"),
        ]
        mode_vals = [1, 0, 2]

        builder = AlertDialogBuilder(act)
        builder.set_title(L.g("notification_mode_title"))

        plugin = self
        def on_pick(d, which):
            d.dismiss()
            if 0 <= which < len(mode_vals):
                plugin.set_setting("notification_mode", mode_vals[which])
                try:
                    if frag and hasattr(frag, "rebuildUI"):
                        frag.rebuildUI()
                except Exception:
                    pass
                run_on_ui_thread(lambda: BulletinHelper.show_info(f"{L.g('notification_mode_title')}: {opts[which]}"))

        builder.set_items(opts, on_pick)
        builder.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        builder.show()

    def _show_add_proxies_options(self, alive, card_updaters=None):
        if not alive:
            return
        act, _ = _get_context_and_fragment()
        if not act:
            return

        options = [
            L.g("add_all_count", len(alive)),
            L.g("add_top_ping"),
            L.g("add_by_country"),
        ]

        types = sorted(list(set(p.get("type", "MTProto") for p in alive)))
        if len(types) > 1:
            for t in types:
                count_t = len([p for p in alive if p.get("type", "MTProto") == t])
                options.append(f"Только {t} ({count_t} шт.)")

        builder = AlertDialogBuilder(act)
        builder.set_title(L.g("add_options_title"))

        plugin = self
        def on_choice(d, which):
            d.dismiss()
            if which == 0:
                plugin._add_proxies_subset(alive, card_updaters)
            elif which == 1:
                plugin._show_add_by_ping_dialog(alive, card_updaters)
            elif which == 2:
                plugin._show_add_by_country_dialog(alive, card_updaters)
            else:
                chosen_opt = options[which]
                for t in types:
                    if f"Только {t}" in chosen_opt:
                        sub = [p for p in alive if p.get("type", "MTProto") == t]
                        plugin._add_proxies_subset(sub, card_updaters)
                        break

        builder.set_items(options, on_choice)
        builder.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        builder.show()

    def _show_add_by_ping_dialog(self, alive, card_updaters=None):
        act, _ = _get_context_and_fragment()
        if not act:
            return
        sorted_alive = sorted(alive, key=lambda x: x.get("ping", 99999))
        counts = [5, 10, 20, 30, 50]
        valid_counts = [c for c in counts if c < len(sorted_alive)]
        if not valid_counts:
            valid_counts = [min(len(sorted_alive), 10)]

        options = [L.g("fastest_count", c) for c in valid_counts]
        options.append(L.g("enter_custom_count"))

        builder = AlertDialogBuilder(act)
        builder.set_title(L.g("add_by_ping_title"))

        plugin = self
        def on_pick(d, which):
            d.dismiss()
            if which < len(valid_counts):
                count = valid_counts[which]
                sub = sorted_alive[:count]
                plugin._add_proxies_subset(sub, card_updaters)
            else:
                plugin._show_custom_ping_count_input(sorted_alive, card_updaters)

        builder.set_items(options, on_pick)
        builder.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        builder.show()

    def _show_custom_ping_count_input(self, sorted_alive, card_updaters=None):
        act, _ = _get_context_and_fragment()
        if not act:
            return
        try:
            from android.widget import EditText, LinearLayout
            from android.text import InputType

            pal = _M3Palette.resolve(act)
            et = EditText(act)
            et.setInputType(InputType.TYPE_CLASS_NUMBER)
            et.setHint(f"1 - {len(sorted_alive)}")
            _m3_style_input(et, pal)

            layout = LinearLayout(act)
            layout.setOrientation(LinearLayout.VERTICAL)
            layout.setPadding(AndroidUtilities.dp(24), AndroidUtilities.dp(12), AndroidUtilities.dp(24), AndroidUtilities.dp(12))
            layout.addView(et)

            builder = AlertDialogBuilder(act)
            builder.set_title(L.g("how_many_add"))
            builder.set_view(layout)

            plugin = self
            def on_ok(d, w):
                d.dismiss()
                try:
                    val = int(str(et.getText()).strip())
                    if val > 0:
                        sub = sorted_alive[:min(val, len(sorted_alive))]
                        plugin._add_proxies_subset(sub, card_updaters)
                except Exception:
                    pass

            builder.set_positive_button(L.g("btn_apply"), on_ok)
            builder.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
            builder.show()
        except Exception as e:
            self.log(f"custom ping input error: {e}")

    def _show_add_by_country_dialog(self, alive, card_updaters=None):
        act, _ = _get_context_and_fragment()
        if not act:
            act = _get_act()
        if not act:
            return

        country_map = {}
        for p in alive:
            c_name = p.get("country") or "Unknown"
            c_code = p.get("country_code", "")
            flag = p.get("flag", "")
            if not flag and c_code:
                flag = _get_flag_emoji(c_code)
            label = f"{flag} {c_name}".strip() if flag else c_name
            if label not in country_map:
                country_map[label] = []
            country_map[label].append(p)

        sorted_countries = sorted(country_map.keys(), key=lambda k: len(country_map[k]), reverse=True)
        items = [f"{c} ({len(country_map[c])} шт.)" for c in sorted_countries]
        checked = [False] * len(sorted_countries)

        plugin = self
        def on_save(final_states):
            selected = []
            for i, c in enumerate(sorted_countries):
                if final_states[i]:
                    selected.extend(country_map[c])
            if selected:
                plugin._add_proxies_subset(selected, card_updaters)
            else:
                run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("no_countries_selected")))

        self._create_multi_choice_dialog(
            act=act,
            title=L.g("select_countries_title"),
            items=items,
            checked_states=checked,
            on_save_cb=on_save,
        )

    def _add_proxies_subset(self, subset, card_updaters=None):
        if not subset:
            return
        links = [p.get("link") or p.get("url") for p in subset if (p.get("link") or p.get("url"))]
        if not links:
            return
        added = _call_dex("pyAddAllProxies", json.dumps(links))
        cnt = int(added) if added is not None else 0
        if cnt > 0:
            self._record_added_proxies(subset)
            self._enforce_proxy_limit()
            if card_updaters:
                subset_keys = {self._get_proxy_key(p) for p in subset}
                for item in card_updaters:
                    try:
                        if isinstance(item, tuple):
                            updater, card_key = item
                            if not card_key or card_key in subset_keys:
                                updater(True)
                        else:
                            item(True)
                    except Exception:
                        pass
        run_on_ui_thread(lambda: BulletinHelper.show_success(L.g("added_success", cnt)))

    def _show_results_bottom_sheet(self, alive, channels_count, candidates_count):
        act, frag = _get_context_and_fragment()
        if act is None:
            self._show_scan_results_dialog(channels_count, candidates_count, alive)
            return

        try:
            from org.telegram.ui.ActionBar import BottomSheet, Theme
            from org.telegram.messenger import R
            from org.telegram.messenger.browser import Browser
            from android.widget import ScrollView, LinearLayout, TextView, ImageView, Toast
            from android.view import Gravity, View
            from android.util import TypedValue
            from android.graphics.drawable import GradientDrawable
            from android.graphics import Color

            dp = AndroidUtilities.dp
            pal = _M3Palette.resolve(act)
            nav_bottom = _m3_nav_bottom()

            builder = BottomSheet.Builder(act)
            builder.setTitle(f"{L.g('scan_results_ui_title')} ({len(alive)})", True)

            scroll = ScrollView(act)
            scroll.setVerticalScrollBarEnabled(False)
            scroll.setClipToPadding(False)
            scroll.setBackgroundColor(pal.surface)

            try:
                class _ScrollTouch(dynamic_proxy(View.OnTouchListener)):
                    def onTouch(self, v, ev):
                        try:
                            if v.canScrollVertically(-1) or v.canScrollVertically(1):
                                v.getParent().requestDisallowInterceptTouchEvent(True)
                        except Exception:
                            pass
                        return False
                scroll.setOnTouchListener(_ScrollTouch())
            except Exception:
                pass

            container = LinearLayout(act)
            container.setOrientation(LinearLayout.VERTICAL)
            container.setClipToPadding(False)
            container.setBackgroundColor(pal.surface)
            container.setPadding(
                dp(16),
                dp(8),
                dp(16),
                dp(28) + nav_bottom,
            )

            sub_tv = TextView(act)
            dt_str = ""
            try:
                import datetime
                ts = int(self.get_setting("last_scan_time", 0) or 0)
                if ts > 0:
                    dt_str = datetime.datetime.fromtimestamp(ts).strftime("%d.%m.%Y %H:%M")
            except Exception:
                pass
            sub_text = f"{L.g('sorted_by_ping')} • {dt_str}" if dt_str else L.g("sorted_by_ping")
            sub_tv.setText(sub_text)
            sub_tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13)
            sub_tv.setTextColor(pal.onSurfaceVariant)
            sub_tv.setPadding(dp(2), 0, dp(2), dp(12))
            container.addView(sub_tv)

            actions_row = LinearLayout(act)
            actions_row.setOrientation(LinearLayout.HORIZONTAL)
            actions_row.setPadding(0, 0, 0, dp(14))

            card_updaters = []

            def create_button(text, bg_color, text_color, on_click_fn, ripple_color=None):
                tv = TextView(act)
                tv.setText(text)
                tv.setAllCaps(False)
                tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13)
                tv.setTypeface(AndroidUtilities.getTypeface(AndroidUtilities.TYPEFACE_ROBOTO_MEDIUM))
                tv.setTextColor(text_color)
                tv.setGravity(Gravity.CENTER)
                tv.setPadding(dp(14), dp(9), dp(14), dp(9))
                rc = ripple_color if ripple_color is not None else pal.rippleOnSurface
                tv.setBackground(_m3_ripple(bg_color, rc, 999, 999, 0))
                tv.setClickable(True)
                tv.setFocusable(True)

                def _wrapped(v):
                    _m3_haptic(v)
                    on_click_fn(tv)

                try:
                    tv.setOnClickListener(OnClickListener(_wrapped))
                except Exception:
                    try:
                        class _JavaClicker(dynamic_proxy(View.OnClickListener)):
                            def onClick(self, v):
                                _wrapped(v)
                        tv.setOnClickListener(_JavaClicker())
                    except Exception as ex:
                        log(f"Failed to set button click listener: {ex}")
                return tv

            def create_icon_button(icon_res, bg_color, icon_color, on_click_fn):
                iv = ImageView(act)
                iv.setImageResource(icon_res)
                iv.setColorFilter(icon_color)
                iv.setScaleType(ImageView.ScaleType.CENTER_INSIDE)
                iv.setPadding(dp(8), dp(8), dp(8), dp(8))
                iv.setBackground(_m3_ripple(bg_color, pal.rippleOnSurface, 999, 999, 0))
                iv.setClickable(True)
                iv.setFocusable(True)

                def _wrapped(v):
                    _m3_haptic(v)
                    on_click_fn(iv)

                try:
                    iv.setOnClickListener(OnClickListener(_wrapped))
                except Exception:
                    try:
                        class _JavaClicker(dynamic_proxy(View.OnClickListener)):
                            def onClick(self, v):
                                _wrapped(v)
                        iv.setOnClickListener(_JavaClicker())
                    except Exception:
                        pass
                return iv

            sheet_ref = [None]

            def _dismiss_sheet():
                try:
                    if sheet_ref[0] is not None:
                        sheet_ref[0].dismiss()
                except Exception:
                    pass

            def _open_link(link_url):
                if not link_url:
                    return
                _dismiss_sheet()
                try:
                    Browser.openUrl(act, link_url)
                except Exception:
                    _call_dex("pyOpenProxyInTelegram", act, link_url)

            def on_add_all_click(v):
                self._show_add_proxies_options(alive, card_updaters)

            btn_add_all = create_button(
                L.g("add_all_to_tg"),
                pal.primary,
                pal.onPrimary,
                on_add_all_click,
                pal.rippleOnPrimary,
            )
            actions_row.addView(btn_add_all)

            spacer = TextView(act)
            spacer.setPadding(dp(8), 0, 0, 0)
            actions_row.addView(spacer)

            btn_copy_all = create_button(
                L.g("copy_all_links"),
                pal.secondaryContainer,
                pal.onSecondaryContainer,
                lambda v: self._copy_all_links(alive),
                pal.rippleOnSurface,
            )
            actions_row.addView(btn_copy_all)
            container.addView(actions_row)

            def show_proxy_menu(anchor_v, p_data, st_dict, btn_updater):
                p_url = p_data.get("link") or p_data.get("url", "")
                p_key = self._get_proxy_key(p_data)
                m_link = p_data.get("msg_link", "")

                try:
                    from org.telegram.ui.Components import ItemOptions
                    opt = ItemOptions.makeOptions(container, anchor_v)

                    def do_conn():
                        _call_dex("pyOpenProxyInTelegram", act, p_url)
                    opt.add(L.g("btn_connect"), _make_runnable(do_conn))

                    def do_toggle_add():
                        if not st_dict.get("added"):
                            ok = _call_dex("pyAddProxy", p_url)
                            if ok:
                                st_dict["added"] = True
                                btn_updater(True)
                                BulletinHelper.show_info(L.g("proxy_added_toast"))
                        else:
                            ok = _call_dex("pyRemoveProxyByLink", p_url)
                            if not ok:
                                srv = p_data.get("server", "")
                                prt = p_data.get("port", "")
                                if srv:
                                    ok = _call_dex("pyRemoveProxyByLink", f"{srv}:{prt}" if prt else srv)
                            if ok:
                                st_dict["added"] = False
                                btn_updater(False)
                                BulletinHelper.show_info(L.g("proxy_removed_toast"))
                            else:
                                BulletinHelper.show_error("Не удалось удалить прокси")
                    add_label = L.g("btn_delete") if st_dict.get("added") else L.g("btn_add")
                    opt.add(add_label, _make_runnable(do_toggle_add))

                    def do_copy():
                        AndroidUtilities.addToClipboard(p_url)
                        BulletinHelper.show_info(L.g("copied_clipboard"))
                    opt.add(L.g("btn_copy"), _make_runnable(do_copy))

                    def do_share():
                        try:
                            from android.content import Intent
                            intent = Intent(Intent.ACTION_SEND)
                            intent.setType("text/plain")
                            intent.putExtra(Intent.EXTRA_TEXT, p_url)
                            act.startActivity(Intent.createChooser(intent, "Поделиться прокси"))
                        except Exception:
                            pass
                    opt.add("Поделиться", _make_runnable(do_share))

                    def do_cooldown():
                        if p_key:
                            self._add_proxy_cooldown(p_key, duration=600)
                            BulletinHelper.show_info("Прокси добавлен в кулдаун на 10 мин.")
                    opt.add("В черный список (10 мин)", _make_runnable(do_cooldown))

                    if m_link:
                        def do_post():
                            _open_link(m_link)
                        opt.add("Открыть пост в канале", _make_runnable(do_post))

                    opt.show()
                    return
                except Exception as e:
                    self.log(f"ItemOptions menu failed: {e}")

                # Fallback to AlertDialog
                b = AlertDialogBuilder(act)
                b.set_title(p_data.get("server", "Прокси"))
                m_items = [
                    L.g("btn_connect"),
                    L.g("btn_delete") if st_dict.get("added") else L.g("btn_add"),
                    L.g("btn_copy"),
                    "Поделиться",
                    "В черный список (10 мин)",
                ]
                if m_link:
                    m_items.append("Открыть пост в канале")

                def on_choice(d, which):
                    d.dismiss()
                    if which == 0:
                        _call_dex("pyOpenProxyInTelegram", act, p_url)
                    elif which == 1:
                        if not st_dict.get("added"):
                            ok = _call_dex("pyAddProxy", p_url)
                            if ok:
                                st_dict["added"] = True
                                btn_updater(True)
                                BulletinHelper.show_info(L.g("proxy_added_toast"))
                        else:
                            ok = _call_dex("pyRemoveProxyByLink", p_url)
                            if not ok:
                                srv = p_data.get("server", "")
                                prt = p_data.get("port", "")
                                if srv:
                                    ok = _call_dex("pyRemoveProxyByLink", f"{srv}:{prt}" if prt else srv)
                            if ok:
                                st_dict["added"] = False
                                btn_updater(False)
                                BulletinHelper.show_info(L.g("proxy_removed_toast"))
                            else:
                                BulletinHelper.show_error("Не удалось удалить прокси")
                    elif which == 2:
                        AndroidUtilities.addToClipboard(p_url)
                        BulletinHelper.show_info(L.g("copied_clipboard"))
                    elif which == 3:
                        try:
                            from android.content import Intent
                            intent = Intent(Intent.ACTION_SEND)
                            intent.setType("text/plain")
                            intent.putExtra(Intent.EXTRA_TEXT, p_url)
                            act.startActivity(Intent.createChooser(intent, "Поделиться прокси"))
                        except Exception:
                            pass
                    elif which == 4:
                        if p_key:
                            self._add_proxy_cooldown(p_key, duration=600)
                            BulletinHelper.show_info("Прокси добавлен в кулдаун на 10 мин.")
                    elif which == 5 and m_link:
                        _open_link(m_link)

                b.set_items(m_items, on_choice)
                b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
                b.show()

            def _build_proxy_card(p):
                p_type = p.get("type", "MTProto")
                server = p.get("server", "")
                port = p.get("port", "")
                ping = p.get("ping", 0)
                url = p.get("link") or p.get("url", "")
                flag = p.get("flag", "")
                country = p.get("country", "")
                country_code = p.get("country_code", "")
                source = p.get("source", "")

                card = LinearLayout(act)
                card.setOrientation(LinearLayout.VERTICAL)
                card.setPadding(dp(16), dp(14), dp(16), dp(14))
                card.setElevation(0.0)
                card.setBackground(_m3_ripple(pal.surfaceContainer, pal.rippleOnSurface, 22, 22, 0))

                top_row = LinearLayout(act)
                top_row.setOrientation(LinearLayout.HORIZONTAL)
                top_row.setGravity(Gravity.CENTER_VERTICAL)

                title_container = LinearLayout(act)
                title_container.setOrientation(LinearLayout.HORIZONTAL)
                title_container.setGravity(Gravity.CENTER_VERTICAL)

                c_text = f"{flag} {country}" if flag else (country or "Unknown")
                title_view = TextView(act)
                title_view.setText(c_text)
                title_view.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 15)
                title_view.setTypeface(AndroidUtilities.bold())
                title_view.setTextColor(pal.onSurface)
                title_container.addView(title_view)

                if country_code:
                    code_badge = TextView(act)
                    code_badge.setText(str(country_code))
                    code_badge.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10.5)
                    code_badge.setTypeface(AndroidUtilities.bold())
                    code_badge.setTextColor(pal.onSurfaceVariant)
                    code_badge.setBackground(_m3_shape(pal.surfaceContainerHigh, 999, 999, 0))
                    code_badge.setPadding(dp(7), dp(2), dp(7), dp(2))
                    lp_code = LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT)
                    lp_code.setMargins(dp(6), 0, 0, 0)
                    title_container.addView(code_badge, lp_code)

                proto_badge = TextView(act)
                proto_badge.setText(str(p_type).upper())
                proto_badge.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 10)
                proto_badge.setTypeface(AndroidUtilities.bold())
                p_type_lower = str(p_type).lower()
                if "socks" in p_type_lower:
                    proto_badge.setBackground(_m3_shape(pal.protoSocksBg, 999, 999, 0))
                    proto_badge.setTextColor(pal.protoSocksFg)
                elif "tls" in p_type_lower:
                    proto_badge.setBackground(_m3_shape(pal.protoTlsBg, 999, 999, 0))
                    proto_badge.setTextColor(pal.protoTlsFg)
                else:
                    proto_badge.setBackground(_m3_shape(pal.protoMtBg, 999, 999, 0))
                    proto_badge.setTextColor(pal.protoMtFg)
                proto_badge.setPadding(dp(8), dp(2), dp(8), dp(2))
                lp_proto = LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT)
                lp_proto.setMargins(dp(6), 0, 0, 0)
                title_container.addView(proto_badge, lp_proto)

                top_row.addView(title_container, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0))

                ping_view = TextView(act)
                if ping < 300:
                    ping_view.setText(f"{ping} ms")
                    ping_view.setBackground(_m3_shape(pal.pingFastBg, 999, 999, 0))
                    ping_view.setTextColor(pal.pingFastFg)
                elif ping < 700:
                    ping_view.setText(f"{ping} ms")
                    ping_view.setBackground(_m3_shape(pal.pingMidBg, 999, 999, 0))
                    ping_view.setTextColor(pal.pingMidFg)
                else:
                    ping_view.setText(f"{ping} ms")
                    ping_view.setBackground(_m3_shape(pal.pingSlowBg, 999, 999, 0))
                    ping_view.setTextColor(pal.pingSlowFg)
                ping_view.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11.5)
                ping_view.setTypeface(AndroidUtilities.bold())
                ping_view.setPadding(dp(9), dp(3), dp(9), dp(3))
                top_row.addView(ping_view)

                card.addView(top_row)

                host_view = TextView(act)
                host_view.setText(f"{server}:{port}")
                host_view.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13)
                host_view.setTextColor(pal.onSurfaceVariant)
                host_view.setPadding(0, dp(4), 0, 0)
                host_view.setClickable(True)

                def make_copy_host(hp):
                    def do_c(v):
                        _m3_haptic(v)
                        AndroidUtilities.addToClipboard(hp)
                        BulletinHelper.show_info(f"Скопировано: {hp}")
                    return do_c
                _set_click_listener(host_view, make_copy_host(f"{server}:{port}"))
                card.addView(host_view)

                msg_link = p.get("msg_link", "")
                if source:
                    src_view = TextView(act)
                    src_view.setText(L.g('source_channel', source))
                    src_view.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 12)
                    src_view.setTextColor(pal.primary)
                    src_view.setPadding(0, dp(2), 0, 0)
                    if msg_link:
                        src_view.setClickable(True)
                        try:
                            src_view.setOnClickListener(OnClickListener(lambda v, ml=msg_link: (_m3_haptic(v), _open_link(ml))))
                        except Exception:
                            pass
                    card.addView(src_view)

                btns_row = LinearLayout(act)
                btns_row.setOrientation(LinearLayout.HORIZONTAL)
                btns_row.setGravity(Gravity.CENTER_VERTICAL)
                btns_row.setPadding(0, dp(12), 0, 0)

                cur_url = url
                is_added = bool(_call_dex("pyIsProxyAdded", cur_url))
                btn_state = {"added": is_added}

                def update_card_btn(btn_view, added):
                    if added:
                        btn_view.setText(L.g("btn_delete"))
                        btn_view.setBackground(_m3_ripple(pal.errorBg, _m3_with_alpha(pal.errorFg, 0x26), 999, 999, 0))
                        btn_view.setTextColor(pal.errorFg)
                    else:
                        btn_view.setText(L.g("btn_add"))
                        btn_view.setBackground(_m3_ripple(pal.primaryContainer, pal.rippleOnContainer, 999, 999, 0))
                        btn_view.setTextColor(pal.onPrimaryContainer)

                def make_add_toggle_action(target_url, state_dict):
                    def do_toggle(btn_view):
                        norm_url = str(target_url or "").strip()
                        if norm_url.startswith("https://t.me/proxy?"):
                            norm_url = "tg://proxy?" + norm_url.split("?", 1)[1]
                        elif norm_url.startswith("https://t.me/socks?"):
                            norm_url = "tg://socks?" + norm_url.split("?", 1)[1]
                        if not state_dict["added"]:
                            ok = bool(_call_dex("pyAddProxy", norm_url))
                            if not ok:
                                try:
                                    from android.net import Uri
                                    from org.telegram.utils.proxy import ProxySettings
                                    from com.exteragram.messenger.proxy import ProxyController
                                    settings = ProxySettings.fromUri(Uri.parse(norm_url))
                                    if settings is not None and settings.isValid():
                                        pi_class = jclass("org.telegram.messenger.SharedConfig$ProxyInfo")
                                        proxy_info = pi_class(settings)
                                        pc = ProxyController.getInstance()
                                        pc.addProxy(proxy_info)
                                        pc.saveProxyList()
                                        try:
                                            NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.proxySettingsChanged)
                                        except Exception:
                                            pass
                                        ok = True
                                except Exception as ex:
                                    self.log(f"py_add_proxy fallback err: {ex}")
                            if ok:
                                state_dict["added"] = True
                                update_card_btn(btn_view, True)
                                BulletinHelper.show_info(L.g("proxy_added_toast"))
                            else:
                                BulletinHelper.show_error("Не удалось добавить прокси")
                        else:
                            ok = bool(_call_dex("pyRemoveProxyByLink", norm_url))
                            if not ok:
                                srv = p.get("server", "")
                                prt = p.get("port", "")
                                if srv:
                                    ok = bool(_call_dex("pyRemoveProxyByLink", f"{srv}:{prt}" if prt else srv))
                            if ok:
                                state_dict["added"] = False
                                update_card_btn(btn_view, False)
                                BulletinHelper.show_info(L.g("proxy_removed_toast"))
                            else:
                                BulletinHelper.show_error("Не удалось удалить прокси")
                    return do_toggle

                def make_connect_action(target_url):
                    def do_conn(btn_view):
                        norm_url = str(target_url or "").strip()
                        if norm_url.startswith("https://t.me/proxy?"):
                            norm_url = "tg://proxy?" + norm_url.split("?", 1)[1]
                        elif norm_url.startswith("https://t.me/socks?"):
                            norm_url = "tg://socks?" + norm_url.split("?", 1)[1]
                        _dismiss_sheet()
                        try:
                            Browser.openUrl(act, norm_url)
                        except Exception:
                            _call_dex("pyOpenProxyInTelegram", act, norm_url)
                    return do_conn

                def make_copy_action(target_url):
                    def do_copy(btn_view):
                        AndroidUtilities.addToClipboard(target_url)
                        BulletinHelper.show_info(L.g("copied_clipboard"))
                    return do_copy

                btn_add = create_button(
                    L.g("btn_add"),
                    pal.primaryContainer,
                    pal.onPrimaryContainer,
                    make_add_toggle_action(cur_url, btn_state),
                    pal.rippleOnContainer,
                )
                update_card_btn(btn_add, is_added)

                def make_updater(btn, st):
                    def fn(val):
                        st["added"] = val
                        update_card_btn(btn, val)
                    return fn
                card_updater_fn = make_updater(btn_add, btn_state)
                card_updaters.append((card_updater_fn, self._get_proxy_key(p)))

                btns_row.addView(btn_add)

                btn_conn = create_button(
                    L.g("btn_connect"),
                    pal.secondaryContainer,
                    pal.onSecondaryContainer,
                    make_connect_action(cur_url),
                    pal.rippleOnSurface,
                )
                p_conn = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                )
                p_conn.setMargins(dp(8), 0, 0, 0)
                btns_row.addView(btn_conn, p_conn)

                btn_copy = create_button(
                    L.g("btn_copy"),
                    pal.surfaceContainerHigh,
                    pal.onSurface,
                    make_copy_action(cur_url),
                    pal.rippleOnSurface,
                )
                p_copy = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                )
                p_copy.setMargins(dp(8), 0, 0, 0)
                btns_row.addView(btn_copy, p_copy)

                if msg_link:
                    try:
                        R_drawable = jclass("org.telegram.messenger.R$drawable")
                        icon_res = int(getattr(R_drawable, "msg_openin", getattr(R_drawable, "msg_channel")))
                        btn_post = create_icon_button(
                            icon_res,
                            pal.surfaceContainerHigh,
                            pal.primary,
                            lambda _v, ml=msg_link: _open_link(ml),
                        )
                        p_post = LinearLayout.LayoutParams(dp(36), dp(36))
                        p_post.setMargins(dp(8), 0, 0, 0)
                        btns_row.addView(btn_post, p_post)
                    except Exception:
                        pass

                card.addView(btns_row)

                card.setClickable(True)
                card.setLongClickable(True)
                try:
                    class _CardLongClick(dynamic_proxy(View.OnLongClickListener)):
                        def __init__(self, target_p, st, up_fn):
                            super().__init__()
                            self.target_p = target_p
                            self.st = st
                            self.up_fn = up_fn
                        def onLongClick(self, v):
                            show_proxy_menu(card, self.target_p, self.st, self.up_fn)
                            return True
                    card.setOnLongClickListener(_CardLongClick(p, btn_state, card_updater_fn))
                except Exception:
                    pass

                return card

            cards_container = LinearLayout(act)
            cards_container.setOrientation(LinearLayout.VERTICAL)
            container.addView(cards_container)

            PAGE_SIZE = 15
            rendered_count = [0]
            more_btn_row = [None]
            is_rendering = [False]

            def render_next_batch():
                if is_rendering[0]:
                    return
                is_rendering[0] = True
                try:
                    start = rendered_count[0]
                    end = min(start + PAGE_SIZE, len(alive))
                    if start >= end:
                        if more_btn_row[0] is not None:
                            try:
                                container.removeView(more_btn_row[0])
                            except Exception:
                                pass
                            more_btn_row[0] = None
                        return

                    for idx in range(start, end):
                        p = alive[idx]
                        card = _build_proxy_card(p)
                        card_params = LinearLayout.LayoutParams(
                            LinearLayout.LayoutParams.MATCH_PARENT,
                            LinearLayout.LayoutParams.WRAP_CONTENT,
                        )
                        card_params.setMargins(0, 0, 0, AndroidUtilities.dp(10))
                        cards_container.addView(card, card_params)

                    rendered_count[0] = end

                    remaining = len(alive) - rendered_count[0]
                    if remaining > 0:
                        btn_text = f"Показать ещё ({min(PAGE_SIZE, remaining)} из {remaining})"
                        if more_btn_row[0] is None:
                            btn_box = LinearLayout(act)
                            btn_box.setOrientation(LinearLayout.VERTICAL)
                            btn_box.setGravity(Gravity.CENTER)
                            btn_box.setPadding(0, AndroidUtilities.dp(6), 0, AndroidUtilities.dp(16))

                            btn_more = create_button(
                                btn_text,
                                pal.secondaryContainer,
                                pal.onSecondaryContainer,
                                lambda v: render_next_batch(),
                                pal.rippleOnSurface,
                            )
                            btn_box.addView(btn_more)
                            more_btn_row[0] = btn_box
                            container.addView(btn_box)
                        else:
                            try:
                                tv_more = more_btn_row[0].getChildAt(0)
                                if tv_more is not None:
                                    tv_more.setText(btn_text)
                            except Exception:
                                pass
                    else:
                        if more_btn_row[0] is not None:
                            try:
                                container.removeView(more_btn_row[0])
                            except Exception:
                                pass
                            more_btn_row[0] = None
                finally:
                    is_rendering[0] = False

            render_next_batch()

            try:
                class _ScrollListener(dynamic_proxy(NestedScrollView.OnScrollChangeListener)):
                    def onScrollChange(self, v, scrollX, scrollY, oldScrollX, oldScrollY):
                        if rendered_count[0] < len(alive):
                            child = v.getChildAt(0)
                            if child is not None:
                                diff = child.getBottom() - (v.getHeight() + scrollY)
                                if diff <= AndroidUtilities.dp(350):
                                    render_next_batch()
                scroll.setOnScrollChangeListener(_ScrollListener())
            except Exception:
                pass

            scroll.addView(container)
            builder.setCustomView(scroll)
            bottom_sheet = builder.create()
            sheet_ref[0] = bottom_sheet
            try:
                bottom_sheet.setCanDismissWithSwipe(False)
            except Exception:
                pass
            try:
                bottom_sheet.setAllowNestedScroll(True)
            except Exception:
                pass
            bottom_sheet.show()
        except Exception as e:
            self.log(f"show_results_bottom_sheet error: {e}")
            self._show_scan_results_dialog(channels_count, candidates_count, alive)

    def _show_scan_results_dialog(self, channels_count, candidates_count, alive):
        act, frag = _get_context_and_fragment()
        if act is None:
            BulletinHelper.show_success(L.g("results_title", len(alive)))
            return

        builder = AlertDialogBuilder(act)
        builder.set_title(L.g("scan_dialog_title"))

        fastest = alive[0]
        msg = L.g(
            "scan_dialog_msg",
            channels_count,
            candidates_count,
            len(alive),
            fastest.get("type", "MTProto"),
            fastest.get("server", ""),
            fastest.get("port", ""),
            fastest.get("ping", ""),
        )
        builder.set_message(msg)

        def on_add_all(d, w):
            d.dismiss()
            self._add_all_to_telegram(alive)

        def on_copy_all(d, w):
            d.dismiss()
            self._copy_all_links(alive)

        builder.set_positive_button(L.g("add_all_to_tg"), lambda d, w: [d.dismiss(), self._show_add_proxies_options(alive)])
        builder.set_neutral_button(L.g("copy_all_links"), on_copy_all)
        builder.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        builder.show()

    def _add_all_to_telegram(self, alive_list):
        links = [p.get("link") or p.get("url") for p in alive_list if (p.get("link") or p.get("url"))]
        if not links:
            return
        added = _call_dex("pyAddAllProxies", json.dumps(links))
        if added is None:
            added = 0
        if int(added) > 0:
            self._record_added_proxies(alive_list)
            self._enforce_proxy_limit()
        BulletinHelper.show_success(L.g("added_success", added))

    def _copy_all_links(self, alive_list):
        urls = [p.get("link") or p.get("url") for p in alive_list if (p.get("link") or p.get("url"))]
        if urls:
            AndroidUtilities.addToClipboard("\n".join(urls))
            BulletinHelper.show_info(L.g("copied_clipboard"))

    def _create_results_sub_fragment(self):
        items = []
        alive = self._last_results

        if not alive:
            items.append(
                Text(
                    text=L.g("no_proxies_found"),
                    icon="msg_info",
                )
            )
            return items

        items.append(
            Text(
                text=L.g("add_all_to_tg"),
                subtext=L.g("results_title", len(alive)),
                icon="msg_add",
                on_click=lambda *args: self._add_all_to_telegram(alive),
            )
        )

        items.append(
            Text(
                text=L.g("copy_all_links"),
                icon="msg_copy",
                on_click=lambda *args: self._copy_all_links(alive),
            )
        )

        items.append(
            Text(
                text=L.g("clear_results"),
                icon="msg_delete",
                red=True,
                on_click=lambda *args: self._clear_results(),
            )
        )

        items.append(Divider(text=L.g("sorted_by_ping")))
        items.append(Header(text=L.g("header_results")))

        for p in alive:
            p_type = p.get("type", "MTProto")
            server = p.get("server", "")
            port = p.get("port", "")
            ping = p.get("ping", 0)
            url = p.get("link") or p.get("url", "")
            flag = p.get("flag", "")
            country = p.get("country", "")
            source = p.get("source", "")

            title = f"{flag} {p_type} • {server}:{port}" if flag else f"{p_type} • {server}:{port}"
            sub_parts = [f"{ping} ms"]
            if country:
                sub_parts.append(country)
            if source:
                sub_parts.append(L.g("source_channel", source))
            sub = " | ".join(sub_parts)

            def make_click(cur_url, cur_title, cur_ping):
                def on_item_click(*args):
                    view = args[0] if args else None
                    self._show_proxy_action_dialog(cur_url, cur_title, cur_ping, view=view)

                return on_item_click

            items.append(
                Text(
                    text=title,
                    subtext=sub,
                    icon="msg_link2",
                    on_click=make_click(url, title, ping),
                )
            )

        return items

    def _clear_results(self):
        self._save_results([])
        BulletinHelper.show_info(L.g("results_cleared"))

    def _show_proxy_action_dialog(self, url, title, ping, view=None):
        act, frag = _get_context_and_fragment(view)
        if act is None:
            return

        b = AlertDialogBuilder(act)
        b.set_title(title)
        b.set_message(L.g("ping_ms", ping))

        def do_connect(d, w):
            d.dismiss()
            if _py_apply_proxy(url):
                BulletinHelper.show_success(L.g("connected_success"))

        def do_add(d, w):
            d.dismiss()
            if _py_add_proxy(url):
                BulletinHelper.show_success(L.g("one_added_success"))

        def do_copy(d, w):
            d.dismiss()
            AndroidUtilities.addToClipboard(url)
            BulletinHelper.show_info(L.g("copied_clipboard"))

        b.set_positive_button(L.g("connect"), do_connect)
        b.set_neutral_button(L.g("add_one"), do_add)
        b.set_negative_button(L.g("copy_one"), do_copy)
        b.show()

    def _on_manage_channels_click(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if act is None:
            return

        channels = self._get_channels_config()
        builder = AlertDialogBuilder(act)
        builder.set_title(L.g("channel_count_header", len(channels)))

        options = [
            L.g("add_channel_title"),
            L.g("pick_channels"),
            L.g("clear_channels"),
        ]
        for ch in channels:
            disp = ch.get("display", ch.get("chat", ""))
            ch_depth = _get_channel_depth_label(ch.get("flag", 1), self._get_depth_days())
            options.append(f"{disp} ({ch_depth})")

        def on_select(d, which):
            d.dismiss()
            if which == 0:
                self._show_add_channel_dialog(act)
            elif which == 1:
                self._open_channel_picker(act, frag)
            elif which == 2:
                self._clear_all_channels()
            else:
                ch_idx = which - 3
                if 0 <= ch_idx < len(channels):
                    target_ch = channels[ch_idx]
                    self._show_channel_actions_dialog(target_ch, act, frag)

        builder.set_items(options, on_select)
        builder.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        builder.show()

    def _show_channel_actions_dialog(self, ch_entry, act, frag):
        if act is None:
            return
        disp = ch_entry.get("display", ch_entry.get("chat", ""))
        cur_depth_label = _get_channel_depth_label(ch_entry.get("flag", 1), self._get_depth_days())

        b = AlertDialogBuilder(act)
        b.set_title(disp)
        options = [
            f"{L.g('channel_action_depth')}: {cur_depth_label}",
            L.g("channel_action_delete"),
        ]

        def on_pick(d, which):
            d.dismiss()
            if which == 0:
                self._show_channel_depth_dialog(ch_entry, act, frag)
            elif which == 1:
                self._confirm_remove_channel(ch_entry, act, frag)

        b.set_items(options, on_pick)
        b.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        b.show()

    def _show_channel_depth_dialog(self, ch_entry, act, frag):
        if act is None:
            return
        disp = ch_entry.get("display", ch_entry.get("chat", ""))
        cur_flag = ch_entry.get("flag", 1)
        cur_default_days = self._get_depth_days()

        def_sub = L.g("depth_1") if cur_default_days == 1 else (L.g("depth_3") if cur_default_days == 3 else L.g("depth_7"))
        opts = [
            (1, f"{L.g('depth_default')} ({def_sub})"),
            (0, L.g("depth_all")),
            (101, L.g("depth_1")),
            (103, L.g("depth_3")),
            (107, L.g("depth_7")),
        ]

        display_opts = []
        for fl, name in opts:
            if fl == cur_flag:
                display_opts.append(f"{name}  ✓")
            else:
                display_opts.append(name)

        b = AlertDialogBuilder(act)
        b.set_title(f"{L.g('channel_depth_title')}: {disp}")

        def on_select(d, which):
            d.dismiss()
            new_flag = opts[which][0]
            cur_cfg = self._get_channels_config()
            for c in cur_cfg:
                if c.get("chat") == ch_entry.get("chat") and c.get("topic_id") == ch_entry.get("topic_id"):
                    c["flag"] = new_flag
                    break
            self._set_channels_config(cur_cfg)
            try:
                from client_utils import get_last_fragment
                f = get_last_fragment()
                if f and hasattr(f, "rebuildUI"):
                    f.rebuildUI()
            except Exception:
                pass
            BulletinHelper.show_success(L.g("saved"))

        b.set_items(display_opts, on_select)
        b.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        b.show()

    def _show_add_channel_dialog(self, act):
        if act is None:
            return
        from android.widget import EditText as AndroidEditText, LinearLayout, ScrollView, TextView
        from org.telegram.ui.ActionBar import Theme

        scr = ScrollView(act)
        lay = LinearLayout(act)
        lay.setOrientation(LinearLayout.VERTICAL)
        lay.setPadding(AndroidUtilities.dp(22), AndroidUtilities.dp(12), AndroidUtilities.dp(22), AndroidUtilities.dp(12))
        scr.addView(lay)

        pal = _M3Palette.resolve(act)

        tv = TextView(act)
        tv.setText(L.g("add_channel_hint"))
        tv.setTextSize(14.0)
        tv.setPadding(0, 0, 0, AndroidUtilities.dp(10))
        try:
            tv.setTextColor(pal.onSurfaceVariant)
        except Exception:
            pass
        lay.addView(tv)

        field = AndroidEditText(act)
        field.setHint("@channel, @chat:42, https://t.me/..., https://github.com/...")
        field.setSingleLine(False)
        field.setMaxLines(6)
        field.setTextSize(15.0)
        _m3_style_input(field, pal)
        lay.addView(field)

        builder = AlertDialogBuilder(act)
        builder.set_title(L.g("add_channel_title"))
        builder.set_view(scr)

        def on_add(d, w):
            d.dismiss()
            txt = ""
            try:
                txt = str(field.getText().toString())
            except Exception:
                pass
            if not txt.strip():
                return
            tokens = re.split(r"[\s,;\n]+", txt.strip())
            added = 0
            cur_cfg = self._get_channels_config()
            for t in tokens:
                p = _parse_channel_token(t)
                if p:
                    exists = any(c.get("chat") == p["chat"] and c.get("topic_id") == p["topic_id"] for c in cur_cfg)
                    if not exists:
                        cur_cfg.append(p)
                        added += 1
            if added > 0:
                self._set_channels_config(cur_cfg)
                BulletinHelper.show_success(L.g("channel_added_success", added))

        builder.set_positive_button(L.g("add_btn"), on_add)
        builder.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        builder.show()

    def _on_add_channel_sub_click(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        self._show_add_channel_dialog(act)

    def _confirm_remove_channel(self, ch_entry, act, frag):
        if act is None:
            return
        disp = ch_entry.get("display", ch_entry.get("chat", ""))
        b = AlertDialogBuilder(act)
        b.set_title(L.g("delete"))
        b.set_message(L.g("remove_channel_confirm", disp))

        def on_del(d, w):
            d.dismiss()
            cur = self._get_channels_config()
            new_cur = [c for c in cur if not (c.get("chat") == ch_entry.get("chat") and c.get("topic_id") == ch_entry.get("topic_id"))]
            self._set_channels_config(new_cur)
            try:
                from client_utils import get_last_fragment
                f = get_last_fragment()
                if f and hasattr(f, "rebuildUI"):
                    f.rebuildUI()
            except Exception:
                pass
            BulletinHelper.show_info(L.g("channel_removed", disp))

        b.set_positive_button(L.g("delete"), on_del)
        b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        b.show()

    def _save_channel_entry(self, ch_entry):
        current = self._get_channels_config()
        for idx, c in enumerate(current):
            if c.get("chat") == ch_entry.get("chat") and c.get("topic_id") == ch_entry.get("topic_id"):
                current[idx] = ch_entry
                self._set_channels_config(current)
                return

    def _show_channel_management_picker(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if not act:
            act = _get_act()
        if not act:
            return
        channels = self._get_channels_config()
        if not channels:
            return

        plugin = self
        b = AlertDialogBuilder(act)
        b.set_title(L.g("channel_manage_btn"))
        items = []
        for ch in channels:
            disp = ch.get("display", ch.get("chat", ""))
            is_en = bool(ch.get("enabled", True))
            status = "Вкл" if is_en else "Выкл"
            depth = _get_channel_depth_label(ch.get("flag", 1), self._get_depth_days())
            items.append(f"[{status}] {disp} ({depth})")

        def on_pick(d, which):
            d.dismiss()
            if 0 <= which < len(channels):
                plugin._show_channel_actions_dialog(channels[which], act, frag)

        b.set_items(items, on_pick)
        b.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        b.show()

    def _show_channel_actions_dialog(self, ch_entry, act, frag):
        if act is None:
            return
        disp = ch_entry.get("display", ch_entry.get("chat", ""))
        cur_depth_label = _get_channel_depth_label(ch_entry.get("flag", 1), self._get_depth_days())
        is_en = bool(ch_entry.get("enabled", True))
        status_label = "Включен" if is_en else "Отключен"

        plugin = self
        b = AlertDialogBuilder(act)
        b.set_title(disp)
        options = [
            f"Статус: {status_label} (нажмите для переключения)",
            f"{L.g('channel_action_depth')}: {cur_depth_label}",
            L.g("channel_action_delete"),
        ]

        def on_pick(d, which):
            d.dismiss()
            if which == 0:
                ch_entry["enabled"] = not is_en
                plugin._save_channel_entry(ch_entry)
                plugin._rebuild_settings_ui()
                run_on_ui_thread(lambda: BulletinHelper.show_info(f"{disp}: {'Включен' if not is_en else 'Отключен'}"))
            elif which == 1:
                plugin._show_channel_depth_dialog(ch_entry, act, frag)
            elif which == 2:
                plugin._confirm_remove_channel(ch_entry, act, frag)

        b.set_items(options, on_pick)
        b.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        b.show()

    def _create_channels_sub_fragment(self):
        items = []
        channels = self._get_channels_config()

        items.append(
            Text(
                text=L.g("add_channel_title"),
                subtext=L.g("manage_channels_sub"),
                icon="msg_add",
                on_click=lambda *args: self._on_add_channel_sub_click(*args),
            )
        )

        items.append(
            Text(
                text=L.g("pick_channels"),
                subtext=L.g("pick_channels_sub"),
                icon="msg_channel",
                on_click=lambda *args: self._open_channel_picker(*args),
            )
        )

        if channels:
            items.append(
                Text(
                    text=L.g("clear_channels"),
                    icon="msg_delete",
                    red=True,
                    on_click=lambda *args: self._clear_all_channels(),
                )
            )

        items.append(Divider())
        active_cnt = sum(1 for c in channels if c.get("enabled", True))
        items.append(Header(text=f"Каналы ({active_cnt}/{len(channels)}) — ▲/▼ приоритет, удерж. — настр."))

        if not channels:
            items.append(
                Text(
                    text=L.g("no_channels_in_list"),
                    icon="msg_info",
                )
            )
        else:
            plugin = self
            act, frag = _get_context_and_fragment()
            if not act:
                act = _get_act()

            rendered_native = False
            if act:
                try:
                    LinearLayout = jclass("android.widget.LinearLayout")
                    TextView = jclass("android.widget.TextView")
                    View = jclass("android.view.View")
                    Gravity = jclass("android.view.Gravity")
                    TypedValue = jclass("android.util.TypedValue")
                    TextCheckCell = jclass("org.telegram.ui.Cells.TextCheckCell")
                    Theme = jclass("org.telegram.ui.ActionBar.Theme")
                    LayoutHelper = jclass("org.telegram.ui.Components.LayoutHelper")
                    dp = AndroidUtilities.dp
                    pal = _M3Palette.resolve(act)

                    container = LinearLayout(act)
                    container.setOrientation(LinearLayout.VERTICAL)
                    container.setPadding(dp(12), dp(6), dp(12), dp(6))
                    container.setClipToPadding(False)
                    container.setLayoutParams(LinearLayout.LayoutParams(-1, -2))

                    ch_items = list(channels)
                    row_views = []

                    def _refresh_row_segments():
                        n = len(row_views)
                        for k, rv in enumerate(row_views):
                            top_r = 20 if k == 0 else 6
                            bot_r = 20 if k == n - 1 else 6
                            try:
                                rv.setBackground(_m3_shape(pal.surfaceContainer, top_r, bot_r, 0))
                                lp_rv = LinearLayout.LayoutParams(-1, -2)
                                if k < n - 1:
                                    lp_rv.bottomMargin = dp(2)
                                rv.setLayoutParams(lp_rv)
                            except Exception:
                                pass

                    class _ChannelLongClick(dynamic_proxy(View.OnLongClickListener)):
                        def __init__(self, row_tag):
                            super().__init__()
                            self.row_tag = int(row_tag)

                        def onLongClick(self, _v):
                            _m3_haptic(_v)
                            pos = -1
                            for idx_i, rv_i in enumerate(row_views):
                                try:
                                    if int(rv_i.getTag()) == self.row_tag:
                                        pos = idx_i
                                        break
                                except Exception:
                                    pass
                            if 0 <= pos < len(ch_items):
                                cur_act, cur_frag = _get_context_and_fragment(_v)
                                if not cur_act:
                                    cur_act = act
                                plugin._show_channel_actions_dialog(ch_items[pos], cur_act, cur_frag or frag)
                            return True

                    def _move_channel(row_tag, delta):
                        pos = -1
                        for idx_i, rv_i in enumerate(row_views):
                            try:
                                if int(rv_i.getTag()) == row_tag:
                                    pos = idx_i
                                    break
                            except Exception:
                                pass
                        new_pos = pos + delta
                        if 0 <= pos < len(ch_items) and 0 <= new_pos < len(ch_items) and pos != new_pos:
                            ch_items[pos], ch_items[new_pos] = ch_items[new_pos], ch_items[pos]
                            row_views[pos], row_views[new_pos] = row_views[new_pos], row_views[pos]
                            container.removeAllViews()
                            for rv_item in row_views:
                                container.addView(rv_item, LinearLayout.LayoutParams(-1, -2))
                            _refresh_row_segments()
                            plugin._set_channels_config(ch_items)

                    for idx, ch in enumerate(ch_items):
                        disp = ch.get("display", ch.get("chat", ""))
                        ch_depth = _get_channel_depth_label(ch.get("flag", 1), self._get_depth_days())
                        is_en = bool(ch.get("enabled", True))
                        status_str = "Включен" if is_en else "Отключен"

                        row = LinearLayout(act)
                        row.setTag(idx)
                        row.setOrientation(LinearLayout.HORIZONTAL)
                        row.setGravity(Gravity.CENTER_VERTICAL)
                        row.setElevation(0.0)
                        row.setPadding(dp(4), dp(2), dp(4), dp(2))

                        arrows_col = LinearLayout(act)
                        arrows_col.setOrientation(LinearLayout.VERTICAL)
                        arrows_col.setGravity(Gravity.CENTER)

                        def _make_arrow(sym, r_tag, delta):
                            tv = TextView(act)
                            tv.setText(sym)
                            tv.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 11)
                            tv.setGravity(Gravity.CENTER)
                            tv.setClickable(True)
                            tv.setFocusable(True)
                            try:
                                tv.setTextColor(pal.onSurfaceVariant)
                                tv.setBackground(_m3_ripple(pal.surfaceContainerHigh, pal.rippleOnSurface, 999, 999, 0))
                            except Exception:
                                pass
                            tv.setOnClickListener(OnClickListener(lambda v, t=r_tag, d=delta: (_m3_haptic(v), _move_channel(t, d))))
                            return tv

                        arrows_col.addView(_make_arrow("▲", idx, -1), LayoutHelper.createLinear(30, 20, Gravity.CENTER, 0, 0, 0, 3))
                        arrows_col.addView(_make_arrow("▼", idx, 1), LayoutHelper.createLinear(30, 20))
                        row.addView(arrows_col, LayoutHelper.createLinear(34, 46, Gravity.CENTER_VERTICAL, 6, 0, 2, 0))

                        cell = TextCheckCell(act)
                        try:
                            cell.setBackground(_m3_ripple(0x00000000, pal.rippleOnSurface, 16, 16, 0))
                        except Exception:
                            pass
                        cell.setTextAndValueAndCheck(disp, f"{status_str} • {ch_depth}", is_en, False, False)

                        def make_click(cur_ch, c_view):
                            def on_click(v):
                                _m3_haptic(v)
                                new_val = not bool(cur_ch.get("enabled", True))
                                cur_ch["enabled"] = new_val
                                plugin._set_channels_config(ch_items)
                                c_depth = _get_channel_depth_label(cur_ch.get("flag", 1), plugin._get_depth_days())
                                c_status = "Включен" if new_val else "Отключен"
                                c_view.setTextAndValueAndCheck(cur_ch.get("display", cur_ch.get("chat", "")), f"{c_status} • {c_depth}", new_val, False, False)
                            return on_click

                        cell.setOnClickListener(OnClickListener(make_click(ch, cell)))
                        cell.setOnLongClickListener(_ChannelLongClick(idx))
                        row.addView(cell, LinearLayout.LayoutParams(0, -2, 1.0))

                        row_views.append(row)
                        container.addView(row, LinearLayout.LayoutParams(-1, -2))

                    _refresh_row_segments()

                    items.append(Custom(view=container))
                    rendered_native = True
                except Exception as e:
                    self.log(f"reorderable channels python err: {e}")

            if not rendered_native:
                TextCheckCell = None
                Theme = None
                OnLongClickListener = None
                if act:
                    try:
                        TextCheckCell = jclass("org.telegram.ui.Cells.TextCheckCell")
                        Theme = jclass("org.telegram.ui.ActionBar.Theme")
                        View = jclass("android.view.View")
                        OnLongClickListener = View.OnLongClickListener
                    except Exception:
                        TextCheckCell = None

                for idx, ch in enumerate(channels):
                    disp = ch.get("display", ch.get("chat", ""))
                    ch_depth = _get_channel_depth_label(ch.get("flag", 1), self._get_depth_days())
                    is_en = bool(ch.get("enabled", True))
                    status_str = "Включен" if is_en else "Отключен"

                    if act and TextCheckCell is not None and OnLongClickListener is not None:
                        try:
                            cell = TextCheckCell(act)
                            try:
                                cell.setBackground(Theme.getSelectorDrawable(False))
                            except Exception:
                                pass
                            cell.setTextAndValueAndCheck(disp, f"{status_str} • {ch_depth}", is_en, False, idx < len(channels) - 1)

                            def make_click(cur_ch, c_view):
                                def on_click(_v):
                                    new_val = not bool(cur_ch.get("enabled", True))
                                    cur_ch["enabled"] = new_val
                                    plugin._save_channel_entry(cur_ch)
                                    c_depth = _get_channel_depth_label(cur_ch.get("flag", 1), plugin._get_depth_days())
                                    c_status = "Включен" if new_val else "Отключен"
                                    c_view.setTextAndValueAndCheck(cur_ch.get("display", cur_ch.get("chat", "")), f"{c_status} • {c_depth}", new_val, False, True)
                                return on_click

                            class _ChannelLongClick(dynamic_proxy(OnLongClickListener)):
                                def __init__(self, cur_ch):
                                    super().__init__()
                                    self.cur_ch = cur_ch

                                def onLongClick(self, _v):
                                    cur_act, cur_frag = _get_context_and_fragment(_v)
                                    if not cur_act:
                                        cur_act = act
                                    plugin._show_channel_actions_dialog(self.cur_ch, cur_act, cur_frag or frag)
                                    return True

                            cell.setOnClickListener(OnClickListener(make_click(ch, cell)))
                            cell.setOnLongClickListener(_ChannelLongClick(ch))
                            items.append(Custom(view=cell))
                            continue
                        except Exception as e:
                            self.log(f"channel TextCheckCell err: {e}")

                    def make_toggle(cur_ch):
                        def on_toggle(val):
                            cur_ch["enabled"] = bool(val)
                            plugin._save_channel_entry(cur_ch)
                            try:
                                from client_utils import get_last_fragment
                                f = get_last_fragment()
                                if f and hasattr(f, "rebuildUI"):
                                    f.rebuildUI()
                            except Exception:
                                pass
                        return on_toggle

                    ch_key = f"ch_sw_{ch.get('chat')}_{ch.get('topic_id')}_{idx}"
                    items.append(
                        Switch(
                            key=ch_key,
                            text=disp,
                            subtext=f"{status_str} • {ch_depth}",
                            default=is_en,
                            on_change=make_toggle(ch),
                        )
                    )

        return items

    def _clear_all_channels(self):
        self._set_channels_config([])
        BulletinHelper.show_info(L.g("channels_cleared"))

    def _handle_picked_channels(self, json_str):
        if not json_str:
            return
        items_data = _safe_json_loads(json_str)
        if not items_data or not isinstance(items_data, list):
            return

        account = int(UserConfig.selectedAccount)
        mc = MessagesController.getInstance(account)
        to_add = []

        for it in items_data:
            did = int(it.get("did", 0))
            tid = int(it.get("tid", 0))
            if did == 0:
                continue

            chat = None
            user = None
            chat_username = None
            chat_title = None

            if did < 0:
                chat = mc.getChat(jlong(-did))
                if chat:
                    chat_username = getattr(chat, "username", None)
                    chat_title = getattr(chat, "title", None)
            elif did > 0:
                user = mc.getUser(jlong(did))
                if user:
                    chat_username = getattr(user, "username", None)
                    chat_title = getattr(user, "first_name", None)

            is_forum = False
            if chat and did < 0:
                try:
                    ChatObject = jclass("org.telegram.messenger.ChatObject")
                    is_forum = bool(ChatObject.isForum(chat))
                except Exception:
                    try:
                        is_forum = bool(getattr(chat, "forum", False))
                    except Exception:
                        pass

            if is_forum and tid == 0:
                self._prompt_forum_topic_selection(chat, did, chat_username, chat_title)
                continue

            topic_title = None
            if tid > 0:
                try:
                    tc = mc.getTopicsController()
                    if tc:
                        t_obj = tc.findTopic(jlong(-did), jlong(tid))
                        if t_obj and getattr(t_obj, "title", None):
                            topic_title = str(t_obj.title)
                except Exception:
                    pass

            if chat_username:
                clean_ch = chat_username.lstrip("@")
                disp = f"@{clean_ch}"
                if topic_title:
                    disp += f" › {topic_title}"
                elif tid > 0:
                    disp += f" (тема #{tid})"
                to_add.append({
                    "chat": clean_ch,
                    "topic_id": tid if tid > 0 else None,
                    "display": disp,
                    "flag": 1,
                })
            else:
                clean_ch = str(did)
                disp = chat_title if chat_title else f"ID:{did}"
                if topic_title:
                    disp += f" › {topic_title}"
                elif tid > 0:
                    disp += f" (тема #{tid})"
                to_add.append({
                    "chat": clean_ch,
                    "topic_id": tid if tid > 0 else None,
                    "display": disp,
                    "flag": 1,
                })

        if to_add:
            current = self._get_channels_config()
            added_cnt = 0
            for item in to_add:
                if item and not any(c.get("chat") == item["chat"] and c.get("topic_id") == item["topic_id"] for c in current):
                    current.append(item)
                    added_cnt += 1
            if added_cnt > 0:
                self._set_channels_config(current)
                run_on_ui_thread(
                    lambda: BulletinHelper.show_success(
                        L.g("added_success", added_cnt)
                    )
                )

    def _prompt_forum_topic_selection(self, chat, did, chat_username, chat_title):
        clean_ch = chat_username.lstrip("@") if chat_username else str(did)
        base_disp = f"@{clean_ch}" if chat_username else (chat_title if chat_title else f"ID:{did}")
        act = _get_act()
        plugin = self

        def show_dialog(topics_list):
            if not act:
                plugin._add_single_channel_entry(clean_ch, None, base_disp)
                return

            def ui_action():
                b = AlertDialogBuilder(act)
                b.set_title(f"Темы: {base_disp}")

                options = ["Весь чат (без фильтра по темам)"]
                for t in topics_list:
                    options.append(f"#{t.get('id', 0)} {t.get('title', 'Тема')}")

                def on_select(d, which):
                    d.dismiss()
                    if which == 0:
                        plugin._add_single_channel_entry(clean_ch, None, base_disp)
                    else:
                        selected_t = topics_list[which - 1]
                        t_id = int(selected_t.get("id", 0))
                        t_title = str(selected_t.get("title", f"Тема #{t_id}"))
                        disp_with_topic = f"{base_disp} › {t_title}"
                        plugin._add_single_channel_entry(clean_ch, t_id, disp_with_topic)

                b.set_items(options, on_select)
                b.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
                b.show()

            run_on_ui_thread(ui_action)

        # Check local cache first
        try:
            account = int(UserConfig.selectedAccount)
            mc = MessagesController.getInstance(account)
            tc = mc.getTopicsController() if mc else None
            cached_topics = tc.getTopics(jlong(-did)) if tc else None
            if cached_topics and not cached_topics.isEmpty():
                t_arr = []
                for obj in _iter_java_list(cached_topics):
                    if obj:
                        t_id = getattr(obj, "id", 0)
                        t_title = getattr(obj, "title", f"Тема #{t_id}")
                        t_arr.append({"id": int(t_id), "title": str(t_title)})
                if t_arr:
                    show_dialog(t_arr)
                    return
        except Exception as e:
            plugin.log(f"cached topics check error: {e}")

        # Fetch via Dex
        if dex.loaded:
            try:
                CbCls = jclass("com.exteraplugins.proxy_manager.Main$ForumTopicsCallback")
                class FTCallback(dynamic_proxy(CbCls)):
                    def onTopics(s_self, jstr):
                        try:
                            parsed = _safe_json_loads(str(jstr)) or []
                            show_dialog(parsed)
                        except Exception as ex:
                            plugin.log(f"onTopics parse error: {ex}")
                            show_dialog([])
                dex.call("pyGetForumTopics", jlong(-did), FTCallback())
                return
            except Exception as e:
                plugin.log(f"pyGetForumTopics call error: {e}")

        # Fallback: add whole chat
        plugin._add_single_channel_entry(clean_ch, None, base_disp)

    def _add_single_channel_entry(self, clean_ch, topic_id, display):
        current = self._get_channels_config()
        if not any(c.get("chat") == clean_ch and c.get("topic_id") == topic_id for c in current):
            current.append({
                "chat": clean_ch,
                "topic_id": topic_id,
                "display": display,
                "flag": 1,
            })
            self._set_channels_config(current)
            run_on_ui_thread(lambda: BulletinHelper.show_info(f"Добавлено: {display}"))
            try:
                from client_utils import get_last_fragment
                f = get_last_fragment()
                if f and hasattr(f, "rebuildUI"):
                    f.rebuildUI()
            except Exception:
                pass

    def _open_channel_picker(self, *args, **kwargs):
        view = None
        act = kwargs.get("act")
        frag = kwargs.get("frag")
        for a in args:
            if hasattr(a, "presentFragment"):
                if hasattr(a, "getParentActivity"):
                    frag = a
                else:
                    act = a
            elif hasattr(a, "getContext"):
                view = a

        if act is None and frag is None:
            act, frag = _get_context_and_fragment(view)

        plugin = self

        if dex.loaded:
            try:
                CbCls = jclass("com.exteraplugins.proxy_manager.Main$ChannelPickerCallback")
                class PickerCb(dynamic_proxy(CbCls)):
                    def onChannelsPicked(self, json_arr_str):
                        try:
                            plugin._handle_picked_channels(str(json_arr_str))
                        except Exception as ex:
                            plugin.log(f"onChannelsPicked error: {ex}")

                dex.call("pyOpenChannelPicker", frag, PickerCb())
                return
            except Exception as e:
                self.log(f"pyOpenChannelPicker failed, trying fallback: {e}")

        try:
            USA = jclass("org.telegram.ui.UsersSelectActivity")
            DelCls = getattr(
                USA,
                "FilterUsersActivityDelegate",
                jclass("org.telegram.ui.UsersSelectActivity$FilterUsersActivityDelegate"),
            )

            picker = None
            try:
                picker = USA(False, ArrayList(), 0)
            except Exception:
                try:
                    picker = USA(True, ArrayList(), 0)
                except Exception:
                    picker = USA(0)

            try:
                picker.noChatTypes = True
            except Exception:
                pass

            class FallbackPickerDelegate(dynamic_proxy(DelCls)):
                def didSelectChats(s_self, dids, flags):
                    try:
                        if not dids:
                            return
                        arr = []
                        for did_obj in _iter_java_list(dids):
                            arr.append({"did": int(did_obj), "tid": 0})
                        plugin._handle_picked_channels(json.dumps(arr))
                    except Exception as ex:
                        plugin.log(f"Fallback picker error: {ex}")

            picker.setDelegate(FallbackPickerDelegate())
            presented = False
            if frag is not None:
                try:
                    frag.presentFragment(picker)
                    presented = True
                except Exception:
                    pass
            if not presented and act is not None and hasattr(act, "presentFragment"):
                try:
                    act.presentFragment(picker)
                    presented = True
                except Exception:
                    pass
            if not presented:
                from org.telegram.ui import LaunchActivity
                if LaunchActivity.instance is not None:
                    LaunchActivity.instance.presentFragment(picker)
        except Exception as e:
            self.log(f"Error launching fallback channel picker: {e}")

    def _on_import_click(self, *args):
        view = args[0] if args else None
        act, frag = _get_context_and_fragment(view)
        if act is None:
            return

        builder = AlertDialogBuilder(act)
        builder.set_title(L.g("import_title"))
        items = [
            L.g("import_from_clip"),
            L.g("import_from_file"),
        ]

        def on_select(d, which):
            d.dismiss()
            if which == 0:
                self._import_from_clipboard()
            elif which == 1:
                self._import_from_file_prompt(act)

        builder.set_items(items, on_select)
        builder.set_negative_button(L.g("close"), lambda d, w: d.dismiss())
        builder.show()

    def _import_from_clipboard(self):
        try:
            from android.content import Context
            ctx = ApplicationLoader.applicationContext
            cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE)
            clip = cm.getPrimaryClip()
            if not clip or clip.getItemCount() == 0:
                BulletinHelper.show_error(L.g("no_proxies_in_clip"))
                return
            item = clip.getItemAt(0)
            text = str(item.coerceToText(ctx) if item else "")
            if not text:
                BulletinHelper.show_error(L.g("no_proxies_in_clip"))
                return
            self._import_proxies_from_raw_text(text)
        except Exception as e:
            self.log(f"Clipboard import error: {e}")
            BulletinHelper.show_error(str(e))

    def _import_from_file_prompt(self, act):
        if dex.loaded:
            plugin = self
            def on_picked():
                try:
                    content = dex.call("pyGetLastPickedFileContent")
                    if content:
                        run_on_ui_thread(lambda: plugin._import_proxies_from_raw_text(str(content)))
                    else:
                        run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("no_proxies_in_clip")))
                except Exception as e:
                    run_on_ui_thread(lambda: BulletinHelper.show_error(str(e)))
            try:
                if dex.call("pyOpenFilePicker", act, _make_runnable(on_picked)):
                    return
            except Exception as e:
                self.log(f"pyOpenFilePicker error: {e}")

        from android.os import Environment
        pub_downloads = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
        txt_files = []
        if pub_downloads and pub_downloads.exists():
            for f in pub_downloads.listFiles():
                if f.isFile() and f.getName().lower().endswith(".txt"):
                    txt_files.append(f)

        if not txt_files:
            ctx = ApplicationLoader.applicationContext
            ext_dir = ctx.getExternalFilesDir(None)
            target_dir = ext_dir if ext_dir else ctx.getCacheDir()
            if target_dir and target_dir.exists():
                for f in target_dir.listFiles():
                    if f.isFile() and f.getName().lower().endswith(".txt"):
                        txt_files.append(f)

        if not txt_files:
            BulletinHelper.show_error(L.g("no_txt_files_found"))
            return

        builder = AlertDialogBuilder(act)
        builder.set_title(L.g("choose_file_to_import"))
        names = [f.getName() for f in txt_files]

        def on_choose(d, which):
            d.dismiss()
            chosen = txt_files[which]
            try:
                with open(str(chosen.getAbsolutePath()), "r", encoding="utf-8", errors="ignore") as fp:
                    content = fp.read()
                self._import_proxies_from_raw_text(content)
            except Exception as e:
                BulletinHelper.show_error(str(e))

        builder.set_items(names, on_choose)
        builder.set_negative_button(L.g("cancel"), lambda d, w: d.dismiss())
        builder.show()

    def _import_proxies_from_raw_text(self, text):
        candidates = _extract_proxies_from_raw_text(text)
        if not candidates:
            BulletinHelper.show_error(L.g("no_proxies_in_clip"))
            return

        BulletinHelper.show_info(L.g("checking_msg_proxies", len(candidates)))
        plugin = self

        def worker():
            try:
                alive = _batch_check_candidates(candidates, timeout_ms=3000)
                if not alive:
                    run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("no_alive_proxies", len(candidates))))
                    return
                alive = plugin._limit_proxies_per_host(alive)
                links = [p.get("link") or p.get("url") for p in alive if (p.get("link") or p.get("url"))]
                added_count = 0
                if links and dex.loaded:
                    added_res = dex.call("pyAddAllProxies", json.dumps(links))
                    added_count = int(added_res) if added_res is not None else 0
                else:
                    for url in links:
                        if _py_add_proxy(url):
                            added_count += 1
                if added_count > 0:
                    plugin._record_added_proxies(alive)
                    plugin._enforce_proxy_limit()
                    run_on_ui_thread(lambda cnt=added_count: BulletinHelper.show_success(L.g("imported_success", cnt)))
                else:
                    run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("no_alive_proxies", len(candidates))))
            except Exception as e:
                err_s = str(e)
                plugin.log(f"import worker err: {err_s}")
                run_on_ui_thread(lambda msg=err_s: BulletinHelper.show_error(msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_message_proxy_click(self, ctx_dict):
        try:
            msg = ctx_dict.get("message")
            if not msg:
                return

            mo = getattr(msg, "messageOwner", None) or msg
            proxies = _extract_proxy_candidates_from_message(mo)
            if not proxies:
                run_on_ui_thread(lambda: BulletinHelper.show_error(L.g("no_proxies_in_message")))
                return

            m_id = getattr(mo, "id", None)
            chat_id = None
            try:
                chat_id = msg.getDialogId()
            except Exception:
                try:
                    p_id = getattr(mo, "peer_id", None)
                    if p_id:
                        chat_id = getattr(p_id, "channel_id", None) or getattr(p_id, "chat_id", None) or getattr(p_id, "user_id", None)
                except Exception:
                    pass
            msg_link = ""
            if m_id and chat_id is not None:
                s_id = str(chat_id)
                if s_id.startswith("-100"):
                    msg_link = f"https://t.me/c/{s_id[4:]}/{m_id}"
                elif s_id.lstrip("-").isdigit():
                    msg_link = f"https://t.me/c/{s_id.lstrip('-')}/{m_id}"
                else:
                    msg_link = f"https://t.me/{s_id.lstrip('@')}/{m_id}"

            for p in proxies:
                if msg_link:
                    p["msg_link"] = msg_link

            run_on_ui_thread(lambda: BulletinHelper.show_info(L.g("checking_msg_proxies", len(proxies))))

            def worker():
                alive = _batch_check_candidates(proxies, timeout_ms=3000)
                alive.sort(key=lambda x: x.get("ping", 999999))
                _enrich_proxies_with_country(alive)

                if not alive:
                    run_on_ui_thread(
                        lambda: BulletinHelper.show_error(L.g("no_alive_proxies", len(proxies)))
                    )
                    return

                run_on_ui_thread(
                    lambda: self._show_results_bottom_sheet(alive, 1, len(alive))
                )

            threading.Thread(target=worker, daemon=True).start()
        except Exception as e:
            self.log(f"Message proxy click error: {e}")


# __DEX_BEGIN__
_DEX_PAYLOAD = ""
# __DEX_END__
