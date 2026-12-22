"""本地助手的明确写指令和查询时间。工具权限只从本轮用户原文确定。"""
import re
import unicodedata
from datetime import date, timedelta

from app.core.business_time import business_now
from app.core.exceptions import ERR_PARAM, BizException
from app.services.common import MAX_WINDOW_DAYS, check_span, data_max_date, window_start

_PREFIX = r"(?:请|帮我|给我|为我|麻烦|帮忙|直接|现在)*"
_NUMBER = r"(?:[0-9]+|[零〇一二两三四五六七八九十百千]+)"
_RECENT = rf"(?:最近|近|过去)(?P<amount>{_NUMBER})(?P<unit>天|日|周|星期)"
_REPORT = rf"(?:生成|创建|保存|出)(?:一份|一张|个)?(?:{_RECENT}的?)?(?:食堂)?(?:经营)?(?:周报|报告)"
_DRAFT = r"(?:创建|生成|新建|建)(?:一个|一份|一张|个)?(?:菜单调整|菜单优化)?建议(?:工单)?(?:草稿)?"
_OPTIMIZE = r"(?:运行|发起|执行|进行)(?:一次)?菜单优化|优化(?:一下)?菜单(?:结构)?"
_FORECAST = re.compile(_PREFIX + r"(?:发起|运行|执行|做)(?:一次)?菜品(?:编号|id)?"
                       r"(?P<dish_id>[0-9]+)的?(?:销量)?(?:回测|预测)(?:备餐)?", re.IGNORECASE)
_DATE = re.compile(r"(?<!\d)(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})(?:日|号)?(?!\d)")
_ASK_RANGE = "未能确定统计区间，请写明“最近 7 天”或“2026-11-01 至 2026-11-07”。"
RANGE_TOOLS = frozenset({"query_metrics", "analyze_portfolio", "analyze_reviews", "detect_waste"})
WRITE_HELP = ("本轮未写入经营记录。可在报告中心或建议工单查看历史。要保存新记录，"
              "请单独发送“生成周报”“优化菜单”或“创建建议工单”。")


def compact(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).split()).rstrip("。!.")


def forecast_target(text: str) -> int | None:
    """模型和本地规划都只能对用户明示的菜品发起回测。"""
    match = _FORECAST.fullmatch(compact(text))
    return int(match["dish_id"]) if match else None


def authorized_writes(text: str) -> frozenset[str]:
    """整句匹配肯定命令。否定、引用、提问、混合意图和模型推断均不构成写入授权。"""
    request = compact(text)
    for grammar, tools in (
        (_DRAFT, ("optimize_menu", "create_suggestion")),
        (_REPORT, ("generate_report",)),
        (_OPTIMIZE, ("optimize_menu",)),
    ):
        if re.fullmatch(_PREFIX + "(?:" + grammar + ")", request, re.IGNORECASE):
            return frozenset(tools)
    return frozenset({"forecast_demand"}) if forecast_target(request) is not None else frozenset()


def _count(value: str) -> int:
    if value.isdecimal():
        return int(value)
    digits = "零一二三四五六七八九"
    value = value.replace("两", "二").replace("〇", "零")
    if not re.fullmatch(r"(?:[一二三四五六七八九]千)?(?:零?[一二三四五六七八九]百)?"
                        r"(?:零?[一二三四五六七八九]?十)?零?[一二三四五六七八九]?", value):
        raise BizException(ERR_PARAM, _ASK_RANGE)
    number = unit = 0
    for char in value:
        if char in digits:
            unit = digits.index(char)
        else:
            number += (unit or 1) * {"十": 10, "百": 100, "千": 1000}[char]
            unit = 0
    return number + unit


def query_window(db, text: str) -> tuple[date, date] | None:
    """相对天数以最后营业日为准。显式日历日期不随数据移动。"""
    request = compact(text)
    recent = list(re.finditer(_RECENT, request))
    dates = list(_DATE.finditer(request))
    relative = r"今天|昨天|前天|今日|昨日"
    today_words = re.findall(relative, request)
    # 仅匹配到一部分时间表达时不能先返回，例如「最近 7 天和上月」或缺少尾日的范围。
    rest = re.sub(relative, " ", re.sub(_RECENT, " ", _DATE.sub(" ", request)))
    if (bool(dates) + len(recent) + len(today_words) > 1
            or re.search(r"(?:上|下|本|这)(?:个)?(?:周|月|季|年|星期)|(?:近|过去).{0,7}(?:天|日|周|月|季|年|星期)"
                         r"|\d{4}[-/.年]|\d{1,2}月|\d+(?:天|日|周|个月)", rest)
            or (len(dates) == 1 and re.match(r"(?:至|到(?!店)|~|[-—–])", request[dates[0].end():]))):
        raise BizException(ERR_PARAM, _ASK_RANGE)
    if recent:
        match = recent[0]
        days = _count(match["amount"]) * (7 if match["unit"] in ("周", "星期") else 1)
        if not 1 <= days <= MAX_WINDOW_DAYS:
            raise BizException(ERR_PARAM, f"统计天数应为 1 至 {MAX_WINDOW_DAYS} 天")
        end = data_max_date(db)
        return window_start(end, days), end
    if dates:
        if len(dates) > 2 or (len(dates) == 2 and request[dates[0].end():dates[1].start()]
                              not in ("至", "到", "～", "~", "-", "—", "–")):
            raise BizException(ERR_PARAM, _ASK_RANGE)
        try:
            start, end = (date(*map(int, m.groups())) for m in (dates[0], dates[-1]))
        except ValueError:
            raise BizException(ERR_PARAM, _ASK_RANGE) from None
        check_span(start, end)
        return start, end
    if today_words:
        offset = {"昨天": 1, "昨日": 1, "前天": 2}.get(today_words[0], 0)
        day = business_now().date() - timedelta(days=offset)
        return day, day
    return None
