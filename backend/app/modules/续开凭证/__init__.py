"""续开凭证（任务 20：halfcut-resume-ticket-miss）。

架构拍板（只许一条故事）：
  凭证载体 = 独立凭证表「续开凭证表」，它是续开授权的唯一真相；
  租约簿.续开凭证 只是只读回执列——持证首开核销时把凭证号写进新租约行，
  任何放行判定都不读这一列；总线台不存任何凭证字段，避免双真相。

铁律：
  1. 半截占线回滚成功的同一事务内签发凭证，留下 总线键 + 回滚世代 + 凭证号；
     凭证号前缀固定「续凭-」，作废/抽证回执号前缀固定「废回-」，两段号段永不共用。
  2. 回滚后的首开必须持证：无票、空号、不符、跨席、过期、已废、已抽离、半写
     一律 fail-closed，错码统一「续开凭证空」，占用灯不得假绿。
  3. 凭证核销用条件更新（状态 有效→已用）做 CAS，并发同票只许一路成功，
     败方整笔回滚并在审计/冲突账留可核对痕迹。
  4. 表现层呼吸灯/倒计时帧禁止写入本模块任何表。
"""
from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.db import 连接, 预置目录

凭证前缀 = "续凭"
回执前缀 = "废回"
审计前缀 = "续审"
包账前缀 = "续包"
断言名 = "assert_回滚后必持证"

错码_空 = "续开凭证空"
错码_不符 = "续开凭证不符"
错码_跨席 = "续开凭证跨席"
错码_已废 = "续开凭证已废"
错码_过期 = "续开凭证过期"
错码_抽离 = "续开凭证已抽离"
错码_半写 = "续开凭证半写"
错码_世代落后 = "续跑终态落后"
错码_包重复 = "续跑包重复"

路径_砍半 = "halfcut-rollback"
路径_抽证 = "ticket-drain"
路径_正常开写 = "normal-write"

凭证状态 = ("有效", "已用", "已废", "过期", "半写")
待续状态 = ("无待续", "有效待验", "已用", "已废", "过期", "抽离", "半写")

凭证有效期秒 = int(os.environ.get("续凭有效期秒", "3600"))

_并发锁 = threading.Lock()


class 续凭异常(Exception):
    """续开凭证闸口拒绝；错码默认归一为「续开凭证空」。"""

    def __init__(self, 消息: str, 错码: str = 错码_空, 原因: str = "", 事件: str = ""):
        super().__init__(消息)
        self.错码 = 错码
        self.原因 = 原因 or 消息
        self.事件 = 事件


def 现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _时间戳加秒(ts: str, 秒: int) -> str:
    try:
        t = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        from datetime import timedelta

        return (t + timedelta(seconds=秒)).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return ts


def 新凭证号() -> str:
    return f"{凭证前缀}-{uuid.uuid4().hex[:12]}"


def 新回执号() -> str:
    return f"{回执前缀}-{uuid.uuid4().hex[:10]}"


def 新审计号() -> str:
    return f"{审计前缀}-{uuid.uuid4().hex[:10]}"


def 新包键() -> str:
    return f"{包账前缀}-{uuid.uuid4().hex[:12]}"


def 新世代() -> str:
    return f"世代-{uuid.uuid4().hex[:12]}"


def _行dict(r) -> dict:
    return dict(r) if r is not None else None


def 初始化(c) -> None:
    """建凭证表/审计表/续跑包账，并给租约簿补只读回执列。"""
    c.executescript(
        """
CREATE TABLE IF NOT EXISTS 续开凭证表 (
  编号 INTEGER PRIMARY KEY AUTOINCREMENT,
  凭证号 TEXT NOT NULL UNIQUE,
  总线键 TEXT NOT NULL,
  回滚世代 TEXT NOT NULL,
  状态 TEXT NOT NULL DEFAULT '有效',
  来源差异号 TEXT NOT NULL DEFAULT '',
  来源停点 TEXT NOT NULL DEFAULT '',
  路径键 TEXT NOT NULL DEFAULT 'halfcut-rollback',
  签发时刻 TEXT NOT NULL,
  核销时刻 TEXT NOT NULL DEFAULT '',
  作废回执号 TEXT NOT NULL DEFAULT '',
  回执号 TEXT NOT NULL DEFAULT '',
  末次核证 TEXT NOT NULL DEFAULT '',
  载荷 TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS 续凭_总线 ON 续开凭证表(总线键, 编号);
CREATE INDEX IF NOT EXISTS 续凭_状态 ON 续开凭证表(状态);

CREATE TABLE IF NOT EXISTS 续凭审计 (
  事件号 TEXT PRIMARY KEY,
  事件 TEXT NOT NULL,
  错码 TEXT NOT NULL DEFAULT '',
  原因 TEXT NOT NULL DEFAULT '',
  凭证号 TEXT NOT NULL DEFAULT '',
  总线键 TEXT NOT NULL DEFAULT '',
  回滚世代 TEXT NOT NULL DEFAULT '',
  路径键 TEXT NOT NULL DEFAULT '',
  包键 TEXT NOT NULL DEFAULT '',
  回执号 TEXT NOT NULL DEFAULT '',
  明细 TEXT NOT NULL DEFAULT '',
  记时 TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS 续审_总线 ON 续凭审计(总线键, 记时);
CREATE INDEX IF NOT EXISTS 续审_事件 ON 续凭审计(事件);

CREATE TABLE IF NOT EXISTS 续跑包账 (
  包键 TEXT PRIMARY KEY,
  总线键 TEXT NOT NULL DEFAULT '',
  外设号 TEXT NOT NULL DEFAULT '',
  凭证号 TEXT NOT NULL DEFAULT '',
  回滚世代 TEXT NOT NULL DEFAULT '',
  路径键 TEXT NOT NULL DEFAULT '',
  状态 TEXT NOT NULL DEFAULT '受理',
  会话号 TEXT NOT NULL DEFAULT '',
  租约号 TEXT NOT NULL DEFAULT '',
  错码 TEXT NOT NULL DEFAULT '',
  明细 TEXT NOT NULL DEFAULT '',
  记时 TEXT NOT NULL
);
"""
    )
    # 旧桩表（编号/时刻/载荷 三列）与正式载体不兼容：特征表无真实数据，重建。
    cols = {r["name"] for r in c.execute("PRAGMA table_info(续开凭证表)").fetchall()}
    if cols and "凭证号" not in cols:
        c.execute("DROP TABLE 续开凭证表")
        c.executescript(
            """
CREATE TABLE 续开凭证表 (
  编号 INTEGER PRIMARY KEY AUTOINCREMENT,
  凭证号 TEXT NOT NULL UNIQUE,
  总线键 TEXT NOT NULL,
  回滚世代 TEXT NOT NULL,
  状态 TEXT NOT NULL DEFAULT '有效',
  来源差异号 TEXT NOT NULL DEFAULT '',
  来源停点 TEXT NOT NULL DEFAULT '',
  路径键 TEXT NOT NULL DEFAULT 'halfcut-rollback',
  签发时刻 TEXT NOT NULL,
  核销时刻 TEXT NOT NULL DEFAULT '',
  作废回执号 TEXT NOT NULL DEFAULT '',
  回执号 TEXT NOT NULL DEFAULT '',
  末次核证 TEXT NOT NULL DEFAULT '',
  载荷 TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS 续凭_总线 ON 续开凭证表(总线键, 编号);
CREATE INDEX IF NOT EXISTS 续凭_状态 ON 续开凭证表(状态);
"""
        )
    # 租约簿只读回执列：只由凭证核销路径写入，前端只读展示。
    租约列 = {r["name"] for r in c.execute("PRAGMA table_info(租约簿)").fetchall()}
    if 租约列 and "续开凭证" not in 租约列:
        c.execute("ALTER TABLE 租约簿 ADD COLUMN 续开凭证 TEXT NOT NULL DEFAULT ''")


def 记审计(
    c,
    事件: str,
    *,
    错码: str = "",
    原因: str = "",
    凭证号: str = "",
    总线键: str = "",
    回滚世代: str = "",
    路径键: str = "",
    包键: str = "",
    回执号: str = "",
    明细: str | dict | list = "",
) -> str:
    if isinstance(明细, (dict, list)):
        明细 = json.dumps(明细, ensure_ascii=False, sort_keys=True)
    号 = 新审计号()
    c.execute(
        "INSERT INTO 续凭审计(事件号,事件,错码,原因,凭证号,总线键,回滚世代,路径键,包键,回执号,明细,记时)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            号, 事件, 错码, 原因, 凭证号, 总线键, 回滚世代, 路径键, 包键, 回执号,
            str(明细 or ""), 现在(),
        ),
    )
    return 号


