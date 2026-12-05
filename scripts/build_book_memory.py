from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / "v1" / "novels" / "射雕英雄传"
ABRIDGED = SOURCE / "abridged"
OUT = ROOT / "data" / "book_memory"


def clean(text: str) -> str:
    text = re.sub(r"\s+", "", text)
    return text.strip()


def first_sentences(text: str, limit: int = 220) -> str:
    text = clean(text)
    parts = re.split(r"(?<=[。！？])", text)
    out = ""
    for part in parts:
        if not part:
            continue
        if len(out) + len(part) > limit and out:
            break
        out += part
        if len(out) >= limit:
            break
    return out[:limit]


chapters = []
raw_manifest = json.loads(
    (SOURCE / "raw" / "manifest.json").read_text(encoding="utf-8")
)
for section in raw_manifest.get("sections", []):
    if section.get("kind") != "chapter":
        continue
    seq = section.get("seq")
    title = section.get("title")
    prefix = f"{seq:03d}_"
    summary = ""
    if ABRIDGED.is_dir():
        matches = sorted(ABRIDGED.glob(prefix + "*.txt"))
        if matches:
            summary = first_sentences(
                matches[0].read_text(encoding="utf-8"), 220
            )
    if not summary:
        raw_path = SOURCE / "raw" / section.get("file", "")
        if raw_path.is_file():
            summary = first_sentences(
                raw_path.read_text(encoding="utf-8"), 220
            )
    chapters.append({"seq": seq, "title": title, "summary": summary})

characters = [
    {
        "name": "郭靖",
        "aliases": ["靖哥哥", "郭大侠", "傻小子"],
        "first_chapter": 1,
        "key_chapters": [3, 5, 7, 12, 16, 17, 18, 37, 38, 39, 40],
        "description": "主角；资质鲁钝、性子拙直，靠苦练和一次次选择长成“侠”。",
    },
    {
        "name": "黄蓉",
        "aliases": ["蓉儿", "黄帮主", "黄姑娘", "小叫化", "小叫花"],
        "first_chapter": 7,
        "key_chapters": [7, 8, 12, 16, 18, 21, 26, 30, 31, 35, 37, 39, 40],
        "description": "黄药师之女；聪明、会做饭、会算计，也护短；丐帮帮主。",
    },
    {
        "name": "杨康",
        "aliases": ["完颜康", "小王爷"],
        "first_chapter": 7,
        "key_chapters": [7, 8, 14, 26, 35, 36],
        "description": "杨铁心之子，成长于金国王府；在身世与富贵之间反复。",
    },
    {
        "name": "穆念慈",
        "aliases": ["穆姑娘"],
        "first_chapter": 7,
        "key_chapters": [7, 8, 13, 26, 32, 35, 36, 38],
        "description": "杨铁心养女；比武招亲遇见杨康，痴情而命苦。",
    },
    {
        "name": "黄药师",
        "aliases": ["东邪", "黄岛主", "黄老邪"],
        "first_chapter": 14,
        "key_chapters": [14, 16, 18, 25, 34, 35, 40],
        "description": "桃花岛主；聪明、傲、护短，迁怒弟子；后来创旋风扫叶腿补救，但嘴上不肯认错。",
    },
    {
        "name": "欧阳锋",
        "aliases": ["西毒", "老毒物", "欧阳先生"],
        "first_chapter": 16,
        "key_chapters": [16, 18, 19, 22, 30, 37, 38, 39, 40],
        "description": "白驼山庄主；用毒、蛤蟆功，执念九阴真经。",
    },
    {
        "name": "洪七公",
        "aliases": ["北丐", "九指神丐", "老叫化"],
        "first_chapter": 12,
        "key_chapters": [12, 15, 18, 19, 21, 22, 23, 37, 39, 40],
        "description": "丐帮帮主；贪吃、豁达、行侠，教郭靖降龙十八掌。",
    },
    {
        "name": "段智兴",
        "aliases": ["南帝", "段皇爷", "段王爷", "一灯大师"],
        "first_chapter": 30,
        "key_chapters": [30, 31, 32, 33, 40],
        "description": "大理段氏；一阳指，因瑛姑旧事出家为一灯大师。",
    },
    {
        "name": "周伯通",
        "aliases": ["老顽童"],
        "first_chapter": 16,
        "key_chapters": [16, 17, 18, 19, 25, 38, 40],
        "description": "王重阳师弟；顽童、武痴，创空明拳与左右互搏。",
    },
    {
        "name": "梅超风",
        "aliases": ["铁尸", "黑风双煞"],
        "first_chapter": 4,
        "key_chapters": [4, 10, 14, 26, 35],
        "description": "黄药师弟子；与陈玄风盗经私奔，练九阴白骨爪。",
    },
    {
        "name": "陈玄风",
        "aliases": ["铜尸", "黑风双煞"],
        "first_chapter": 4,
        "key_chapters": [4, 10],
        "description": "黄药师弟子；与梅超风盗经，死于郭靖之手。",
    },
    {
        "name": "柯镇恶",
        "aliases": ["飞天蝙蝠"],
        "first_chapter": 2,
        "key_chapters": [2, 3, 4, 5, 14, 33, 34, 35],
        "description": "江南七怪之首；暴躁、硬气，错怪过黄蓉。",
    },
    {
        "name": "裘千仞",
        "aliases": ["铁掌水上飘", "裘帮主"],
        "first_chapter": 13,
        "key_chapters": [13, 28, 29, 39],
        "description": "铁掌帮主；武功高，心术与担当都成问题。",
    },
    {
        "name": "瑛姑",
        "aliases": ["刘贵妃"],
        "first_chapter": 29,
        "key_chapters": [29, 30, 31, 32, 40],
        "description": "段智兴贵妃；与周伯通旧事，半生怨毒。",
    },
    {
        "name": "完颜洪烈",
        "aliases": ["六王爷"],
        "first_chapter": 8,
        "key_chapters": [8, 9, 14, 26, 36, 38],
        "description": "金国六王爷；设计拆散郭杨两家，养大杨康。",
    },
    {
        "name": "拖雷",
        "aliases": ["拖雷安答"],
        "first_chapter": 3,
        "key_chapters": [5, 6, 36, 38, 40],
        "description": "成吉思汗幼子；郭靖的安答，后成蒙古统帅。",
    },
    {
        "name": "华筝",
        "aliases": ["华筝公主"],
        "first_chapter": 5,
        "key_chapters": [5, 6, 36, 38],
        "description": "成吉思汗之女；与郭靖有婚约，最终无缘。",
    },
    {
        "name": "丘处机",
        "aliases": ["长春子"],
        "first_chapter": 1,
        "key_chapters": [1, 2, 11, 39],
        "description": "全真七子之一；与江南七怪立十八年之赌。",
    },
    {
        "name": "王重阳",
        "aliases": ["中神通", "重阳真人"],
        "first_chapter": 16,
        "key_chapters": [16, 17, 30],
        "description": "全真教创教祖师；第一次华山论剑天下第一。",
    },
    {
        "name": "江南七怪",
        "aliases": ["七怪"],
        "first_chapter": 2,
        "key_chapters": [2, 3, 4, 5, 14, 34, 35],
        "description": "柯镇恶、朱聪、韩宝驹、南希仁、张阿生、全金发、韩小莹。",
    },
    {
        "name": "全真七子",
        "aliases": [],
        "first_chapter": 11,
        "key_chapters": [11, 25, 34],
        "description": "马钰、丘处机、谭处端、刘处玄、王处一、郝大通、孙不二。",
    },
    {
        "name": "欧阳克",
        "aliases": ["小毒物", "欧阳公子"],
        "first_chapter": 7,
        "key_chapters": [7, 8, 12, 18, 19, 22],
        "description": "欧阳锋之侄；好色，灵蛇拳，死于杨康之手。",
    },
    {
        "name": "陆乘风",
        "aliases": ["归云庄主"],
        "first_chapter": 13,
        "key_chapters": [13, 14],
        "description": "黄药师弟子；被逐后隐居归云庄，仍念师恩。",
    },
]

