"""Handmade 5x5 examples. Coordinates match the chat command and diagram."""

from dataclasses import dataclass


def indices(coords: str) -> tuple[int, ...]:
    return tuple((int(r) - 1) * 5 + ord(c) - 65 for c, r in coords.split())


@dataclass(frozen=True)
class Panel:
    mines: str
    title: str
    note: str
    focus: str = ""
    invalid: bool = False
    # (coordinate, optional tag, displayed clue). Only the first can be wrong.
    clues: tuple[tuple[str, str, str], ...] = ()


def wrong(mines: str, title: str, note: str, focus: str) -> Panel:
    return Panel(mines, title, note, focus, True)


# These are complete mine layouts, never excerpts from a player's puzzle.
NEIGHBORS = "B2 C2 D2 B3 D3 B4 C4 D4"
CROSS = "C1 C2 A3 B3 D3 E3 C4 C5"
FOUR = "C2 B3 D3 C4"
KNIGHT = "B1 D1 A2 E2 A4 E4 B5 D5"


def clue(mines, title, note, focus, value, at="C3", *, invalid=False):
    return Panel(mines, title, note, focus, invalid, ((at, "", value),))


CLUES = {
    "V": (
        clue("B2 D2 D3 B4", "共边和斜角都算", "8 格中有 4 颗雷", NEIGHBORS, "4"),
        clue("B1 D2 C3", "边上只看五格", "5 格中有 2 颗雷", "B1 D1 B2 C2 D2", "2", "C1"),
        clue("C1 A3", "角上只有三个邻格", "3 格中有 0 颗雷", "B1 A2 B2", "0", "A1"),
        clue("B2", "只有一颗斜雷", "斜角也算，读数为 1", NEIGHBORS, "1"),
        clue(NEIGHBORS, "八格全是雷", "周围最多有 8 颗雷", NEIGHBORS, "8"),
        clue("B2 C2 D4", "漏算了两颗斜雷", "范围内有 3 颗雷，应写 3", NEIGHBORS, "1", invalid=True),
    ),
    "M": (
        clue("B2", "读到 1，灰格必安全", "黑 1 + 灰 0 × 2 = 1", NEIGHBORS, "1"),
        clue("B3 C4", "两颗灰雷计四颗", "黑 0 + 灰 2 × 2 = 4", NEIGHBORS, "4"),
        clue("B1 D2 C3", "线索格也可以是灰格", "黑 2 + 灰 1 × 2 = 4", "B1 C1 D1 B2 D2 B3 C3 D3", "4", "C2"),
        clue("C2", "单颗灰雷也能读到 2", "黑 0 + 灰 1 × 2 = 2", NEIGHBORS, "2"),
        clue(NEIGHBORS, "读数可以超过 8", "黑 4 + 灰 4 × 2 = 12", NEIGHBORS, "12"),
        clue("B2 C2 D3", "灰雷只算了一次", "灰雷算两颗，应为 5", NEIGHBORS, "3", invalid=True),
    ),
    "N": (
        clue("B2 D2 B3 D4", "黑雷较多", "| 黑 3 − 灰 1 | = 2", NEIGHBORS, "2"),
        clue("C2 B3 D3 B4", "灰雷较多", "| 黑 1 − 灰 3 | = 2", NEIGHBORS, "2"),
        clue("B2 C2", "读到 0 也能有雷", "| 黑 1 − 灰 1 | = 0", NEIGHBORS, "0"),
        clue("B2 B3 C4", "把相减算成相加", "| 黑 1 − 灰 2 | = 1", NEIGHBORS, "3", invalid=True),
    ),
    "L": (
        clue("B2 C2 D4", "比实际多 1", "实际 3 + 1 = 4", NEIGHBORS, "4"),
        clue("B2 C2 D4", "比实际少 1", "实际 3 − 1 = 2", NEIGHBORS, "2"),
        clue("", "没有雷时只能写 1", "实际 0 + 1 = 1", NEIGHBORS, "1"),
        clue("B3", "有一雷可以写 0", "实际 1 − 1 = 0", NEIGHBORS, "0"),
        clue("B2 C2 D2 B3 D3 B4 C4 D4", "八雷也可以写 9", "实际 8 + 1 = 9", NEIGHBORS, "9"),
        clue("B2 C2 D4", "直接写了真实雷数", "只能写 2 或 4", NEIGHBORS, "3", invalid=True),
    ),
    "X": (
        clue("C1 A3 B3 E3 C4", "隔一格仍在范围内", "8 格中有 5 颗雷", CROSS, "5"),
        clue("B2 D2 B4 D4", "四个斜角都不计", "8 格中有 0 颗雷", CROSS, "0"),
        clue("C1 D1 A2 B2", "沿每个方向最多两格", "4 格中有 2 颗雷", "B1 C1 A2 A3", "2", "A1"),
        clue("A3 B3 D3 C5", "只数了紧邻的雷", "范围内有 4 颗雷，应写 4", CROSS, "2", invalid=True),
    ),
    "X'": (
        clue("C2 B3 D3 C4", "四邻都有雷", "4 格中有 4 颗雷", FOUR, "4"),
        clue("C1 A3 E3 C5", "距离两格都不计", "4 格中有 0 颗雷", FOUR, "0"),
        clue("B1 A2 B2", "角上只看两格", "2 格中有 2 颗雷", "B1 A2", "2", "A1"),
        clue("C2 A3 E3 C5", "套用了 X 的范围", "范围内有 1 颗雷，应写 1", FOUR, "4", invalid=True),
    ),
    "K": (
        clue("A2 E2 A4 E4", "横两格，竖一格", "8 格中有 4 颗雷", KNIGHT, "4"),
        clue("B1 D1 B5 D5", "横一格，竖两格", "8 格中有 4 颗雷", KNIGHT, "4"),
        clue("B1 B2 C2 B3", "角上只有两个落点", "2 格中有 2 颗雷", "C2 B3", "2", "A1"),
        clue("B2 C2 D2 B3", "把八邻当成马步", "范围内有 0 颗雷，应写 0", KNIGHT, "4", invalid=True),
    ),
    "E": (
        clue("", "四向畅通", "横 4 + 竖 4 + 自身 1 = 9", CROSS, "9"),
        clue("C2 B3 D3 C4", "只看得到自己", "横 0 + 竖 0 + 自身 1 = 1", "", "1"),
        clue("D1 A4", "边界也会截断视线", "横 2 + 竖 2 + 自身 1 = 5", "B1 C1 A2 A3", "5", "A1"),
        clue("C1 B3 E3 C5", "漏算了线索格本身", "还要加上自己，应为 4", "C2 D3 C4", "3", invalid=True),
    ),
    "E'": (
        clue("C2 C5", "横向更长", "横 4，竖 1，相差 3 格", "A3 B3 D3 E3 C4", "H3"),
        clue("A3 D3", "纵向更长", "横 1，竖 4，相差 3 格", "C1 C2 B3 C4 C5", "V3"),
        clue("C1 A3 E3 C5", "一样长，写 0", "横 2，竖 2，不画箭头", FOUR, "0"),
        clue("C2 E3 C4", "差值对，箭头反了", "横 3，竖 0，应为横箭头 3", "A3 B3 D3", "V3", invalid=True),
    ),
    "W": (
        clue("", "周围没有雷", "没有雷段，写 0", NEIGHBORS, "0"),
        clue("B2 C2 D2 B3 D3 B4 C4 D4", "整圈算一段", "1 段，长度 8", NEIGHBORS, "8"),
        clue("B2 C2 B3 C4 D4", "左上拐弯仍然相连", "2 段，长度 2、3", NEIGHBORS, "23"),
        clue("B2 D2 B4 D4", "四段各一颗", "4 段，长度 1、1、1、1", NEIGHBORS, "1111"),
        clue("B1 D1", "边界外不能相连", "2 段，长度 1、1", "B1 D1 B2 C2 D2", "11", "C1"),
        clue("C2 B3 D3", "把斜角也算成相连", "3 段，长度 1、1、1", NEIGHBORS, "3", invalid=True),
    ),
    "W'": (
        clue("", "周围没有雷", "没有雷段，写 0", NEIGHBORS, "0"),
        clue("B2 C2 D2 B3 D3 B4 C4 D4", "整圈算一段", "段长 8，最长 8", NEIGHBORS, "8"),
        clue("B2 C2 B3 C4 D4", "左上拐弯仍然相连", "段长 2、3，最长 3", NEIGHBORS, "3"),
        clue("B2 D2 B4 D4", "四段各一颗", "段长 1、1、1、1，最长 1", NEIGHBORS, "1"),
        clue("B1 D1", "边界外不能相连", "段长 1、1，最长 1", "B1 D1 B2 C2 D2", "1", "C1"),
        clue("C2 B3 D3", "把斜角也算成相连", "段长 1、1、1，最长 1", NEIGHBORS, "3", invalid=True),
    ),
    "P": (
        clue("", "周围没有雷", "共有 0 颗雷，分成 0 段", NEIGHBORS, "0"),
        clue("B2 C2 D2 B3 D3 B4 C4 D4", "整圈算一段", "共有 8 颗雷，分成 1 段", NEIGHBORS, "1"),
        clue("B2 C2 B3 C4 D4", "左上拐弯仍然相连", "共有 5 颗雷，分成 2 段", NEIGHBORS, "2"),
        clue("B2 D2 B4 D4", "四段各一颗", "共有 4 颗雷，分成 4 段", NEIGHBORS, "4"),
        clue("B1 D1", "边界外不能相连", "共有 2 颗雷，分成 2 段", "B1 D1 B2 C2 D2", "2", "C1"),
        clue("C2 B3 D3", "把斜角也算成相连", "共有 3 颗雷，分成 3 段", NEIGHBORS, "1", invalid=True),
    ),
}