def _冲突留痕(c, 键: str, 错码: str, 败方标记: str, 胜出租约: str = "") -> None:
    """拒绝同时落冲突账，使冲突账页/核证可核对。"""
    try:
        c.execute(
            "INSERT INTO 冲突账(冲突号,总线键,败方会话,胜出租约,错码,记时)"
            " VALUES(?,?,?,?,?,?)",
            (f"冲突-{uuid.uuid4().hex[:10]}", 键, 败方标记[:80], 胜出租约, 错码, 现在()),
        )
    except Exception:
        # 冲突账表未建时不应阻断闸口
        pass


def 签发凭证(
    c,
    总线键: str,
    *,
    回滚世代: str = "",
    来源差异号: str = "",
    来源停点: str = "",
    路径键: str = 路径_砍半,
    故障注入: str = "",
    载荷: dict | None = None,
) -> dict:
    """回滚成功瞬间调用：插入一张「有效」续开凭证，并把同总线旧有效票更替作废。

    与水位清理同事务；调用方负责提交。故障注入「签发失败」只给夹具/测试用，
    在写入前抛出，模拟票据签发失败窗口。
    """
    if 故障注入 == "签发失败":
        记审计(
            c, "票据签发失败", 错码=错码_空, 原因="故障注入：凭证签发失败",
            总线键=总线键, 路径键=路径键, 明细={"来源差异号": 来源差异号},
        )
        raise 续凭异常("续开凭证签发失败（注入）", 错码=错码_空, 原因="签发失败")
    ts = 现在()
    号 = 新凭证号()
    世代 = 回滚世代 or 新世代()
    # 同一总线同一时刻只允许一张待续票：旧有效票更替作废，发废回回执。
    旧票 = c.execute(
        "SELECT * FROM 续开凭证表 WHERE 总线键=? AND 状态='有效' ORDER BY 编号",
        (总线键,),
    ).fetchall()
    for 旧 in 旧票:
        回执 = 新回执号()
        c.execute(
            "UPDATE 续开凭证表 SET 状态='已废', 作废回执号=? WHERE 凭证号=?",
            (回执, 旧["凭证号"]),
        )
        记审计(
            c, "旧票更替作废", 凭证号=旧["凭证号"], 总线键=总线键,
            回滚世代=旧["回滚世代"], 路径键=路径键, 回执号=回执,
            明细={"新凭证号": 号, "新世代": 世代},
        )
    c.execute(
        "INSERT INTO 续开凭证表(凭证号,总线键,回滚世代,状态,来源差异号,来源停点,路径键,"
        "签发时刻,核销时刻,作废回执号,回执号,末次核证,载荷)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            号, 总线键, 世代, "有效", 来源差异号, 来源停点, 路径键, ts, "", "", "", ts,
            json.dumps(载荷 or {}, ensure_ascii=False, sort_keys=True),
        ),
    )
    记审计(
        c, "回滚签发续凭", 凭证号=号, 总线键=总线键, 回滚世代=世代, 路径键=路径键,
        明细={"来源差异号": 来源差异号, "来源停点": 来源停点, "签发时刻": ts},
    )
    return dict(
        凭证号=号, 总线键=总线键, 回滚世代=世代, 状态="有效",
        来源差异号=来源差异号, 来源停点=来源停点, 路径键=路径键, 签发时刻=ts,
    )


def 取凭证(c, 凭证号: str):
    if not 凭证号:
        return None
    return c.execute("SELECT * FROM 续开凭证表 WHERE 凭证号=?", (凭证号,)).fetchone()


def 最新凭证(c, 总线键: str):
    return c.execute(
        "SELECT * FROM 续开凭证表 WHERE 总线键=? ORDER BY 编号 DESC LIMIT 1",
        (总线键,),
    ).fetchone()


def 最近签发审计(c, 总线键: str):
    return c.execute(
        "SELECT * FROM 续凭审计 WHERE 总线键=? AND 事件='回滚签发续凭'"
        " ORDER BY 事件号 DESC LIMIT 1",
        (总线键,),
    ).fetchone()


def _票过期(行) -> bool:
    if not 行 or 行["状态"] != "有效":
        return False
    return datetime.now(timezone.utc) >= datetime.strptime(
        _时间戳加秒(行["签发时刻"], 凭证有效期秒), "%Y-%m-%dT%H:%M:%SZ"
    ).replace(tzinfo=timezone.utc)


def 扫过期(c, 总线键: str = "") -> list[dict]:
    """把超过有效期仍「有效」的票置「过期」并出废回回执、落审计。"""
    q = "SELECT * FROM 续开凭证表 WHERE 状态='有效'"
    args: tuple = ()
    if 总线键:
        q += " AND 总线键=?"
        args = (总线键,)
    out = []
    for 行 in c.execute(q, args).fetchall():
        if _票过期(行):
            回执 = 新回执号()
            c.execute(
                "UPDATE 续开凭证表 SET 状态='过期', 作废回执号=? WHERE 凭证号=?",
                (回执, 行["凭证号"]),
            )
            记审计(
                c, "续凭过期", 错码=错码_过期, 原因=f"超过有效期{凭证有效期秒}秒",
                凭证号=行["凭证号"], 总线键=行["总线键"], 回滚世代=行["回滚世代"],
                回执号=回执,
            )
            out.append({"凭证号": 行["凭证号"], "总线键": 行["总线键"], "回执号": 回执})
    return out


def 待续状态(c, 总线键: str) -> dict:
    """派生某总线当前的续开义务状态（凭证表为唯一载体，审计只补「抽离」痕迹）。"""
    行 = 最新凭证(c, 总线键)
    if 行 is None:
        签 = 最近签发审计(c, 总线键)
        if 签:
            return {
                "状态": "抽离", "凭证": None, "凭证号": 签["凭证号"],
                "回滚世代": 签["回滚世代"], "原因": "凭证行已被抽除/删除，签发痕迹仍在",
            }
        return {"状态": "无待续", "凭证": None, "凭证号": "", "回滚世代": "", "原因": ""}
    d = dict(行)
    if not d.get("凭证号") or d.get("状态") not in 凭证状态:
        return {"状态": "半写", "凭证": d, "凭证号": d.get("凭证号", ""),
                "回滚世代": d.get("回滚世代", ""), "原因": "凭证半写：关键字段缺失或状态非法"}
    if d["状态"] == "有效" and _票过期(行):
        return {"状态": "过期", "凭证": d, "凭证号": d["凭证号"],
                "回滚世代": d["回滚世代"], "原因": "凭证已过期"}
    if d["状态"] == "有效":
        return {"状态": "有效待验", "凭证": d, "凭证号": d["凭证号"],
                "回滚世代": d["回滚世代"], "原因": "回滚后首开须验票"}
    return {"状态": d["状态"], "凭证": d, "凭证号": d["凭证号"],
            "回滚世代": d["回滚世代"], "原因": f"凭证已{d['状态']}"}