scenes = [
    {"title": "牛家村雪夜", "chapters": [1], "summary": "丘处机杀王道乾后到牛家村，郭啸天、杨铁心两家遇官兵；郭靖、杨康得名。", "keywords": ["丘处机", "牛家村", "郭啸天", "杨铁心", "靖康"]},
    {"title": "江南七怪寻徒", "chapters": [2, 3, 4, 5], "summary": "江南七怪与丘处机立十八年之赌，远赴大漠找到郭靖，教他武功。", "keywords": ["江南七怪", "柯镇恶", "大漠", "郭靖", "十八年"]},
    {"title": "黑风双煞", "chapters": [4], "summary": "梅超风、陈玄风在蒙古练九阴白骨爪；陈玄风死于郭靖，梅超风失明。", "keywords": ["梅超风", "陈玄风", "九阴白骨爪", "黑风双煞"]},
    {"title": "张家口初遇", "chapters": [7], "summary": "郭靖遇见扮成小叫化的黄蓉；黄蓉点菜、郭靖赠马，两人结为知交。", "keywords": ["黄蓉", "小叫化", "张家口", "赠马"]},
    {"title": "比武招亲", "chapters": [7], "summary": "穆念慈比武招亲，杨康上台；郭靖打抱不平，与杨康结怨。", "keywords": ["穆念慈", "杨康", "比武招亲"]},
    {"title": "赵王府", "chapters": [8, 9], "summary": "郭靖闯赵王府取药，遇杨康、欧阳克、梁子翁等；黄蓉恢复女装。", "keywords": ["赵王府", "杨康", "欧阳克", "梁子翁", "黄蓉"]},
    {"title": "归云庄", "chapters": [13, 14], "summary": "郭靖黄蓉到归云庄，遇陆乘风、梅超风；黄药师登场。", "keywords": ["归云庄", "陆乘风", "梅超风", "黄药师"]},
    {"title": "洪七公传掌", "chapters": [12], "summary": "黄蓉以美食引洪七公教郭靖降龙十八掌；“亢龙有悔”的核心在此。", "keywords": ["洪七公", "降龙十八掌", "亢龙有悔", "黄蓉"]},
    {"title": "桃花岛与周伯通", "chapters": [16, 17, 18], "summary": "郭靖在桃花岛遇周伯通，学空明拳、左右互搏，背九阴真经；黄药师三道试题招亲。", "keywords": ["桃花岛", "周伯通", "空明拳", "左右互搏", "九阴真经", "三道试题"]},
    {"title": "洪涛群鲨", "chapters": [19], "summary": "欧阳锋、欧阳克叔侄在海上与洪七公、郭靖黄蓉冲突；洪七公受伤。", "keywords": ["洪涛群鲨", "欧阳锋", "洪七公", "海上"]},
    {"title": "窜改经文", "chapters": [20], "summary": "郭靖黄蓉流落荒岛，洪七公教郭靖改九阴经文骗欧阳锋。", "keywords": ["窜改经文", "九阴真经", "欧阳锋", "荒岛"]},
    {"title": "千钧巨岩", "chapters": [21], "summary": "黄蓉受伤，郭靖背她求医；洪七公在荒岛传位黄蓉。", "keywords": ["千钧巨岩", "黄蓉受伤", "洪七公", "丐帮"]},
    {"title": "密室疗伤", "chapters": [24], "summary": "郭靖黄蓉在密室疗伤，偷听杨康、完颜洪烈等密谋。", "keywords": ["密室疗伤", "杨康", "完颜洪烈"]},
    {"title": "轩辕台丐帮大会", "chapters": [27], "summary": "黄蓉以打狗棒法揭破杨康假冒丐帮帮主。", "keywords": ["轩辕台", "丐帮", "杨康", "打狗棒法"]},
    {"title": "铁掌峰", "chapters": [28], "summary": "郭靖黄蓉上铁掌峰，遇裘千仞；黄蓉受伤。", "keywords": ["铁掌峰", "裘千仞", "黄蓉受伤"]},
    {"title": "黑沼瑛姑", "chapters": [29], "summary": "郭靖黄蓉到黑沼找瑛姑求医；瑛姑与周伯通、段皇爷旧事展开。", "keywords": ["黑沼", "瑛姑", "周伯通", "段皇爷"]},
    {"title": "一灯大师", "chapters": [30], "summary": "一灯大师以一阳指救黄蓉；段智兴、瑛姑、周伯通旧事。", "keywords": ["一灯大师", "一阳指", "黄蓉", "瑛姑", "周伯通"]},
    {"title": "鸳鸯锦帕", "chapters": [31], "summary": "瑛姑旧事与锦帕；一灯、瑛姑、周伯通的感情债。", "keywords": ["鸳鸯锦帕", "瑛姑", "一灯", "周伯通"]},
    {"title": "岛上巨变", "chapters": [34], "summary": "桃花岛巨变，江南五怪被杀；郭靖误会黄药师。", "keywords": ["岛上巨变", "江南五怪", "黄药师", "郭靖"]},
    {"title": "铁枪庙", "chapters": [35], "summary": "铁枪庙中真相揭开：杨康、欧阳锋设计；柯镇恶悔恨。", "keywords": ["铁枪庙", "杨康", "欧阳锋", "柯镇恶", "真相"]},
    {"title": "大军西征", "chapters": [36], "summary": "郭靖随蒙古西征，攻撒马尔罕；黄蓉助阵。", "keywords": ["大军西征", "撒马尔罕", "蒙古", "郭靖"]},
    {"title": "欧阳锋三饶之约", "chapters": [37, 38], "summary": "郭靖与欧阳锋击掌为誓：欧阳锋不伤黄蓉，郭靖饶他三次；三次分别在陷阱、冰柱、流沙兑现。", "keywords": ["欧阳锋", "黄蓉", "饶三次", "约定", "流沙", "冰柱"]},
    {"title": "锦囊密令", "chapters": [38], "summary": "郭靖得知蒙古攻宋密令，拒绝卖国；李萍以死明志。", "keywords": ["锦囊密令", "李萍", "郭靖", "蒙古", "攻宋"]},
    {"title": "是非善恶", "chapters": [39], "summary": "华山前，郭靖在“是非善恶”中重建自己的侠义观；洪七公指斥裘千仞。", "keywords": ["是非善恶", "郭靖", "洪七公", "裘千仞", "侠义"]},
    {"title": "华山论剑", "chapters": [40], "summary": "第二次华山论剑；郭靖与成吉思汗论英雄；欧阳锋逆练蛤蟆功发疯。", "keywords": ["华山论剑", "成吉思汗", "英雄", "欧阳锋", "郭靖"]},
]

OUT.mkdir(parents=True, exist_ok=True)
(OUT / "chapter_map.json").write_text(
    json.dumps(chapters, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
(OUT / "characters.json").write_text(
    json.dumps(characters, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
(OUT / "scenes.json").write_text(
    json.dumps(scenes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(f"chapters={len(chapters)} characters={len(characters)} scenes={len(scenes)}")