FIELDS = {
    "Q": (
        Panel("B2 D2 B4 D4", "每块恰好一雷", "四颗雷覆盖了全部 16 个方块", "A1 B1 A2 B2"),
        Panel("B2 D2 B4 D4 C3 E2", "同一块可以有多雷", "框里有两颗，仍满足至少一颗", "B2 C2 B3 C3"),
        Panel("B1 D1 B3 D3 B5 D5", "相邻方块可以重叠", "往右、往下各移一格都要检查", "B2 C2 B3 C3"),
        wrong("B1 D2 A3 B4 D4", "漏查了中间一块", "红框内四格全安全，缺一颗雷", "B2 C2 B3 C3"),
    ),
    "C": (
        Panel("A2 B2 C2 C3 C4", "共边相连", "雷链可以拐弯"),
        Panel("A1 B2 C3 D4 E5", "斜角也算相连", "沿对角线能走遍全部雷"),
        Panel("A2 B2 B3 C3 D2 D4", "允许分叉", "只要所有雷都能互相到达"),
        wrong("A2 B2 B3 D2 D3 E4", "隔了一列", "两团雷之间缺少连接", "C2 C3"),
    ),
    "T": (
        Panel("A2 B2 D2 E2", "中间有空格", "同一行能有多颗雷，不能三连"),
        Panel("B1 B2 C3 D3 D2", "转弯不构成三连", "直线上至多连续两颗"),
        Panel("B2 C2 B3 C3", "方块也可以", "横、竖和斜向都只有两颗"),
        wrong("A2 B2 C2 E2", "同一行出现三连", "右侧的空格无法拆开左边三颗", "A2 B2 C2"),
        wrong("B1 C2 C3 C4 D4", "转弯前已经三连", "中间一列有三颗连续的雷", "C2 C3 C4"),
        wrong("B1 A3 B2 C3 D4 E2", "漏查斜线", "红框里的三颗斜向连续", "B2 C3 D4"),
    ),
    "T'": (
        Panel("A2 B2 C2 D2", "四连也满足", "两段三连可以重叠"),
        Panel("A1 B2 C3 D2 E1", "斜向三连", "中心雷同时属于两段"),
        Panel("A1 A2 A3 C5 D5 E5", "可以分成两组", "每颗雷各自属于一段即可"),
        wrong("B2 C2 D2 C3", "只挨着三连", "下方这颗雷没有自己的三连", "C3"),
    ),
    "O": (
        Panel("A2 B2 B3", "雷可拐弯到边界", "安全格也能沿四个方向走通"),
        Panel("B1 B2 D4 D5", "雷可以分开", "两组雷都各自连到了边界"),
        wrong("A2 B2 C3", "斜角不能通行", "中间这颗雷无法沿雷走到边界", "C3"),
        wrong("C1 C2 C3 C4 C5", "安全区被隔开", "雷都能到边界，左右却不连通", "C1 C2 C3 C4 C5"),
    ),
    "D": (
        Panel("A2 B2 D4 E4", "横向成对", "每颗雷恰有一颗共边的雷"),
        Panel("B1 B2 D3 D4", "纵向成对", "每对雷的方向可以不同"),
        Panel("A2 B2 C3 C4", "两对斜角相接", "斜角不算共边，可以接触"),
        wrong("A2 B2 C2 D2", "四连不能拆成两对", "中间两颗各有两个共边邻居", "B2 C2"),
    ),
    "D'": (
        Panel("A1 B1 C1 D1 A4 B4 C4", "长度 4 和 3", "同一条船必须笔直"),
        Panel("B1 B2 D4", "长度 2 和 1", "允许单独的一颗雷"),
        Panel("B1 B2 B3 D2 D3 D4", "平行摆放", "船之间隔一列，互不接触"),
        wrong("B2 B3 C3", "船不能转弯", "三颗雷相连，却没有排成直线", "B2 B3 C3"),
        wrong("A1 A2 B3 C3", "两条船碰角", "不同船之间也不能斜角接触", "A2 B3"),
        wrong("A3 B3 C3 D3 E3", "五连太长", "相邻的雷会连成同一条船", "A3 B3 C3 D3 E3"),
    ),
    "S": (
        Panel("A2 B2 C2 C3 C4 D4 E4", "蛇可以拐弯", "两个端点各有一个共边邻居"),
        Panel("B1 B2 B3 C3 D3 D2 D1", "两端可以靠近", "沿共边的雷能从头走到尾"),
        Panel("A1 A2 A3 B3 C3 C2 C1 D1 E1", "可以连续转弯", "沿共边方向始终只有一条路"),
        wrong("A1 A2 B3 C3 C4", "斜角接不上", "红框处只碰角，蛇断成了两段", "A2 B3"),
        wrong("B2 C2 D2 C3 C4", "中间出现分叉", "这颗雷有三个共边邻居", "C2"),
        wrong("B2 C2 D2 D3 D4 C4 B4 B3", "没有头尾", "每颗雷都连着两颗，形成闭环", "B2 C2 D2 D3 D4 C4 B4 B3"),
    ),
    "B": (
        Panel("A1 B2 C3 D4 E5", "每行每列各一颗", "5 颗雷分到 5 行和 5 列"),
        Panel("C1 E2 A3 D4 B5", "位置可以打乱", "每行、每列的总数都不变"),
        Panel("A1 B1 B2 C2 C3 D3 D4 E4 E5 A5", "每行每列各两颗", "10 颗除以 5，每行每列都是 2"),
        wrong("A1 B2 B3 D4 E5", "只检查了行", "每行一颗，但第二列有两颗", "B1 B2 B3 B4 B5"),
    ),
    "A": (
        Panel("B2 B3 C2 C3", "邻格可以有雷", "一步马到不了紧邻的格子"),
        Panel("A1 C3 E5", "横竖各差两格", "两格加两格走不成马步"),
        Panel("C1 C2 C3 C4 C5", "同列也可以", "马步必须同时换行、换列"),
        Panel("A1 D2", "横三格、竖一格", "多走了一格，已超出马步"),
        wrong("B2 B3 C4", "中间有雷也不挡路", "竖移两格、横移一格也是马步", "B2 C4"),
        wrong("B2 D3", "隔着一格也要查", "横移两格、竖移一格就是马步", "B2 D3"),
    ),
    "H": (
        Panel("B2 D2 B4 D4", "左右留一格", "同一行可以放多颗雷"),
        Panel("B1 B2 B3 B4 B5", "上下能相邻", "竖向没有限制"),
        Panel("A1 B2 C3 D4 E5", "允许斜角接触", "只检查同一行左右相邻的格子"),
        wrong("B1 B2 C2 D3", "转弯时碰到横邻", "第二行的两颗雷左右相邻", "B2 C2"),
    ),
    "U": (
        Panel("A1 B2 C3 D4 E5", "可沿斜线摆放", "斜角不算共边"),
        Panel("B2 D2 B4 D4", "横竖留空", "同一行、列仍能有多颗雷"),
        wrong("A1 B2 C2 D3", "左右相邻", "这两颗雷共用一条竖边", "B2 C2"),
        wrong("A1 B2 B3 C4", "上下相邻", "这两颗雷共用一条横边", "B2 B3"),
    ),
}