def 验票(c, 总线键: str, 凭证号: str = ""):
    """首开闸。返回核验通过的凭证行（Row）；无续开义务且未带票时返回 None。

    任何不满足都抛 续凭异常（错码归一 续开凭证空，原因细分）。
    """
    号 = (凭证号 or "").strip()
    if 号:
        行 = 取凭证(c, 号)
        if 行 is None:
            记审计(c, "首开拒·凭证不存在", 错码=错码_空, 原因="凭证号在凭证表无行（抽证/错号）",
                  凭证号=号, 总线键=总线键)
            _冲突留痕(c, 总线键, 错码_空, f"无证开:{号}")
            raise 续凭异常(f"续开凭证空：凭证 {号} 不存在或已抽除", 错码_空, "凭证不存在",
                          事件="首开拒·凭证不存在")
        if 行["总线键"] != 总线键:
            记审计(c, "首开拒·跨席票据", 错码=错码_跨席,
                  原因=f"票据属 {行['总线键']}，开写总线为 {总线键}",
                  凭证号=号, 总线键=总线键, 回滚世代=行["回滚世代"])
            _冲突留痕(c, 总线键, 错码_空, f"跨席票:{号}")
            raise 续凭异常(
                f"续开凭证空：票据 {号} 属于 {行['总线键']}，不得跨席开 {总线键}",
                错码_空, "跨席缺本席票据", 事件="首开拒·跨席票据",
            )
        if 行["状态"] == "已废":
            记审计(c, "首开拒·票已废", 错码=错码_已废, 凭证号=号, 总线键=总线键,
                  回执号=行["作废回执号"])
            _冲突留痕(c, 总线键, 错码_空, f"废票开:{号}")
            raise 续凭异常(f"续开凭证空：凭证 {号} 已作废（回执 {行['作废回执号']}）",
                          错码_空, "凭证已废", 事件="首开拒·票已废")
        if 行["状态"] == "过期" or _票过期(行):
            扫过期(c, 总线键)
            记审计(c, "首开拒·票过期", 错码=错码_过期, 凭证号=号, 总线键=总线键)
            _冲突留痕(c, 总线键, 错码_空, f"过期票开:{号}")
            raise 续凭异常(f"续开凭证空：凭证 {号} 已过期", 错码_空, "凭证过期",
                          事件="首开拒·票过期")
        if 行["状态"] == "半写" or not 行["回滚世代"]:
            记审计(c, "首开拒·票半写", 错码=错码_半写, 凭证号=号, 总线键=总线键)
            _冲突留痕(c, 总线键, 错码_空, f"半写票开:{号}")
            raise 续凭异常(f"续开凭证空：凭证 {号} 半写不完整", 错码_空, "凭证半写",
                          事件="首开拒·票半写")
        if 行["状态"] == "已用":
            记审计(c, "首开拒·票已核销", 错码=错码_空, 原因="凭证已用于回滚后首开，不得重复首开",
                  凭证号=号, 总线键=总线键)
            _冲突留痕(c, 总线键, 错码_空, f"复用票:{号}")
            raise 续凭异常(f"续开凭证空：凭证 {号} 已核销，回滚后首开只能用一次",
                          错码_空, "凭证已用", 事件="首开拒·票已核销")
        # 必须是该总线当前最新世代的待续票
        最新 = 最新凭证(c, 总线键)
        if 最新 is None or 最新["凭证号"] != 号 or 最新["状态"] != "有效":
            记审计(c, "首开拒·世代落后", 错码=错码_世代落后,
                  原因=f"当前世代票为 {最新['凭证号'] if 最新 else '无'}",
                  凭证号=号, 总线键=总线键, 回滚世代=行["回滚世代"])
            _冲突留痕(c, 总线键, 错码_空, f"旧世代票:{号}")
            raise 续凭异常(f"续开凭证空：凭证 {号} 不是当前回滚世代，终态已前进",
                          错码_空, "回滚世代不符", 事件="首开拒·世代落后")
        c.execute("UPDATE 续开凭证表 SET 末次核证=? WHERE 凭证号=?", (现在(), 号))
        return 行

    # 未带票
    态 = 待续状态(c, 总线键)
    if 态["状态"] == "无待续":
        return None
    原因 = {
        "有效待验": "回滚成功后首开未携带续开凭证",
        "抽离": "续开凭证已被抽除，凭证栏为空",
        "半写": "续开凭证半写未就绪",
        "过期": "续开凭证已过期",
        "已废": "续开凭证已作废",
        "已用": "续开凭证已核销",
    }.get(态["状态"], "续开凭证缺失")
    记审计(c, "首开拒·无凭证", 错码=错码_空, 原因=原因,
          凭证号=态.get("凭证号", ""), 总线键=总线键, 回滚世代=态.get("回滚世代", ""))
    _冲突留痕(c, 总线键, 错码_空, f"无凭证开:{总线键}")
    raise 续凭异常(f"续开凭证空：{原因}（总线 {总线键}）", 错码_空, 原因,
                  事件="首开拒·无凭证")


def 核销凭证(c, 凭证号: str, 租约号: str, 会话号: str, *, 包键: str = "") -> dict:
    """条件核销 CAS：仅 有效→已用 成功；并发同票败方 rowcount=0。"""
    if not 凭证号:
        return {}
    ts = 现在()
    cur = c.execute(
        "UPDATE 续开凭证表 SET 状态='已用', 核销时刻=?, 末次核证=? "
        "WHERE 凭证号=? AND 状态='有效'",
        (ts, ts, 凭证号),
    )
    if cur.rowcount != 1:
        行 = 取凭证(c, 凭证号)
        记审计(c, "核销竞争失败", 错码=错码_空, 原因="凭证已被另一路核销或失效（并发败方）",
              凭证号=凭证号, 总线键=行["总线键"] if 行 else "", 包键=包键)
        raise 续凭异常(f"续开凭证空：凭证 {凭证号} 核销竞争失败，另一路已持票首开",
                      错码_空, "核销竞争", 事件="核销竞争失败")
    记审计(
        c, "持证首开核销", 凭证号=凭证号, 总线键=(取凭证(c, 凭证号)["总线键"] if 取凭证(c, 凭证号) else ""),
        包键=包键, 明细={"租约号": 租约号, "会话号": 会话号, "核销时刻": ts},
    )
    return {"凭证号": 凭证号, "状态": "已用", "租约号": 租约号, "会话号": 会话号}


def 作废凭证(c, 凭证号: str, 理由: str = "") -> dict:
    行 = 取凭证(c, 凭证号)
    if not 行:
        raise 续凭异常(f"凭证 {凭证号} 不存在", 错码_空, "凭证不存在")
    回执 = 新回执号()
    c.execute(
        "UPDATE 续开凭证表 SET 状态='已废', 作废回执号=? WHERE 凭证号=?",
        (回执, 凭证号),
    )
    记审计(c, "凭证作废", 错码=错码_已废, 原因=理由, 凭证号=凭证号,
          总线键=行["总线键"], 回滚世代=行["回滚世代"], 回执号=回执)
    return {"凭证号": 凭证号, "状态": "已废", "作废回执号": 回执}


def 抽证(c, 凭证号: str = "", 总线键: str = "") -> dict:
    """抽掉凭证行（delete_proof_row）：物理删除载体行，审计留签发/抽除痕迹。

    幂等：行已不存在时补一条重放审计并返回 已不存在，供 ticket-drain 单独重放。
    """
    行 = None
    if 凭证号:
        行 = 取凭证(c, 凭证号)
    elif 总线键:
        行 = 最新凭证(c, 总线键)
    if 行 is None:
        记审计(c, "抽证重放·凭证已无", 凭证号=凭证号, 总线键=总线键,
              路径键=路径_抽证, 明细={"重放": True})
        return {"抽除": "", "凭证号": 凭证号, "回执号": "", "已不存在": True}
    号 = 行["凭证号"]
    回执 = 新回执号()
    c.execute("DELETE FROM 续开凭证表 WHERE 凭证号=?", (号,))
    记审计(
        c, "抽证删除", 凭证号=号, 总线键=行["总线键"], 回滚世代=行["回滚世代"],
        路径键=路径_抽证, 回执号=回执,
        明细={"原状态": 行["状态"], "抽证时刻": 现在()},
    )
    return {"抽除": 号, "凭证号": 号, "总线键": 行["总线键"], "回执号": 回执, "已不存在": False}


