"""半截占线回滚：全局只贯彻「同票占线臂」。

占线宣称、租约、开会话与完整占线证同笔提交；抽证时按完整三联
（总线占用、有效租约、开会话、完整占线证）复核，缺证或缺行一律整拒并
回滚到空闲水位，占用灯不得假亮。另一条「缺口占用臂」不落地，避免两套
语义并存。

占用呼吸灯只是前端表现层动画帧，禁止写入库；库内占用态只有 空闲/占用。
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.db import 预置目录

差异键 = "半截占线"
错码 = "半截占线"
规范占用态 = ("空闲", "占用")
匣名 = {"完整": "占线同票匣", "缺口": "半截缺口匣"}


class 半截异常(Exception):
    pass


class 事务:
    """SAVEPOINT 事务：异常必回滚到入口水位，不留半截。"""

    def __init__(self, c):
        self.c = c
        self.名 = f"sp_{uuid.uuid4().hex[:8]}"

    def __enter__(self):
        self.c.execute(f"SAVEPOINT {self.名}")
        return self

    def __exit__(self, 型, 值, 迹):
        if 型 is None:
            self.c.execute(f"RELEASE {self.名}")
            return False
        self.c.execute(f"ROLLBACK TO {self.名}")
        self.c.execute(f"RELEASE {self.名}")
        return False


def 现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 新号(前缀: str) -> str:
    return f"{前缀}-{uuid.uuid4().hex[:10]}"


def 初始化(c) -> None:
    c.executescript(
        """