# The corner tags are part of these two single rules. All tags shown on a
# given board must agree with the same layout, except the marked mistake.
ANNOTATED = {
    "#": (
        Panel(
            "B2 D2 D3 B4",
            "V  数周围八格",
            "斜角也算，周围有 4 颗雷",
            NEIGHBORS,
            clues=(("C3", "V", "4"), ("A1", "L", "2")),
        ),
        Panel(
            "B2 C2 D3",
            "M  灰雷加倍",
            "黑 1 + 灰 2 × 2 = 5",
            NEIGHBORS,
            clues=(("C3", "M", "5"), ("A1", "N", "1")),
        ),
        Panel(
            "B2 B3 C2 D4",
            "W  分别列段长",
            "两段雷，长度分别为 1 和 3",
            NEIGHBORS,
            clues=(("C3", "W", "13"), ("A1", "P", "1")),
        ),
        Panel(
            "B3 C1 C5",
            "把 E 当成 X",
            "E 数可见安全格，含自己共 5 格",
            "C2 D3 E3 C4",
            True,
            (("C3", "E", "3"), ("A1", "X", "1")),
        ),
    ),
    "#'": (
        Panel(
            "C2 C5",
            "E'  横向更长",
            "横 4，竖 1，相差 3 格",
            "A3 B3 D3 E3 C4",
            clues=(("C3", "E'", "H3"), ("A1", "V", "0"), ("E1", "X", "0")),
        ),
        Panel(
            "A3 D3",
            "E'  纵向更长",
            "横 1，竖 4，相差 3 格",
            "C1 C2 B3 C4 C5",
            clues=(("C3", "E'", "V3"), ("A1", "K", "0"), ("E1", "X'", "0")),
        ),
        Panel(
            "C1 A3 E3 C5",
            "E'  横竖相等",
            "横 2，竖 2，不画箭头",
            FOUR,
            clues=(("C3", "E'", "0"), ("A1", "W", "0"), ("E1", "W'", "0")),
        ),
        Panel(
            "B3 C1 D2",
            "MX  十字内加权",
            "黑 1 + 灰 1 × 2 = 3",
            CROSS,
            clues=(("C3", "MX", "3"), ("A1", "M", "0"), ("E1", "P", "1")),
        ),
        Panel(
            "B2 C2 D3",
            "LM  加权后偏移",
            "加权得到 5，再加 1 得 6",
            NEIGHBORS,
            clues=(("C3", "LM", "6"), ("A1", "L", "2"), ("E1", "E", "9")),
        ),
        Panel(
            "B2 B3 C2 C4",
            "只用了 MN 中的 N",
            "| 黑 1 − 灰 3 × 2 | = 5",
            NEIGHBORS,
            True,
            (("C3", "MN", "2"), ("A1", "N", "1"), ("E1", "NX", "0")),
        ),
    ),
}
CATALOG = CLUES | FIELDS | ANNOTATED