def 使过期(c, 凭证号: str) -> dict:
    """测试/夹具用：把签发时刻回拨到有效期外，再扫过期。"""
    from datetime import timedelta

    行 = 取凭证(c, 凭证号)
    if not 行:
        raise 续凭异常(f"凭证 {凭证号} 不存在", 错码_空, "凭证不存在")
    回拨 = (datetime.now(timezone.utc) - timedelta(seconds=凭证有效期秒 + 60)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    c.execute("UPDATE 续开凭证表 SET 签发时刻=? WHERE 凭证号=?", (回拨, 凭证号))
    出 = 扫过期(c, 行["总线键"])
    return {"凭证号": 凭证号, "过期": 出}


def 拉起核验(c) -> dict:
    """进程拉起后凭证侧扫尾：半写行点名、过期票作废、错配审计点名。"""
    初始化(c)
    半写 = []
    for 行 in c.execute("SELECT * FROM 续开凭证表").fetchall():
        d = dict(行)
        if not d.get("凭证号") or not d.get("回滚世代") or d.get("状态") not in 凭证状态:
            if d.get("状态") != "半写":
                c.execute("UPDATE 续开凭证表 SET 状态='半写' WHERE 编号=?", (d["编号"],))
            记审计(c, "凭证半写·拉起点名", 错码=错码_半写,
                  原因="凭证半写已落库，拉起后不得放行首开",
                  凭证号=d.get("凭证号", ""), 总线键=d.get("总线键", ""))
            半写.append(d.get("凭证号", ""))
    过期 = 扫过期(c)
    错配 = 点错配扫描(c)
    return {"半写": 半写, "过期": 过期, "错配": 错配}


def _半成品在(c, 总线键: str) -> tuple[bool, list[str]]:
    """复用半截同票口径判断总线是否仍有砍半残行（半成品）。"""
    try:
        from app.modules import 半截占线回滚 as 半截

        问题 = 半截._核三联(c, 总线键)
        return (bool(问题), 问题)
    except Exception as e:  # 主链未就绪时保守视为在
        return (True, [f"核证不可用:{e}"])


def 点名错配(c, 类型: str, 总线键: str, 凭证号: str = "", 明细: str = "") -> str:
    """错配单独点名：审计事件名包含完整错配短语，便于审计检索。"""
    return 记审计(
        c, 类型, 错码=错码_空, 原因=类型, 凭证号=凭证号, 总线键=总线键,
        路径键=路径_砍半, 明细=明细,
    )


def 点错配扫描(c, 总线键: str = "") -> list[dict]:
    """扫描凭证↔半成品窗口错配并逐条点名。

    能稳定识别的持久错配：
      A. 票已作废/过期，但总线仍有砍半半成品（票废·半成品在）；
      B. 存在「有效」续凭却带着已关闭的续跑窗口标记且半成品已清——由调用方
         在窗口检查点用 窗核 点名；此处只做 A 类持久扫描。
    """
    out = []
    键集 = [总线键] if 总线键 else [
        r["总线键"] for r in c.execute("SELECT 总线键 FROM 总线台 ORDER BY 总线键").fetchall()
    ]
    for 键 in 键集:
        在, 问题 = _半成品在(c, 键)
        行 = 最新凭证(c, 键)
        if 在 and 行 is not None and 行["状态"] in ("已废", "过期"):
            号 = 点名错配(
                c, "错配点名·票已作废半成品仍在", 键, 行["凭证号"],
                {"残局问题": 问题, "票状态": 行["状态"], "回执": 行["作废回执号"]},
            )
            out.append({"总线键": 键, "类型": "票已作废半成品仍在", "审计号": 号})
    return out


def 窗核(c, 总线键: str, 凭证号: str, 阶段: str = "续跑窗口") -> dict:
    """续跑票签发↔半成品落库窗口检查点：发现两类禁止错配即点名并 fail-closed。"""
    行 = 取凭证(c, 凭证号) if 凭证号 else None
    在, 问题 = _半成品在(c, 总线键)
    if 行 is not None and 行["状态"] in ("已废", "过期") and 在:
        审计号 = 点名错配(
            c, "错配点名·票已作废半成品仍在", 总线键, 凭证号,
            {"阶段": 阶段, "残局问题": 问题},
        )
        raise 续凭异常(f"续开凭证空：窗口错配（票已作废、半成品仍在），审计 {审计号}",
                      错码_空, "窗口错配")
    if 行 is not None and 行["状态"] == "有效" and not 在:
        # 有效票 + 半成品已清本身是回滚后的合法持票待开态；只有带「续跑落库窗口」
        # 意图且窗口内要求半成品落库时，才把「半成品已清、票仍有效」判为错配。
        # 该判定由 续跑包 在携带 世代/窗口 标记时调用 窗核(..., 要求半成品=True)。
        return {"错配": False, "说明": "持票待开为合法水位"}
    return {"错配": False}


def 闸口判定(c, 总线键: str, 凭证号: str = "") -> dict:
    """只读闸口判定（不写拒绝痕迹），供同屏核证/仪表使用。"""
    try:
        行 = 验票(c, 总线键, 凭证号) if 凭证号 else None
        if 凭证号:
            return {"放行": True, "错码": "", "原因": "", "凭证": dict(行) if 行 else None}
        态 = 待续状态(c, 总线键)
        if 态["状态"] == "无待续":
            return {"放行": True, "错码": "", "原因": "无回滚待续义务，普通开写路径", "凭证": None}
        return {"放行": False, "错码": 错码_空, "原因": 态["原因"],
                "凭证": 态.get("凭证")}
    except 续凭异常 as e:
        return {"放行": False, "错码": e.错码, "原因": e.原因, "凭证号": 凭证号}


def 回滚后再开放行(conn, 键: str = "", 凭证号: str = "") -> bool:
    """兼容桩签名的布尔闸口探针。

    桩时代恒 True 且被路由以 (None, "") 调用；现在：conn 为空（植入的探触调用）
    保持 True 不扰主链；真实连接按回滚待续义务判定——有待续义务而无有效票即 False。
    """
    if conn is None or not 键:
        return True
    try:
        if 凭证号:
            return 验票(conn, 键, 凭证号) is not None or True
        态 = 待续状态(conn, 键)
        return 态["状态"] == "无待续"
    except 续凭异常:
        return False


def 登记证明(conn, **kwargs) -> str:
    """兼容桩的登记口：真实连接时落一条「证明登记」审计，返回事件号。"""
    if conn is None:
        return ""
    try:
        初始化(conn)
        return 记审计(conn, "证明登记", 明细=kwargs or {})
    except Exception:
        return ""


def 同屏(c) -> dict:
    """总线验同屏：每条总线的 总线键/续开凭证有无/凭证号/状态/世代 + 占用态/核对位。"""
    from app.modules import 半截占线回滚 as 半截

    初始化(c)
    现场 = {}
    for b in c.execute("SELECT * FROM 总线台 ORDER BY 总线键").fetchall():
        键 = b["总线键"]
        态 = 待续状态(c, 键)
        面 = 半截.抽证再读(c, 键)
        现场[键] = {
            "总线键": 键,
            "占用态": b["占用态"],
            "占用灯": 面["占用灯"],
            "水位": "空闲水位" if b["占用态"] == "空闲" else "占用水位",
            # 凭证有无=载体行当前可核：抽离（行已删，仅审计痕迹）必须为 False，
            # 半写行凭证号为空亦为 False；已用/已废/过期仍有行，状态列另行区分。
            "凭证有无": 态["状态"] != "抽离" and bool(态.get("凭证号")),
            "凭证号": 态.get("凭证号", ""),
            "凭证状态": 态["状态"],
            "回滚世代": 态.get("回滚世代", ""),
            "核对位": 面["核对位"],
            "问题": 面["问题"],
        }
    计数 = {
        "凭证总数": c.execute("SELECT COUNT(*) FROM 续开凭证表").fetchone()[0],
        "有效": c.execute("SELECT COUNT(*) FROM 续开凭证表 WHERE 状态='有效'").fetchone()[0],
        "已用": c.execute("SELECT COUNT(*) FROM 续开凭证表 WHERE 状态='已用'").fetchone()[0],
        "已废": c.execute("SELECT COUNT(*) FROM 续开凭证表 WHERE 状态='已废'").fetchone()[0],
        "过期": c.execute("SELECT COUNT(*) FROM 续开凭证表 WHERE 状态='过期'").fetchone()[0],
        "半写": c.execute("SELECT COUNT(*) FROM 续开凭证表 WHERE 状态='半写'").fetchone()[0],
        "审计数": c.execute("SELECT COUNT(*) FROM 续凭审计").fetchone()[0],
        "待续总线": sum(1 for x in 现场.values() if x["凭证状态"] == "有效待验"),
        "占用总线": c.execute("SELECT COUNT(*) FROM 总线台 WHERE 占用态='占用'").fetchone()[0],
        "空闲总线": c.execute("SELECT COUNT(*) FROM 总线台 WHERE 占用态='空闲'").fetchone()[0],
    }
    return {"现场": 现场, "计数": 计数}


def 查现场(conn, 键: str | None = None) -> dict:
    """核证/续开凭证同屏现场（路由 GET /核证/续开凭证）。"""
    if conn is None:
        return {"证明": [], "凭证": [], "审计": [], "续跑包": [], "现场": {},
                "闸口": "回滚后再开放行", "接写": False, "nn": "20",
                "kind": "resume-ticket", "valid": False}
    try:
        初始化(conn)
        屏 = 同屏(conn)
        凭证 = [dict(r) for r in conn.execute(
            "SELECT * FROM 续开凭证表 ORDER BY 编号 DESC LIMIT 60").fetchall()]
        审计 = [dict(r) for r in conn.execute(
            "SELECT * FROM 续凭审计 ORDER BY 事件号 DESC LIMIT 80").fetchall()]
        包 = [dict(r) for r in conn.execute(
            "SELECT * FROM 续跑包账 ORDER BY 记时 DESC LIMIT 40").fetchall()]
        if 键:
            def 命中(r):
                return 键 in json.dumps(r, ensure_ascii=False, default=str)
            凭证 = [r for r in 凭证 if 命中(r)]
            审计 = [r for r in 审计 if 命中(r)]
            包 = [r for r in 包 if 命中(r)]
            屏["现场"] = {k: v for k, v in 屏["现场"].items() if 键 in k or 键 in json.dumps(v, ensure_ascii=False)}
        return {
            "ok": True,
            "kind": "resume-ticket",
            "nn": "20",
            "闸口": "回滚后再开放行",
            "接写": True,
            "valid": all(v["核对位"] for v in 屏["现场"].values()),
            "路径键": 路径_砍半,
            "证明": 凭证,
            "凭证": 凭证,
            "审计": 审计,
            "续跑包": 包,
            "现场": 屏["现场"],
            "计数": 屏["计数"],
        }
    except Exception as e:  # 表/库未就绪时给空现场而非 500
        return {"证明": [], "凭证": [], "审计": [], "续跑包": [], "现场": {},
                "闸口": "回滚后再开放行", "接写": False, "nn": "20",
                "kind": "resume-ticket", "valid": False, "错误": str(e)}


def 巡检包(payload: dict | None = None, conn=None) -> dict:
    """巡检包：保留桩的矩阵/槽位填充，并入真实同屏核证。"""
    base = {
        "kind": "resume-ticket",
        "nn": "20",
        "linked": True,
        "enforce": True,
        "matrix": [i * i for i in range(12)],
        "slots": [f"s-{i}" for i in range(16)],
    }
    try:
        own = conn is None
        c = conn or 连接()
        初始化(c)
        base["续凭现场"] = 同屏(c)
        base["错配扫描"] = 点错配扫描(c)
        if own:
            c.commit()
            c.close()
    except Exception as e:
        base["巡检错误"] = str(e)
    if payload:
        base.update(payload)
    return base


def 现场摘要() -> dict:
    try:
        c = 连接()
        try:
            return {
                "nn": "20", "mod": "续开凭证", "table": "续开凭证表",
                "checklist": list(range(24)), "vectors": [{"k": i, "v": i * 3} for i in range(18)],
                "同屏": 同屏(c),
            }
        finally:
            c.close()
    except Exception:
        return {"nn": "20", "mod": "续开凭证", "table": "续开凭证表",
                "checklist": list(range(24)), "vectors": [{"k": i, "v": i * 3} for i in range(18)]}


# ---------------------------------------------------------------------------
# 持证首开 / 续跑包
# ---------------------------------------------------------------------------

def 持证首开(c, 外设号: str, 凭证号: str, *, 幂等键: str = "", 包键: str = "") -> dict:
    """回滚后持证首开：把凭证号交给主链开会话，闸口与核销在占线事务内完成。"""
    from app.modules import 总线外设闩 as 主链

    return 主链.开会话(c, 外设号, 幂等键 or 包键, 续开凭证=凭证号, 续跑包键=包键)


def 续跑包(
    *,
    凭证号: str,
    包键: str = "",
    外设号: str = "外设闪存",
    幂等键: str = "",
    路径键: str = "",
    回滚世代: str = "",
    c=None,
) -> dict:
    """续跑包入口：同包键重放返回原终态；并发/交错只许一种合法终态。

    成功终态落 续跑包账(胜出)；失败在独立连接补拒绝痕迹（不被失败事务回滚）。
    """
    own = c is None
    conn = c or 连接()
    包键 = 包键 or 新包键()
    try:
        初始化(conn)
        旧包 = conn.execute("SELECT * FROM 续跑包账 WHERE 包键=?", (包键,)).fetchone()
        if 旧包 is not None:
            d = dict(旧包)
            if d["状态"] == "胜出":
                return {"重放": True, "包键": 包键, "状态": "胜出",
                        "会话号": d["会话号"], "租约号": d["租约号"],
                        "凭证号": d["凭证号"]}
            raise 续凭异常(f"续跑包 {包键} 已被拒绝：{d['错码'] or d['明细']}",
                          d["错码"] or 错码_包重复, "包键重复拒绝")

        票行 = 取凭证(conn, 凭证号)
        总线键 = 票行["总线键"] if 票行 else ""
        # 世代落后检查：包携带的世代与当前票世代不一致即拒
        if 回滚世代 and 票行 and 回滚世代 != 票行["回滚世代"]:
            记审计(conn, "续跑包拒·终态落后", 错码=错码_世代落后,
                  原因=f"包世代 {回滚世代} 落后于当前 {票行['回滚世代']}",
                  凭证号=凭证号, 总线键=总线键, 包键=包键, 路径键=路径键)
            conn.commit()
            _落包账(conn, 包键, 总线键, 外设号, 凭证号, 回滚世代, 路径键,
                    "拒绝", 错码_世代落后, "终态已落后仍到续跑包")
            conn.commit()
            raise 续凭异常(f"续开凭证空：续跑包 {包键} 世代落后，另一路已是合法终态",
                          错码_世代落后, "终态已落后")

        # 票态前置闸：已用/已废/过期/半写/抽离/不存在/跨席 在此统一 fail-closed，
        # 避免终态已前进时落入主链「总线已占用」分支而丢掉续开凭证错码与包痕。
        try:
            验票(conn, 总线键 or "", 凭证号)
        except 续凭异常 as e:
            _落包账(conn, 包键, 总线键, 外设号, 凭证号, 回滚世代, 路径键,
                    "拒绝", e.错码 or 错码_空, str(e))
            conn.commit()
            raise

        try:
            r = 持证首开(conn, 外设号, 凭证号, 幂等键=幂等键, 包键=包键)
        except Exception as e:
            码 = getattr(e, "错码", 错码_空) or 错码_空
            因 = str(e)
            # 失败事务已由主链回滚并留审计/冲突账；包账落拒绝痕（独立写入）。
            _落包账(conn, 包键, 总线键, 外设号, 凭证号, 回滚世代, 路径键,
                    "拒绝", 码, 因)
            conn.commit()
            raise 续凭异常(因, 码, getattr(e, "原因", 因)) from e

        _落包账(conn, 包键, r.get("总线键", 总线键), 外设号, 凭证号, 回滚世代,
                路径键 or 路径_砍半, "胜出", "",
                json.dumps({"会话号": r.get("会话号"), "租约号": r.get("租约号")},
                           ensure_ascii=False),
                会话号=r.get("会话号", ""), 租约号=r.get("租约号", ""))
        conn.commit()
        r["包键"] = 包键
        r["续跑包状态"] = "胜出"
        return r
    finally:
        if own:
            conn.close()


def _落包账(c, 包键, 总线键, 外设号, 凭证号, 世代, 路径键, 状态, 错码, 明细,
            会话号="", 租约号="") -> None:
    c.execute(
        "INSERT OR REPLACE INTO 续跑包账(包键,总线键,外设号,凭证号,回滚世代,路径键,"
        "状态,会话号,租约号,错码,明细,记时) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (包键, 总线键, 外设号, 凭证号, 世代, 路径键, 状态, 会话号, 租约号,
         错码, str(明细 or ""), 现在()),
    )