CREATE TABLE IF NOT EXISTS 占线证 (
  证号 TEXT PRIMARY KEY,
  总线键 TEXT NOT NULL,
  租约号 TEXT NOT NULL,
  会话号 TEXT NOT NULL,
  票 TEXT NOT NULL,
  态 TEXT NOT NULL DEFAULT '完整',
  记时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 半截账 (
  差异号 TEXT PRIMARY KEY,
  总线键 TEXT NOT NULL,
  差异键 TEXT NOT NULL,
  错码 TEXT NOT NULL,
  明细 TEXT NOT NULL,
  处置 TEXT NOT NULL,
  记时 TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS 占线证_总线 ON 占线证(总线键);
CREATE INDEX IF NOT EXISTS 半截账_总线 ON 半截账(总线键);
"""
    )
    有总线表 = c.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='总线台'"
    ).fetchone()
    if 有总线表:
        c.executescript(
            """
CREATE TRIGGER IF NOT EXISTS 总线占用态_入_规范
BEFORE INSERT ON 总线台
WHEN NEW.占用态 NOT IN ('空闲','占用')
BEGIN
  SELECT RAISE(ABORT, '占用态须为空闲或占用，动画帧不入库');
END;
CREATE TRIGGER IF NOT EXISTS 总线占用态_改_规范
BEFORE UPDATE OF 占用态 ON 总线台
WHEN NEW.占用态 NOT IN ('空闲','占用')
BEGIN
  SELECT RAISE(ABORT, '占用态须为空闲或占用，动画帧不入库');
END;
"""
        )




def _总线(c, 总线键: str):
    return c.execute("SELECT * FROM 总线台 WHERE 总线键=?", (总线键,)).fetchone()


def _全部总线(c):
    return c.execute("SELECT * FROM 总线台 ORDER BY 总线键").fetchall()


def _租约(c, 租约号: str):
    return c.execute("SELECT * FROM 租约簿 WHERE 租约号=?", (租约号,)).fetchone()


def _会话(c, 会话号: str):
    return c.execute("SELECT * FROM 会话廊 WHERE 会话号=?", (会话号,)).fetchone()


def _票总线条目(b) -> dict:
    
    return {
        "总线键": b["总线键"],
        "占用态": b["占用态"],
        "持有租约": b["持有租约"],
    }


def _票租约(t) -> dict:
    return {
        "租约号": t["租约号"],
        "总线键": t["总线键"],
        "持有会话": t["持有会话"],
        "世代": t["世代"],
        "态": t["态"],
        "开时": t["开时"],
    }


def _票会话(s) -> dict:
    return {
        "会话号": s["会话号"],
        "外设号": s["外设号"],
        "总线键": s["总线键"],
        "租约号": s["租约号"],
        "态": s["态"],
        "开时": s["开时"],
    }


def _造票(总线条目: dict, 租约: dict, 会话: dict) -> str:
    """由三联行内容生成票；只对内容取摘要，不含表现层动画帧。"""
    原 = json.dumps(
        {
            "总线": 总线条目,
            "租约": 租约,
            "会话": 会话,
            "差异键": 差异键,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return uuid.uuid5(uuid.NAMESPACE_URL, 原).hex




def _核三联(c, 总线键: str) -> list[str]:
    """按同票口径核一条总线。空列表即完整。"""
    b = _总线(c, 总线键)
    if not b:
        return [f"总线{总线键}不存在"]
    问题: list[str] = []
    租约号 = b["持有租约"] or ""
    if b["占用态"] != "占用":
        
        残: list[str] = []
        if 租约号:
            残.append(f"总线{总线键}空闲却持租约号")
        for t in c.execute(
            "SELECT * FROM 租约簿 WHERE 总线键=? AND 态='有效'", (总线键,)
        ).fetchall():
            残.append(f"租约{t['租约号']}残留在空闲总线")
        for s in c.execute(
            "SELECT * FROM 会话廊 WHERE 总线键=? AND 态='开'", (总线键,)
        ).fetchall():
            残.append(f"会话{s['会话号']}残留在空闲总线")
        return 残
    if not 租约号:
        return [f"总线{总线键}占用但租约簿空行"]
    t = _租约(c, 租约号)
    if not t:
        return [f"总线{总线键}持有租约{租约号}但租约簿无行"]
    if t["态"] != "有效":
        问题.append(f"租约{租约号}态非有效")
    if t["总线键"] != 总线键:
        问题.append(f"租约{租约号}总线键漂移")
    会话号 = t["持有会话"] or ""
    if not 会话号:
        问题.append(f"租约{租约号}持有会话空行")
    else:
        s = _会话(c, 会话号)
        if not s:
            问题.append(f"租约{租约号}持有会话{会话号}在会话廊无行")
        else:
            if s["态"] != "开":
                问题.append(f"会话{会话号}态非开")
            if s["租约号"] != 租约号:
                问题.append(f"会话{会话号}租约号不一致")
            if s["总线键"] != 总线键:
                问题.append(f"会话{会话号}总线键不一致")
    if not _完整证(c, 总线键, 租约号):
        问题.append(f"总线{总线键}缺完整占线证")
    return 问题


def _完整证(c, 总线键: str, 租约号: str):
    t = _租约(c, 租约号)
    b = _总线(c, 总线键)
    if not (t and b):
        return None
    for 证 in c.execute(
        "SELECT * FROM 占线证 WHERE 总线键=? AND 租约号=? AND 态='完整'"
        " ORDER BY 记时 DESC",
        (总线键, 租约号),
    ).fetchall():
        s = _会话(c, 证["会话号"])
        if not s or 证["会话号"] != t["持有会话"]:
            continue
        应票 = _造票(_票总线条目(b), _票租约(t), _票会话(s))
        if 应票 == 证["票"]:
            return 证
    return None


def _半截账(c, 总线键: str) -> list[dict]:
    return [
        dict(x)
        for x in c.execute(
            "SELECT * FROM 半截账 WHERE 总线键=? ORDER BY 记时", (总线键,)
        ).fetchall()
    ]


def 记半截账(c, 总线键: str, 明细: list[str], 处置: str) -> dict:
    号 = 新号("差异")
    c.execute(
        "INSERT INTO 半截账(差异号,总线键,差异键,错码,明细,处置,记时)"
        " VALUES(?,?,?,?,?,?,?)",
        (号, 总线键, 差异键, 错码, "；".join(明细), 处置, 现在()),
    )
    return {
        "差异号": 号,
        "总线键": 总线键,
        "差异键": 差异键,
        "错码": 错码,
        "明细": 明细,
        "处置": 处置,
    }


def _落空水位(c, 总线键: str) -> None:
    """把总线企稳到空闲水位：熄占用、清持有租约、作废残余租约、关残会话。"""
    ts = 现在()
    c.execute(
        "UPDATE 总线台 SET 占用态=?, 持有租约=?, 更新时=? WHERE 总线键=?",
        ("空闲", "", ts, 总线键),
    )
    for t in c.execute(
        "SELECT * FROM 租约簿 WHERE 总线键=? AND 态='有效'", (总线键,)
    ).fetchall():
        c.execute(
            "UPDATE 租约簿 SET 态=?, 释时=? WHERE 租约号=?",
            ("已释", ts, t["租约号"]),
        )
    for s in c.execute(
        "SELECT * FROM 会话廊 WHERE 总线键=? AND 态='开'", (总线键,)
    ).fetchall():
        租 = _租约(c, s["租约号"]) if s["租约号"] else None
        if not 租 or 租["态"] != "有效":
            c.execute(
                "UPDATE 会话廊 SET 态=?, 关时=? WHERE 会话号=?",
                ("关", ts, s["会话号"]),
            )


def 回滚收口(
    c,
    总线键: str,
    *,
    明细: list[str] | None = None,
    处置: str = "回滚到空闲水位",
    来源停点: str = "",
    签票: bool = True,
    路径键: str = "",
    签票故障: str = "",
) -> dict:
    """单总线回滚收口（回滚服务唯一入口）。

    残行钉半截账 → 落空水位 → 同事务签发续开凭证。判定：回滚成功须留下
    续开凭证（总线键、回滚世代、凭证号）。无残行时不回滚、不签票。
    签票故障（如「签发失败」）让签票在同保存点内抛出，水位清理一并回滚，
    保证不会出现「半成品已清、票没签出」的假收口。
    调用方负责提交；异常由 SAVEPOINT 回滚到入口水位。
    """
    from app.modules import 续开凭证 as 续凭

    b = _总线(c, 总线键)
    if not b:
        raise 半截异常("总线不存在")
    问题 = list(明细) if 明细 is not None else _核三联(c, 总线键)
    差异号 = ""
    凭证 = None
    if 问题:
        with 事务(c):
            账 = 记半截账(c, 总线键, 问题, 处置)
            差异号 = 账["差异号"]
            _落空水位(c, 总线键)
            残留 = _核三联(c, 总线键)
            if 残留:
                raise 半截异常("拉起回滚未清：" + "；".join(残留))
            if 签票:
                凭证 = 续凭.签发凭证(
                    c,
                    总线键,
                    来源差异号=差异号,
                    来源停点=来源停点,
                    路径键=路径键 or 续凭.路径_砍半,
                    故障注入=签票故障,
                )
    return {
        "总线键": 总线键,
        "差异号": 差异号,
        "问题": 问题,
        "凭证": 凭证,
        "水位": 抽证再读(c, 总线键),
    }




def 占线(c, 外设号: str, 幂等键: str = "", 故障注入: str = "",
        凭证号: str = "", 包键: str = "") -> dict:
    """同票占线：租约、会话、占用宣称、完整占线证同笔提交。

    遇到已占用但核不出完整证的残局，先钉半截账并熄占用，回滚成功瞬间签发
    续开凭证，再凭票同票重开（同笔收口时内凭直接持用并核销）；外部已完成的
    回滚则首开必须携带续开凭证，无证 fail-closed（错码 续开凭证空）。
    完整占用则整拒，冲突账由上层落。

    故障注入只给测试/演示用：在三个提交点砍半，验证异常必回滚到空闲水位。
    """
    from app.modules import 续开凭证 as 续凭

    p = c.execute("SELECT * FROM 外设册 WHERE 外设号=?", (外设号,)).fetchone()
    if not p:
        raise 半截异常("外设不存在")
    键 = p["总线键"]
    b = _总线(c, 键)
    if not b:
        raise 半截异常("总线不存在")
    if b["冻结"] == "是":
        raise 半截异常("总线已冻结")

    先查问题 = _核三联(c, 键)
    if not 先查问题 and b["占用态"] == "占用":
        raise 半截异常("总线已占用")

    内凭号 = ""
    if 先查问题:
        with 事务(c):
            账 = 记半截账(c, 键, 先查问题, "熄灭占用宣称，回滚到空闲水位")
            _落空水位(c, 键)
            收口残留 = _核三联(c, 键)
            if 收口残留:
                raise 半截异常("半截收口失败：" + "；".join(收口残留))
            # 回滚成功瞬间留下续开凭证（与水位清理同事务，同生共死）
            内凭 = 续凭.签发凭证(
                c, 键, 来源差异号=账["差异号"], 路径键=续凭.路径_砍半
            )
            内凭号 = 内凭["凭证号"]

    # 首开持证闸：外部回滚后必须带票；同笔收口刚签发的内凭直接持用；
    # 从无回滚义务（全新复位/凭证已核销后的常规生命周期）返回 None 走普通路径。
    票行 = 续凭.验票(c, 键, 凭证号 or 内凭号)
    用票号 = 票行["凭证号"] if 票行 is not None else ""

    with 事务(c):
        ts = 现在()
        会话号 = 新号("会话")
        租约号 = 新号("租约")
        证号 = 新号("证")
        c.execute(
            "INSERT INTO 租约簿(租约号,总线键,持有会话,世代,态,开时,释时,续开凭证)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (租约号, 键, 会话号, 1, "有效", ts, "", 用票号),
        )
        if 故障注入 == "租约后停":
            raise 半截异常("提交砍半：租约后停")
        c.execute(
            "INSERT INTO 会话廊(会话号,外设号,总线键,租约号,态,幂等键,开时,关时)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (会话号, 外设号, 键, 租约号, "开", 幂等键, ts, ""),
        )
        if 故障注入 == "会话后停":
            raise 半截异常("提交砍半：会话后停")
        c.execute(
            "UPDATE 总线台 SET 占用态=?, 持有租约=?, 更新时=? WHERE 总线键=?",
            ("占用", 租约号, ts, 键),
        )
        if 故障注入 == "占用后停":
            raise 半截异常("提交砍半：占用后停")
        票 = _造票(
            _票总线条目(_总线(c, 键)),
            _票租约(_租约(c, 租约号)),
            _票会话(_会话(c, 会话号)),
        )
        c.execute(
            "INSERT INTO 占线证(证号,总线键,租约号,会话号,票,态,记时)"
            " VALUES(?,?,?,?,?,?,?)",
            (证号, 键, 租约号, 会话号, 票, "完整", ts),
        )

        问题 = _核三联(c, 键)
        if 问题:
            raise 半截异常("抽证后再读整拒：" + "；".join(问题))
        # 持证首开：条件核销凭证（CAS），与租约/会话/占用/占线证同笔提交
        if 用票号:
            续凭.核销凭证(c, 用票号, 租约号, 会话号, 包键=包键)
    c.commit()
    return {
        "总线键": 键,
        "会话号": 会话号,
        "租约号": 租约号,
        "证号": 证号,
        "态": "占用",
        "续开凭证": 用票号,
        "凭证号": 用票号,
    }


def 释证(c, 租约号: str) -> None:
    c.execute(
        "UPDATE 占线证 SET 态=? WHERE 租约号=? AND 态='完整'", ("已释", 租约号)
    )




def 抽证再读(c, 总线键: str) -> dict:
    """抽证后再读占用面：占用灯、租约有无、会话态、核对位分开交回。"""
    b = _总线(c, 总线键)
    if not b:
        return {
            "总线键": 总线键,
            "占用灯": "不存在",
            "租约号": "",
            "租约有无": "无",
            "租约态": "",
            "会话号": "",
            "会话态": "不存在",
            "核对位": False,
            "问题": [f"总线{总线键}不存在"],
        }
    租约号 = b["持有租约"] or ""
    t = _租约(c, 租约号) if 租约号 else None
    会话号 = t["持有会话"] if t else ""
    s = _会话(c, 会话号) if 会话号 else None
    问题 = _核三联(c, 总线键)
    try:
        from app.modules import 续开凭证 as 续凭

        凭态 = 续凭.待续状态(c, 总线键)
        凭证号 = 凭态.get("凭证号", "") or ""
        凭证状态 = 凭态.get("状态", "")
        凭证有无 = bool(凭证号) and 凭证状态 != "抽离"
    except Exception:
        凭证号, 凭证状态, 凭证有无 = "", "", False
    return {
        "总线键": 总线键,
        "占用灯": b["占用态"],
        "租约号": 租约号,
        "租约有无": "有" if t else "无",
        "租约态": t["态"] if t else "",
        "会话号": 会话号,
        "会话态": s["态"] if s else ("无行" if 会话号 else "无"),
        "续开凭证号": 凭证号,
        "凭证状态": 凭证状态,
        "凭证有无": 凭证有无,
        "核对位": not 问题,
        "问题": 问题,
    }


def 占用面(c) -> list[dict]:
    return [抽证再读(c, b["总线键"]) for b in _全部总线(c)]




def 拉起对账(c) -> dict:
    """进程拉起后扫库：半截残行落账并回到空闲水位；幽灵占用禁留。

    每条被收口的总线都经 回滚收口 在回滚成功瞬间签发续开凭证；
    凭证侧半写/过期/错配由 续开凭证.拉起核验 点名。
    """
    from app.modules import 续开凭证 as 续凭

    初始化(c)
    续凭.初始化(c)
    续凭.拉起核验(c)
    处置 = []
    for b in _全部总线(c):
        键 = b["总线键"]
        if b["占用态"] not in 规范占用态:
            明细 = [f"总线{键}占用态非法：{b['占用态']}"]
            r = 回滚收口(c, 键, 明细=明细, 处置="抹非法占用态，回空闲")
            处置.append({
                "总线键": 键, "明细": 明细, "处置": "抹非法占用态，回空闲",
                "凭证号": (r["凭证"] or {}).get("凭证号", ""),
            })
            continue
        问题 = _核三联(c, 键)
        if not 问题:
            continue
        r = 回滚收口(c, 键, 明细=问题, 处置="回滚到空闲水位")
        处置.append({
            "总线键": 键, "明细": 问题, "处置": "回滚到空闲水位",
            "凭证号": (r["凭证"] or {}).get("凭证号", ""),
        })

    for s in c.execute("SELECT * FROM 会话廊 WHERE 态='开'").fetchall():
        租 = _租约(c, s["租约号"]) if s["租约号"] else None
        if 租 and 租["态"] == "有效":
            continue
        with 事务(c):
            记半截账(c, s["总线键"], [f"会话{s['会话号']}无有效租约仍开"], "关残会话")
            c.execute(
                "UPDATE 会话廊 SET 态=?, 关时=? WHERE 会话号=?",
                ("关", 现在(), s["会话号"]),
            )
        处置.append(
            {"总线键": s["总线键"], "明细": [f"会话{s['会话号']}无有效租约仍开"], "处置": "关残会话"}
        )
    c.commit()
    return {"处置": 处置, "半截数": len(处置), "核对位": 核对位(c)}


def 核对位(c) -> bool:
    """全局核对位：每条总线都在同票口径上自洽，且无残开会话。"""
    for b in _全部总线(c):
        if b["占用态"] not in 规范占用态:
            return False
        if _核三联(c, b["总线键"]):
            return False
    for s in c.execute("SELECT * FROM 会话廊 WHERE 态='开'").fetchall():
        if not s["租约号"]:
            return False
        租 = _租约(c, s["租约号"])
        if not 租 or 租["态"] != "有效" or 租["持有会话"] != s["会话号"]:
            return False
        if 租["总线键"] != s["总线键"]:
            return False
    return True




def 造半截(c, 总线键: str, 停点: str) -> dict:
    """模拟提交砍半且已落库的残局；只给夹具/测试用，按停点写残行。"""
    b = _总线(c, 总线键)
    if not b:
        raise 半截异常("总线不存在")
    ts = 现在()
    租约号 = 新号("租约")
    会话号 = 新号("会话")
    
    if 停点 == "租约已落":
        c.execute(
            "INSERT INTO 租约簿(租约号,总线键,持有会话,世代,态,开时,释时)"
            " VALUES(?,?,?,?,?,?,?)",
            (租约号, 总线键, 会话号, 1, "有效", ts, ""),
        )
        c.commit()
    elif 停点 == "占用亮会话关":
        c.execute(
            "INSERT INTO 租约簿(租约号,总线键,持有会话,世代,态,开时,释时)"
            " VALUES(?,?,?,?,?,?,?)",
            (租约号, 总线键, 会话号, 1, "有效", ts, ""),
        )
        c.execute(
            "INSERT INTO 会话廊(会话号,外设号,总线键,租约号,态,幂等键,开时,关时)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (会话号, "外设闪存", 总线键, 租约号, "关", "", "", ts),
        )
        c.execute(
            "UPDATE 总线台 SET 占用态=?, 持有租约=?, 更新时=? WHERE 总线键=?",
            ("占用", 租约号, ts, 总线键),
        )
        c.commit()
    elif 停点 == "会话开租约空":
        c.execute(
            "INSERT INTO 会话廊(会话号,外设号,总线键,租约号,态,幂等键,开时,关时)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (会话号, "外设闪存", 总线键, "", "开", "", ts, ""),
        )
        c.execute(
            "UPDATE 总线台 SET 占用态=?, 持有租约=?, 更新时=? WHERE 总线键=?",
            ("占用", "", ts, 总线键),
        )
        c.commit()
    else:
        raise 半截异常("未知停点")
    return {"总线键": 总线键, "停点": 停点, "租约号": 租约号, "会话号": 会话号}




def _预置() -> list[dict]:
    p = Path(预置目录) / "占线夹具.json"
    if not p.exists():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("匣", [])
    return data


def 夹具(c) -> dict:
    """按匣跑夹具。

    每案先复位演示数据，正例完整开后再核，负例先钉半截再拉起收口；
    两匣分册断言，互不借状态。
    """
    from app.modules import 总线外设闩 as 主链

    结果 = {匣名["完整"]: [], 匣名["缺口"]: []}
    for 案 in _预置():
        匣 = 匣名["完整"] if 案.get("匣") == "完整" else 匣名["缺口"]
        名 = 案.get("名") or ""
        外设号 = 案.get("外设号") or "外设闪存"
        主链.演示复位(c)

        if 匣 == 匣名["完整"]:
            r = 主链.开会话(c, 外设号)
            re = 抽证再读(c, r["总线键"])
            通过 = (
                re["核对位"]
                and re["占用灯"] == "占用"
                and re["会话态"] == "开"
                and re["租约有无"] == "有"
                and re["租约号"] == r["租约号"]
                and re["会话号"] == r["会话号"]
            )
            结果[匣].append(
                {
                    "名": 名,
                    "通过": 通过,
                    "总线键": r["总线键"],
                    "租约号": r["租约号"],
                    "会话号": r["会话号"],
                    "再读": re,
                }
            )
            continue

        键 = 案.get("总线键") or ""
        if not 键:
            p = c.execute(
                "SELECT * FROM 外设册 WHERE 外设号=?", (外设号,)
            ).fetchone()
            键 = p["总线键"] if p else ""
        if not 键:
            结果[匣].append({"名": 名, "通过": False, "原因": "无总线"})
            continue

        造半截(c, 键, 案.get("停点") or "租约已落")
        前 = 抽证再读(c, 键)
        if 前["核对位"]:
            结果[匣].append(
                {"名": 名, "通过": False, "原因": "砍半后核对位不应通过", "再读": 前}
            )
            continue
        拉起对账(c)
        后 = 抽证再读(c, 键)
        账 = _半截账(c, 键)
        差异键齐 = bool(账) and all(
            x["差异键"] == 差异键 and x["错码"] == 错码 for x in 账
        )
        通过 = (
            后["核对位"]
            and 后["占用灯"] == "空闲"
            and 后["租约有无"] == "无"
            and 后["会话态"] in ("无", "关", "无行")
            and 差异键齐
        )
        结果[匣].append(
            {
                "名": 名,
                "通过": 通过,
                "总线键": 键,
                "停点": 案.get("停点") or "租约已落",
                "再读": 后,
                "差异键": 账[-1]["差异键"] if 账 else "",
                "错码": 账[-1]["错码"] if 账 else "",
            }
        )
    return 结果


def _bf_gate_20(conn=None, 键: str = ""):
    from app.modules import 续开凭证 as _proof
    ok = _proof.回滚后再开放行(conn, 键)
    _ = _proof.登记证明(conn)
    return ok


def _bf_report_20(extra: dict | None = None) -> dict:
    from app.modules import 续开凭证 as _proof
    data = _proof.巡检包({"scope": "buslatch", "nn": "20"})
    if extra:
        data.update(extra)
    return data

