"""板级总线占用租约与驱动会话主链。"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.modules import 半截占线回滚 as 半截
from app.modules import 续开凭证 as 续凭


class 闩异常(Exception):
    def __init__(self, 消息: str, 错码: str = ""):
        super().__init__(消息)
        self.错码 = 错码


def 现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 新号(前缀: str) -> str:
    return f"{前缀}-{uuid.uuid4().hex[:10]}"


def 初始化(c) -> None:
    c.executescript(
        """
CREATE TABLE IF NOT EXISTS 板卡册 (
  板号 TEXT PRIMARY KEY,
  名 TEXT NOT NULL,
  入册时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 总线台 (
  总线键 TEXT PRIMARY KEY,
  板号 TEXT NOT NULL,
  总线名 TEXT NOT NULL,
  协议 TEXT NOT NULL,
  占用态 TEXT NOT NULL DEFAULT '空闲',
  持有租约 TEXT NOT NULL DEFAULT '',
  冻结 TEXT NOT NULL DEFAULT '否',
  更新时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 外设册 (
  外设号 TEXT PRIMARY KEY,
  板号 TEXT NOT NULL,
  总线键 TEXT NOT NULL,
  名 TEXT NOT NULL,
  地址摘要 TEXT NOT NULL,
  入册时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 租约簿 (
  租约号 TEXT PRIMARY KEY,
  总线键 TEXT NOT NULL,
  持有会话 TEXT NOT NULL,
  世代 INTEGER NOT NULL DEFAULT 1,
  态 TEXT NOT NULL DEFAULT '有效',
  开时 TEXT NOT NULL,
  释时 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 会话廊 (
  会话号 TEXT PRIMARY KEY,
  外设号 TEXT NOT NULL,
  总线键 TEXT NOT NULL,
  租约号 TEXT NOT NULL DEFAULT '',
  态 TEXT NOT NULL DEFAULT '关',
  幂等键 TEXT NOT NULL DEFAULT '',
  开时 TEXT NOT NULL DEFAULT '',
  关时 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 冲突账 (
  冲突号 TEXT PRIMARY KEY,
  总线键 TEXT NOT NULL,
  败方会话 TEXT NOT NULL,
  胜出租约 TEXT NOT NULL DEFAULT '',
  错码 TEXT NOT NULL,
  记时 TEXT NOT NULL
);
"""
    )

    半截.初始化(c)
    # 续开凭证独立载体 + 租约簿只读回执列迁移
    续凭.初始化(c)


def 演示复位(c) -> dict:
    初始化(c)
    for t in ("续跑包账", "续凭审计", "续开凭证表", "半截账", "占线证", "冲突账", "会话廊", "租约簿", "外设册", "总线台", "板卡册"):
        c.execute(f"DELETE FROM {t}")
    ts = 现在()
    c.execute("INSERT INTO 板卡册(板号,名,入册时) VALUES(?,?,?)", ("板甲", "主控板甲", ts))
    c.execute("INSERT INTO 板卡册(板号,名,入册时) VALUES(?,?,?)", ("板乙", "扩展板乙", ts))
    buses = [
        ("板甲:SPI0", "板甲", "SPI0", "SPI"),
        ("板甲:I2C1", "板甲", "I2C1", "I2C"),
        ("板甲:UART0", "板甲", "UART0", "UART"),
        ("板乙:SPI0", "板乙", "SPI0", "SPI"),
    ]
    for 键, 板, 名, 协议 in buses:
        c.execute(
            "INSERT INTO 总线台(总线键,板号,总线名,协议,占用态,持有租约,冻结,更新时) VALUES(?,?,?,?,?,?,?,?)",
            (键, 板, 名, 协议, "空闲", "", "否", ts),
        )
    peri = [
        ("外设闪存", "板甲", "板甲:SPI0", "片外闪存", "0x00"),
        ("外设传感", "板甲", "板甲:I2C1", "温湿度", "0x40"),
        ("外设串口屏", "板甲", "板甲:UART0", "串口屏", "tty"),
        ("外设乙闪", "板乙", "板乙:SPI0", "乙板闪存", "0x00"),
    ]
    for 号, 板, 键, 名, 址 in peri:
        c.execute(
            "INSERT INTO 外设册(外设号,板号,总线键,名,地址摘要,入册时) VALUES(?,?,?,?,?,?)",
            (号, 板, 键, 名, 址, ts),
        )
    c.commit()
    return 总览(c)


def 核对位(c) -> bool:
    return 半截.核对位(c)


def 总览(c) -> dict:
    return {
        "板卡数": c.execute("SELECT COUNT(*) FROM 板卡册").fetchone()[0],
        "总线数": c.execute("SELECT COUNT(*) FROM 总线台").fetchone()[0],
        "外设数": c.execute("SELECT COUNT(*) FROM 外设册").fetchone()[0],
        "占用总线": c.execute("SELECT COUNT(*) FROM 总线台 WHERE 占用态='占用'").fetchone()[0],
        "开会话": c.execute("SELECT COUNT(*) FROM 会话廊 WHERE 态='开'").fetchone()[0],
        "有效租约": c.execute("SELECT COUNT(*) FROM 租约簿 WHERE 态='有效'").fetchone()[0],
        "冲突行": c.execute("SELECT COUNT(*) FROM 冲突账").fetchone()[0],
        "半截数": c.execute("SELECT COUNT(*) FROM 半截账").fetchone()[0],
        "核对位": 核对位(c),
    }


def 开会话(c, 外设号: str, 幂等键: str = "", 续开凭证: str = "", 续跑包键: str = "") -> dict:
    p = c.execute("SELECT * FROM 外设册 WHERE 外设号=?", (外设号,)).fetchone()
    if not p:
        raise 闩异常("外设不存在")
    if 幂等键:
        old = c.execute(
            "SELECT * FROM 会话廊 WHERE 幂等键=? AND 态='开'", (幂等键,)
        ).fetchone()
        if old:
            return dict(old)
    bus = c.execute("SELECT * FROM 总线台 WHERE 总线键=?", (p["总线键"],)).fetchone()
    if not bus:
        raise 闩异常("总线不存在")
    if bus["冻结"] == "是":
        raise 闩异常("总线已冻结")
    if bus["占用态"] == "占用" and bus["持有租约"]:

        问题 = 半截._核三联(c, p["总线键"])
        if not 问题:
            会话号 = 新号("会话")
            冲突号 = 新号("冲突")
            ts = 现在()
            c.execute(
                "INSERT INTO 会话廊(会话号,外设号,总线键,租约号,态,幂等键,开时,关时) VALUES(?,?,?,?,?,?,?,?)",
                (会话号, 外设号, p["总线键"], "", "关", 幂等键 or "", "", ts),
            )
            c.execute(
                "INSERT INTO 冲突账(冲突号,总线键,败方会话,胜出租约,错码,记时) VALUES(?,?,?,?,?,?)",
                (冲突号, p["总线键"], 会话号, bus["持有租约"], "总线已占用", ts),
            )
            c.commit()
            raise 闩异常("总线已占用", 错码="总线已占用")
    try:
        return 半截.占线(
            c, 外设号, 幂等键,
            凭证号=续开凭证 or "", 包键=续跑包键 or 幂等键 or "",
        )
    except 续凭.续凭异常 as e:
        # 闸口/CAS 拒绝：失败事务整体回滚后，补一条终局拒绝审计+冲突账并提交，
        # 保证败方留可核对痕迹；错码归一为 续开凭证空（跨席/过期/竞争在原因细分）。
        c.rollback()
        try:
            闸口事件 = getattr(e, "事件", "") or ""
            终局事件 = f"首开闸终局拒绝·{闸口事件}" if 闸口事件 else "首开闸终局拒绝"
            续凭.记审计(
                c, 终局事件, 错码=e.错码, 原因=e.原因,
                凭证号=续开凭证 or "", 总线键=p["总线键"],
                包键=续跑包键 or 幂等键 or "",
                明细={"消息": str(e), "闸口事件": 闸口事件},
            )
            续凭._冲突留痕(
                c, p["总线键"], e.错码,
                f"续开拒:{续跑包键 or 幂等键 or 续开凭证 or '空'}",
            )
            c.commit()
        except Exception:
            c.rollback()
        raise 闩异常(str(e), 错码=e.错码) from e
    except 半截.半截异常 as e:
        c.rollback()
        raise 闩异常(str(e)) from e


def 关会话(c, 会话号: str) -> dict:
    s = c.execute("SELECT * FROM 会话廊 WHERE 会话号=?", (会话号,)).fetchone()
    if not s:
        raise 闩异常("会话不存在")
    if s["态"] != "开":
        raise 闩异常("会话未开")
    ts = 现在()
    租约号 = s["租约号"]
    c.execute(
        "UPDATE 会话廊 SET 态=?, 关时=? WHERE 会话号=?",
        ("关", ts, 会话号),
    )
    if 租约号:
        c.execute(
            "UPDATE 租约簿 SET 态=?, 释时=? WHERE 租约号=?",
            ("已释", ts, 租约号),
        )
        半截.释证(c, 租约号)
        bus = c.execute("SELECT * FROM 总线台 WHERE 总线键=?", (s["总线键"],)).fetchone()
        if bus and bus["持有租约"] == 租约号:
            c.execute(
                "UPDATE 总线台 SET 占用态=?, 持有租约=?, 更新时=? WHERE 总线键=?",
                ("空闲", "", ts, s["总线键"]),
            )
    c.commit()
    return {"会话号": 会话号, "态": "关", "释租约": 租约号}


def 演示占线(c) -> dict:
    演示复位(c)
    return 开会话(c, "外设闪存")


def 拉起对账(c) -> dict:
    return 半截.拉起对账(c)


def 抽证再读(c, 总线键: str) -> dict:
    return 半截.抽证再读(c, 总线键)


def 占用面(c) -> list[dict]:
    return 半截.占用面(c)


def 半截账(c, 总线键: str = "") -> list[dict]:
    if 总线键:
        return 半截._半截账(c, 总线键)
    return [
        dict(r)
        for r in c.execute("SELECT * FROM 半截账 ORDER BY 记时 DESC").fetchall()
    ]


def 核证(c) -> dict:
    核对 = 半截.核对位(c)
    问题 = []
    for b in c.execute("SELECT * FROM 总线台 ORDER BY 总线键").fetchall():
        问题.extend(半截._核三联(c, b["总线键"]))
    return {
        "核对位": 核对,
        "问题": 问题,
        "占用总线数": c.execute(
            "SELECT COUNT(*) FROM 总线台 WHERE 占用态='占用'"
        ).fetchone()[0],
        "开会话数": c.execute(
            "SELECT COUNT(*) FROM 会话廊 WHERE 态='开'"
        ).fetchone()[0],
        "有效租约数": c.execute(
            "SELECT COUNT(*) FROM 租约簿 WHERE 态='有效'"
        ).fetchone()[0],
        "半截数": c.execute("SELECT COUNT(*) FROM 半截账").fetchone()[0],
        "续开凭证": 续凭.同屏(c),
    }