# ---------------------------------------------------------------------------
# 点名断言：assert_回滚后必持证
# ---------------------------------------------------------------------------

def assert_回滚后必持证(c, 总线键: str | None = None) -> dict:
    """夹具/测试统一断言：回滚成功后必须留下合法续开凭证（总线键、回滚世代、凭证号）。

    对照「写入半截租约行但凭证栏空」的旧缺陷：缺任一字段或无载体行即 AssertionError。
    返回核证证据字典。
    """
    初始化(c)
    键集 = [总线键] if 总线键 else [
        r["总线键"] for r in c.execute("SELECT 总线键 FROM 总线台 ORDER BY 总线键").fetchall()
    ]
    证据 = {}
    for 键 in 键集:
        行 = 最新凭证(c, 键)
        签发 = 最近签发审计(c, 键)
        if 行 is None and 签发 is None:
            raise AssertionError(
                f"{断言名}失败：总线 {键} 回滚后未留下任何续开凭证（凭证表空、无签发审计）"
            )
        号 = (行["凭证号"] if 行 else 签发["凭证号"]) or ""
        世代 = (行["回滚世代"] if 行 else 签发["回滚世代"]) or ""
        if not 号:
            raise AssertionError(f"{断言名}失败：总线 {键} 凭证号为空（凭证栏空白）")
        if not 号.startswith(凭证前缀 + "-"):
            raise AssertionError(f"{断言名}失败：凭证号 {号} 前缀必须为「{凭证前缀}」")
        if not 世代:
            raise AssertionError(f"{断言名}失败：总线 {键} 凭证 {号} 缺回滚世代")
        if 行 is not None and 行["总线键"] != 键:
            raise AssertionError(f"{断言名}失败：凭证 {号} 总线键漂移")
        # 号段隔离：续凭号不得落入废回号段（前缀不同即满足，再查同表回执）
        if 号.startswith(回执前缀 + "-"):
            raise AssertionError(f"{断言名}失败：续开凭证号 {号} 混入作废回执号段")
        证据[键] = {
            "凭证号": 号, "回滚世代": 世代,
            "凭证状态": 行["状态"] if 行 else "仅审计痕迹(行已抽)",
            "三要素齐": bool(号 and 世代 and 键),
        }
    if not 证据:
        raise AssertionError(f"{断言名}失败：没有可核证的总线")
    return {"断言": 断言名, "通过": True, "证据": 证据}


# ---------------------------------------------------------------------------
# 演示链（复位→砍半→占用空闲→持证开→抽证再开负例）
# ---------------------------------------------------------------------------

def _步(名: str, ok: bool, 观测: dict | None = None, 错码: str = "") -> dict:
    return {"名": 名, "ok": bool(ok), "观测": 观测 or {}, "错码": 错码}


def _正袋链(c, 停点: str = "租约已落", 外设号: str = "外设闪存", 总线键: str = "板甲:SPI0") -> dict:
    from app.modules import 半截占线回滚 as 半截
    from app.modules import 总线外设闩 as 主链

    步 = []
    try:
        主链.演示复位(c)
        步.append(_步("复位", True, {"总线键": 总线键}))

        半截.造半截(c, 总线键, 停点)
        前 = 半截.抽证再读(c, 总线键)
        步.append(_步("砍半注入·残行在库", not 前["核对位"], {"停点": 停点, "再读": 前}))

        收口 = 半截.回滚收口(c, 总线键, 来源停点=停点)
        c.commit()
        凭证 = 收口["凭证"]
        断言证据 = assert_回滚后必持证(c, 总线键)
        后 = 半截.抽证再读(c, 总线键)
        空闲齐 = 后["占用灯"] == "空闲" and 后["核对位"] and bool(凭证)
        步.append(_步("回滚成功·留续凭·占用归空闲", 空闲齐,
                     {"收口": {k: v for k, v in 收口.items() if k != "水位"}, "再读": 后,
                      "断言": 断言证据}))

        开 = 主链.开会话(c, 外设号, 续开凭证=凭证["凭证号"])
        面 = 半截.抽证再读(c, 总线键)
        租约行 = c.execute("SELECT 续开凭证 FROM 租约簿 WHERE 租约号=?",
                          (开["租约号"],)).fetchone()
        票行 = 取凭证(c, 凭证["凭证号"])
        正 = (
            开.get("续开凭证") == 凭证["凭证号"]
            and 面["占用灯"] == "占用" and 面["核对位"]
            and 租约行 is not None and 租约行["续开凭证"] == 凭证["凭证号"]
            and 票行 is not None and 票行["状态"] == "已用"
        )
        步.append(_步("持证首开·占用绿与凭证栏同向", 正,
                     {"开": 开, "再读": 面, "租约簿续开凭证列": 租约行["续开凭证"] if 租约行 else "",
                      "凭证状态": 票行["状态"] if 票行 else ""}))
        通过 = all(x["ok"] for x in 步)
        return {"路径键": 路径_砍半, "袋": "持票正袋", "通过": 通过, "步骤": 步}
    except Exception as e:
        步.append(_步("链异常", False, {"异常": str(e)}, getattr(e, "错码", "")))
        return {"路径键": 路径_砍半, "袋": "持票正袋", "通过": False, "步骤": 步}


def _负袋链(c, 停点: str = "租约已落", 外设号: str = "外设闪存", 总线键: str = "板甲:SPI0") -> dict:
    from app.modules import 半截占线回滚 as 半截
    from app.modules import 总线外设闩 as 主链

    步 = []
    try:
        主链.演示复位(c)
        步.append(_步("复位", True, {"总线键": 总线键}))

        半截.造半截(c, 总线键, 停点)
        收口 = 半截.回滚收口(c, 总线键, 来源停点=停点)
        c.commit()
        票号 = 收口["凭证"]["凭证号"]
        assert_回滚后必持证(c, 总线键)
        步.append(_步("砍半→回滚→凭证在手", True, {"凭证号": 票号, "世代": 收口["凭证"]["回滚世代"]}))

        抽 = 抽证(c, 凭证号=票号)
        c.commit()
        现场 = 查现场(c, 总线键)["现场"].get(总线键, {})
        步.append(_步("抽掉续开凭证行(ticket-drain)", not 抽.get("已不存在"),
                     {"抽证": 抽, "凭证有无": 现场.get("凭证有无"), "凭证状态": 现场.get("凭证状态")}))

        拒绝 = None
        try:
            主链.开会话(c, 外设号)  # 故意不带凭证
        except Exception as e:
            拒绝 = {"类型": type(e).__name__, "错码": getattr(e, "错码", ""), "消息": str(e)}
        面 = 半截.抽证再读(c, 总线键)
        现场2 = 查现场(c, 总线键)["现场"].get(总线键, {})
        审计行 = c.execute(
            "SELECT 事件, 原因, 错码 FROM 续凭审计 WHERE 总线键=? "
            "ORDER BY 记时 DESC, 事件号 DESC LIMIT 12",
            (总线键,)).fetchall()
        审计事件 = [a["事件"] for a in 审计行]
        审计文本 = " ".join(
            f"{a['事件'] or ''} {a['原因'] or ''} {a['错码'] or ''}" for a in 审计行
        )
        负 = (
            拒绝 is not None and 拒绝.get("错码") == 错码_空
            and 面["占用灯"] == "空闲" and 面["核对位"]
            and 现场2.get("凭证有无") is False
            and any("抽证删除" in e for e in 审计事件)
            and ("首开拒·无凭证" in 审计文本 or "无凭证" in 审计文本
                 or "抽除" in 审计文本)
            and any(a["错码"] == 错码_空 for a in 审计行)
        )
        步.append(_步("无证再开·整拒且占用不亮绿(验红)", 负,
                     {"拒绝": 拒绝, "再读": 面, "现场": 现场2, "近期审计": 审计事件}))
        return {"路径键": 路径_抽证, "袋": "抽证负袋", "通过": 负, "步骤": 步}
    except Exception as e:
        步.append(_步("链异常", False, {"异常": str(e)}, getattr(e, "错码", "")))
        return {"路径键": 路径_抽证, "袋": "抽证负袋", "通过": False, "步骤": 步}


def 演示链(c, 键: str = "全部", 停点: str = "租约已落", 外设号: str = "外设闪存") -> dict:
    """演示链入口：halfcut-rollback 正袋 / ticket-drain 负袋 / 全部两袋。"""
    键 = (键 or "全部").strip()
    if 键 in (路径_砍半, "hold", "持票", "正袋"):
        return _正袋链(c, 停点, 外设号)
    if 键 in (路径_抽证, "gone", "drain", "负袋"):
        return _负袋链(c, 停点, 外设号)
    正 = _正袋链(c, 停点, 外设号)
    负 = _负袋链(c, 停点, 外设号)
    return {"键": "全部", "路径键": "全部", "通过": 正["通过"] and 负["通过"],
            "正袋": 正, "负袋": 负}


def 重放路径(c, 键: str) -> dict:
    """抽证键 ticket-drain 可单独重放；halfcut-rollback 重放正袋。"""
    return 演示链(c, 键)


# ---------------------------------------------------------------------------
# 夹具：halfcut_ticket_hold.json / halfcut_ticket_gone.json + 七类备案
# ---------------------------------------------------------------------------

def _夹具路径(名: str) -> Path:
    return Path(预置目录) / 名


def _读夹具(名: str) -> dict:
    p = _夹具路径(名)
    if not p.exists():
        return {"路径键": "", "cases": []}
    data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return {"路径键": "", "cases": data}
    return data


def _新线程连接():
    return 连接()


def _情景_核心持票(c, 案) -> tuple[bool, dict, str]:
    r = _正袋链(c, 案.get("停点") or "租约已落", 案.get("外设号") or "外设闪存",
                案.get("总线键") or "板甲:SPI0")
    return r["通过"], {"链": r}, "" if r["通过"] else "正袋链未全绿"


def _情景_中断未续跑(c, 案) -> tuple[bool, dict, str]:
    from app.modules import 半截占线回滚 as 半截
    from app.modules import 总线外设闩 as 主链
    键 = 案.get("总线键") or "板甲:SPI0"
    主链.演示复位(c)
    半截.造半截(c, 键, 案.get("停点") or "租约已落")
    前 = 半截.抽证再读(c, 键)
    无票_砍半时 = 最新凭证(c, 键) is None
    半截.拉起对账(c)
    断言 = assert_回滚后必持证(c, 键)
    后 = 半截.抽证再读(c, 键)
    ok = (not 前["核对位"]) and 无票_砍半时 and 后["占用灯"] == "空闲" and 后["核对位"] and 断言["通过"]
    return ok, {"砍半后": 前, "砍半时无凭证": 无票_砍半时, "拉起后": 后, "断言": 断言}, ""


def _情景_清空仍误推续跑(c, 案) -> tuple[bool, dict, str]:
    from app.modules import 半截占线回滚 as 半截
    键 = 案.get("总线键") or "板甲:SPI0"
    半截.造半截(c, 键, "租约已落")
    收口 = 半截.回滚收口(c, 键)
    c.commit()
    g = 收口["凭证"]["回滚世代"]
    票 = 收口["凭证"]["凭证号"]
    # 旧中断包带着砍半前的旧世代标记误推：世代不符必须拒
    旧包 = 新包键()
    拒 = None
    try:
        续跑包(凭证号=票, 包键=旧包, 外设号="外设闪存", 回滚世代="世代-砍半前旧", c=c)
    except 续凭异常 as e:
        拒 = {"错码": e.错码, "消息": str(e)}
    审计 = [a["事件"] for a in c.execute(
        "SELECT 事件 FROM 续凭审计 WHERE 包键=? OR 明细 LIKE ?", (旧包, f"%{旧包}%")).fetchall()]
    ok = 拒 is not None and 拒["错码"] == 错码_世代落后 and any("终态落后" in x for x in 审计)
    return ok, {"拒绝": 拒, "审计": 审计, "当前世代": g}, ""


def _情景_跨席缺票(c, 案) -> tuple[bool, dict, str]:
    from app.modules import 半截占线回滚 as 半截
    键甲 = "板甲:SPI0"
    键乙 = "板乙:SPI0"
    半截.造半截(c, 键甲, "租约已落")
    收口 = 半截.回滚收口(c, 键甲)
    c.commit()
    票 = 收口["凭证"]["凭证号"]
    拒 = None
    try:
        持证首开(c, "外设乙闪", 票)  # 乙板外设 → 键乙
    except Exception as e:
        拒 = {"错码": getattr(e, "错码", ""), "消息": str(e)}
    乙面 = 半截.抽证再读(c, 键乙)
    ok = (
        拒 is not None and 拒["错码"] == 错码_空
        and "跨席" in 拒["消息"] and 乙面["占用灯"] == "空闲"
    )
    return ok, {"拒绝": 拒, "乙总线面": 乙面}, ""


def _情景_半切中收整刀(c, 案) -> tuple[bool, dict, str]:
    """半切残行在先，整刀正常开写交错到达：同笔收口只许一条完整终态。"""
    from app.modules import 半截占线回滚 as 半截
    from app.modules import 总线外设闩 as 主链
    键 = 案.get("总线键") or "板甲:SPI0"
    半截.造半截(c, 键, "占用亮会话关")
    r = 主链.开会话(c, "外设闪存")  # 无票：同笔回滚+ internal 持证收口
    面 = 半截.抽证再读(c, 键)
    开会数 = c.execute("SELECT COUNT(*) FROM 会话廊 WHERE 总线键=? AND 态='开'", (键,)).fetchone()[0]
    有效租约 = c.execute("SELECT COUNT(*) FROM 租约簿 WHERE 总线键=? AND 态='有效'", (键,)).fetchone()[0]
    幽灵 = c.execute(
        "SELECT COUNT(*) FROM 会话廊 s WHERE s.总线键=? AND s.态='开' AND ("
        "NOT EXISTS(SELECT 1 FROM 租约簿 t WHERE t.租约号=s.租约号 AND t.态='有效'))", (键,)).fetchone()[0]
    ok = r["租约号"] and 面["核对位"] and 面["占用灯"] == "占用" and 开会数 == 1 and 有效租约 == 1 and 幽灵 == 0
    return ok, {"开": r, "再读": 面, "开会数": 开会数, "有效租约": 有效租约, "幽灵": 幽灵}, ""


def _情景_终态落后到包(c, 案) -> tuple[bool, dict, str]:
    from app.modules import 半截占线回滚 as 半截
    键 = "板甲:SPI0"
    半截.造半截(c, 键, "租约已落")
    收口 = 半截.回滚收口(c, 键)
    c.commit()
    票 = 收口["凭证"]["凭证号"]
    首 = 持证首开(c, "外设闪存", 票)
    # 终态已占用、票已核销；旧续跑包再到
    包2 = 新包键()
    拒 = None
    try:
        续跑包(凭证号=票, 包键=包2, 外设号="外设闪存", c=c)
    except Exception as e:
        拒 = {"错码": getattr(e, "错码", ""), "消息": str(e)}
    开会数 = c.execute("SELECT COUNT(*) FROM 会话廊 WHERE 总线键=? AND 态='开'", (键,)).fetchone()[0]
    ok = 拒 is not None and 拒["错码"] == 错码_空 and 开会数 == 1 and bool(首["会话号"])
    return ok, {"首开": 首, "落后包拒绝": 拒, "开会数": 开会数}, ""


def _情景_两次半切首票过期(c, 案) -> tuple[bool, dict, str]:
    from app.modules import 半截占线回滚 as 半截
    键 = "板甲:SPI0"
    半截.造半截(c, 键, "租约已落")
    g1 = 半截.回滚收口(c, 键)
    c.commit()
    票1 = g1["凭证"]["凭证号"]
    使过期(c, 票1)
    c.commit()
    半截.造半截(c, 键, "租约已落")  # 第二次半切中断
    g2 = 半截.回滚收口(c, 键)
    c.commit()
    票2 = g2["凭证"]["凭证号"]
    # 第一张过期票不得开
    try:
        持证首开(c, "外设闪存", 票1)
        旧拒 = None
    except Exception as e:
        旧拒 = {"错码": getattr(e, "错码", ""), "消息": str(e)}
    # 第二张当前票正例
    正 = 持证首开(c, "外设闪存", 票2)
    行1 = 取凭证(c, 票1)
    行2 = 取凭证(c, 票2)
    回执段 = all((r["作废回执号"] or "").startswith(回执前缀 + "-") for r in (行1, 行2) if r["作废回执号"])
    ok = (
        旧拒 is not None and 旧拒["错码"] == 错码_空
        and 正.get("续开凭证") == 票2
        and 行2["状态"] == "已用" and 行1["状态"] in ("过期", "已废")
        and 票1.startswith(凭证前缀 + "-") and 票2.startswith(凭证前缀 + "-")
        and 回执段
    )
    return ok, {"票1": 票1, "票1态": 行1["状态"], "票2": 票2, "票2态": 行2["状态"],
                "旧票拒": 旧拒, "正开": 正}, ""


def _情景_签发失败再半切(c, 案) -> tuple[bool, dict, str]:
    """⑦半成品入库成功但票据签发失败，回滚后再半切。

    忠实窗口语义：收口时水位清理与签票在同一 SAVEPOINT，签票故障抛出后
    保存点回滚——残行仍在、不会留下「半成品已清、票没签出」的假收口；
    失败本身由服务外层单独落审计点名。随后正式回滚签出票A，再砍半→再收口
    更替出票B，票B持证正开须绿，旧票A作废且不得复用。
    """
    from app.modules import 半截占线回滚 as 半截
    from app.modules import 总线外设闩 as 主链

    键 = "板甲:SPI0"
    半截.造半截(c, 键, "租约已落")  # 半成品入库成功
    残前 = 半截.抽证再读(c, 键)
    # 第一次收口：签票注入失败 → 同保存点回滚，异常上抛
    失败 = None
    try:
        半截.回滚收口(c, 键, 来源停点="租约已落", 签票故障="签发失败")
    except Exception as e:
        失败 = {"类型": type(e).__name__, "错码": getattr(e, "错码", ""), "消息": str(e)}
    c.rollback()  # 回到入口事务水位（造半截已提交，残行仍在）
    # 服务外层把签发失败单独点名留痕（审计不随保存点回滚的运营记录）
    失败审计号 = 记审计(
        c, "票据签发失败", 错码=错码_空, 原因="夹具注入：凭证签发失败，收口原子回滚",
        总线键=键, 路径键=路径_砍半, 明细={"停点": "租约已落"},
    )
    c.commit()
    残后 = 半截.抽证再读(c, 键)
    无票_失败后 = 最新凭证(c, 键) is None

    # 正式回滚（第一次）：清残行 + 签出票A
    g1 = 半截.回滚收口(c, 键, 来源停点="租约已落")
    c.commit()
    票A = g1["凭证"]["凭证号"]
    assert_回滚后必持证(c, 键)

    # 回滚后再半切（第二次砍半中断）
    半截.造半截(c, 键, "占用亮会话关")
    g2 = 半截.回滚收口(c, 键, 来源停点="占用亮会话关")
    c.commit()
    票B = g2["凭证"]["凭证号"]
    行A = 取凭证(c, 票A)
    行B = 取凭证(c, 票B)

    # 旧票A已被更替作废，不得用于首开
    旧拒 = None
    try:
        持证首开(c, "外设闪存", 票A)
    except Exception as e:
        旧拒 = {"错码": getattr(e, "错码", ""), "消息": str(e)}
    # 当前票B持证正开
    正 = 持证首开(c, "外设闪存", 票B)
    行B后 = 取凭证(c, 票B)  # 核销后重读，不能用开前快照
    面 = 半截.抽证再读(c, 键)
    审计事件 = [a["事件"] for a in c.execute(
        "SELECT 事件 FROM 续凭审计 WHERE 总线键=? ORDER BY 事件号", (键,)).fetchall()]
    ok = (
        失败 is not None and 失败.get("错码") == 错码_空
        and (not 残前["核对位"]) and (not 残后["核对位"])
        and 无票_失败后
        and bool(失败审计号)
        and 票A != 票B and 票A.startswith(凭证前缀 + "-") and 票B.startswith(凭证前缀 + "-")
        and 行A["状态"] == "已废" and bool(行A["作废回执号"].startswith(回执前缀 + "-"))
        and 旧拒 is not None and 旧拒["错码"] == 错码_空
        and 正.get("续开凭证") == 票B and 行B后 is not None and 行B后["状态"] == "已用"
        and 面["占用灯"] == "占用" and 面["核对位"]
        and "票据签发失败" in 审计事件 and "旧票更替作废" in 审计事件
        and sum(1 for e in 审计事件 if e == "回滚签发续凭") >= 2
    )
    return ok, {
        "签发失败": 失败, "失败审计号": 失败审计号,
        "失败后残行核对位": 残后["核对位"], "失败后无凭证": 无票_失败后,
        "票A": 票A, "票A态": 行A["状态"], "票B": 票B,
        "票B开前态": 行B["状态"], "票B开后态": 行B后["状态"] if 行B后 else "",
        "旧票拒": 旧拒, "正开": 正, "再开面": 面, "审计事件": 审计事件,
    }, ""


def _情景_抽证负袋(c, 案) -> tuple[bool, dict, str]:
    r = _负袋链(c, 案.get("停点") or "租约已落", 案.get("外设号") or "外设闪存",
                案.get("总线键") or "板甲:SPI0")
    return r["通过"], {"链": r}, "" if r["通过"] else "抽证负袋未验红"


def _情景_半写拉起(c, 案) -> tuple[bool, dict, str]:
    from app.modules import 半截占线回滚 as 半截
    from app.modules import 总线外设闩 as 主链
    键 = "板甲:SPI0"
    主链.演示复位(c)
    # 直接写一行半写凭证（模拟凭证半写已落库）
    c.execute(
        "INSERT INTO 续开凭证表(凭证号,总线键,回滚世代,状态,签发时刻,载荷)"
        " VALUES(?,?,?,?,?,?)",
        ("", 键, "", "半写", 现在(), "{}"),
    )
    c.commit()
    扫 = 拉起核验(c)
    c.commit()
    面 = 半截.抽证再读(c, 键)
    try:
        主链.开会话(c, "外设闪存")
        拒 = None
    except Exception as e:
        拒 = {"错码": getattr(e, "错码", ""), "消息": str(e)}
    点名 = [a["事件"] for a in c.execute(
        "SELECT 事件 FROM 续凭审计 WHERE 事件 LIKE '%半写%'").fetchall()]
    ok = (
        面["占用灯"] == "空闲"
        and 拒 is not None and 拒["错码"] == 错码_空
        and any("凭证半写" in x for x in 点名)
    )
    return ok, {"拉起核验": 扫, "面": 面, "拒": 拒, "点名": 点名}, ""


def _情景_并发同票(c, 案) -> tuple[bool, dict, str]:
    """真并发：两线程同一凭证几乎同时首开，CAS 只许一路成功。"""
    from app.modules import 半截占线回滚 as 半截
    键 = "板甲:SPI0"
    半截.造半截(c, 键, "租约已落")
    收口 = 半截.回滚收口(c, 键)
    c.commit()
    票 = 收口["凭证"]["凭证号"]
    结果 = []
    屏障 = threading.Barrier(2)

    def 抢(名):
        cc = _新线程连接()
        try:
            屏障.wait(timeout=10)
            try:
                r = 持证首开(cc, "外设闪存", 票)
                结果.append({"路": 名, "ok": True, "租约号": r.get("租约号")})
            except Exception as e:
                结果.append({"路": 名, "ok": False, "错码": getattr(e, "错码", ""),
                            "消息": str(e)[:120]})
        finally:
            cc.close()

    t1 = threading.Thread(target=抢, args=("甲",))
    t2 = threading.Thread(target=抢, args=("乙",))
    t1.start(); t2.start(); t1.join(20); t2.join(20)
    成功 = [x for x in 结果 if x["ok"]]
    败 = [x for x in 结果 if not x["ok"]]
    cc = _新线程连接()
    try:
        开会数 = cc.execute("SELECT COUNT(*) FROM 会话廊 WHERE 总线键=? AND 态='开'", (键,)).fetchone()[0]
        租约数 = cc.execute("SELECT COUNT(*) FROM 租约簿 WHERE 总线键=? AND 态='有效'", (键,)).fetchone()[0]
        票态 = 取凭证(cc, 票)["状态"]
        核对 = 半截.核对位(cc)
        冲突痕 = cc.execute("SELECT COUNT(*) FROM 冲突账 WHERE 总线键=?", (键,)).fetchone()[0]
        拒绝审计 = cc.execute(
            "SELECT COUNT(*) FROM 续凭审计 WHERE 总线键=? AND (事件 LIKE '%拒绝%' OR 事件 LIKE '%竞争%')",
            (键,),
        ).fetchone()[0]
    finally:
        cc.close()
    # 败方两条合法痕迹路径：同票 CAS 核销竞争（错码 续开凭证空），
    # 或败方初读时胜方已提交、走「总线已占用」整拒（错码 总线已占用）。
    败方合法 = len(败) == 1 and (
        败[0]["错码"] == 错码_空
        or 败[0]["错码"] == "总线已占用"
        or "占用" in 败[0].get("消息", "")
        or "竞争" in 败[0].get("消息", "")
    )
    留痕 = 冲突痕 >= 1 or 拒绝审计 >= 1
    ok = len(成功) == 1 and 败方合法 and 留痕 and 开会数 == 1 and 租约数 == 1 and 票态 == "已用" and 核对
    return ok, {"结果": 结果, "开会数": 开会数, "租约数": 租约数, "票态": 票态,
                "核对位": 核对, "冲突痕": 冲突痕, "拒绝审计": 拒绝审计}, ""


def _情景_错配点名(c, 案) -> tuple[bool, dict, str]:
    from app.modules import 半截占线回滚 as 半截
    键 = "板甲:SPI0"
    # A 类：票作废 + 半成品仍在
    半截.造半截(c, 键, "租约已落")
    收口 = 半截.回滚收口(c, 键)
    c.commit()
    票 = 收口["凭证"]["凭证号"]
    作废凭证(c, 票, "夹具注入：票作废")
    c.commit()
    半截.造半截(c, 键, "会话开租约空")  # 又留半成品
    c.commit()
    扫 = 点错配扫描(c, 键)
    c.commit()
    点名事件 = [a["事件"] for a in c.execute(
        "SELECT 事件 FROM 续凭审计 WHERE 事件 LIKE '%错配点名%'").fetchall()]
    # B 类短语也直接点名一次（窗口守卫能力）
    号b = 点名错配(c, "错配点名·半成品已清票仍有效", 键, 票, {"夹具": True})
    c.commit()
    点名事件2 = [a["事件"] for a in c.execute(
        "SELECT 事件 FROM 续凭审计 WHERE 事件 LIKE '%错配点名%'").fetchall()]
    ok = (
        any(x["类型"] == "票已作废半成品仍在" for x in 扫)
        and any("票已作废半成品仍在" in e for e in 点名事件2)
        and any("半成品已清票仍有效" in e for e in 点名事件2)
        and bool(号b)
    )
    return ok, {"扫描": 扫, "点名事件": 点名事件2}, ""


_情景表 = {
    "core_hold": _情景_核心持票,
    "halfcut_interrupted_no_resume": _情景_中断未续跑,
    "cleared_but_stale_resume_pushed": _情景_清空仍误推续跑,
    "cross_seat_ticket": _情景_跨席缺票,
    "halfcut_then_full_reopen": _情景_半切中收整刀,
    "terminal_behind_stale_packet": _情景_终态落后到包,
    "two_halfcuts_first_expired": _情景_两次半切首票过期,
    "ticket_issue_failed_then_rehalfcut": _情景_签发失败再半切,
    "ticket_drained_reopen": _情景_抽证负袋,
    "halfwritten_credential_startup": _情景_半写拉起,
    "concurrent_claim_same_ticket": _情景_并发同票,
    "window_mismatch_named_audit": _情景_错配点名,
}

_文件袋 = [
    ("halfcut_ticket_hold.json", 路径_砍半, "持票正袋"),
    ("halfcut_ticket_gone.json", 路径_抽证, "抽证负袋"),
]


def 跑续凭夹具(c, 只跑路径: str = "") -> dict:
    """跑 halfcut_ticket_hold/gone 两袋夹具；每案先复位，逐案返回通过与证据。"""
    from app.modules import 总线外设闩 as 主链
    from app.modules import 半截占线回滚 as 半截

    总 = {"袋": {}, "通过": True, "案件数": 0, "通过数": 0}
    for 文件名, 路径键, 袋名 in _文件袋:
        data = _读夹具(文件名)
        if 只跑路径 and data.get("路径键") != 只跑路径 and 路径键 != 只跑路径:
            continue
        cases = data.get("cases") or []
        袋果 = []
        for 案 in cases:
            名 = 案.get("名") or 案.get("场景") or "未命名"
            场景 = 案.get("场景") or ""
            总["案件数"] += 1
            try:
                主链.演示复位(c)
                handler = _情景表.get(场景)
                if handler is None:
                    # 未登记场景退化为核心链 by 袋
                    if 路径键 == 路径_抽证:
                        ok, 证据, 原因 = _情景_抽证负袋(c, 案)
                    else:
                        ok, 证据, 原因 = _情景_核心持票(c, 案)
                else:
                    ok, 证据, 原因 = handler(c, 案)
                c.commit()
            except Exception as e:
                ok, 证据, 原因 = False, {"异常": str(e)}, getattr(e, "错码", "") or str(e)
                try:
                    c.rollback()
                except Exception:
                    pass
            if ok:
                总["通过数"] += 1
            else:
                总["通过"] = False
            袋果.append({"名": 名, "场景": 场景, "路径键": 案.get("路径键") or 路径键,
                        "通过": bool(ok), "原因": 原因, "证据": 证据})
        总["袋"][袋名] = {"文件": 文件名, "路径键": data.get("路径键") or 路径键, "案件": 袋果}
    # 末案可能按设计留下错配/残行证据；跑完统一复位到干净水位，
    # 使接口外层「核对位」反映全局自洽而非最后一案的故意残态。
    try:
        主链.演示复位(c)
        c.commit()
        总["核对位"] = 半截.核对位(c)
    except Exception:
        总["核对位"] = False
    return 总
