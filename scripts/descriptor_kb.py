"""共享描述词知识库：中文词 -> 英文匹配词、流派别名、显式参数正则。

PRD FR-001/002 底座：所有匹配均为确定性规则（BR-04 合规，无模型自述）。
"""
import re

# 描述词 -> 匹配关键词（小写英文；caption/mood 中命中即算）
DESCRIPTORS = {
    # 情绪/氛围
    "紧张": ["tense", "tension", "anxious"],
    "压抑": ["depressed", "depressing", "oppressive"],
    "悬疑": ["suspense", "suspenseful", "mysterious", "mystery"],
    "史诗/宏大": ["epic", "grand", "cinematic"],
    "热血/激昂": ["energetic", "powerful", "aggressive", "intense"],
    "温暖": ["warm", "sentimental", "tender"],
    "悲伤/孤独": ["sad", "melancholic", "lonely", "melancholy"],
    "轻松/愉快": ["happy", "upbeat", "cheerful", "joyful"],
    "平静/放松": ["calm", "relaxing", "peaceful", "chill", "soothing"],
    "暗黑": ["dark", "haunting", "eerie"],
    "浪漫": ["romantic", "love"],
    "梦幻": ["dreamy", "dream", "ethereal"],
    "欢乐舞动": ["dance", "groovy", "funk"],
    "希望/励志": ["hopeful", "uplifting", "inspirational"],
    # 场景/用途
    "夜行": ["night", "noir"],
    "战斗/Boss": ["battle", "boss", "combat"],
    "回忆闪回": ["nostalgic", "nostalgia", "memory"],
    # 风格
    "国风": ["chinese", "oriental"],
    "嘻哈/Drill": ["hip hop", "hip-hop", "drill", "trap"],
    "电子": ["electronic", "edm", "synth"],
    "摇滚": ["rock", "metal"],
    "爵士": ["jazz"],
    "古典": ["classical", "orchestral"],
}

# 流派/风格别名 -> 词典词 + 覆盖参数（PRD FR-001 验收样例涉及的词）
GENRE_ALIASES = {
    "jersey club": {"words": ["电子", "欢乐舞动"], "bpm": (130, 145),
                    "genre_id": "breakbeat.jersey_club"},
    "memphis phonk": {"words": ["暗黑", "嘻哈/Drill"], "bpm": (140, 165),
                      "genre_id": "trap.memphis_phonk"},
    "phonk": {"words": ["暗黑", "嘻哈/Drill"], "bpm": (140, 165),
              "genre_id": "trap.memphis_phonk"},
    "uk drill": {"words": ["嘻哈/Drill", "暗黑"], "bpm": (140, 150),
                 "genre_id": "hiphop.uk_drill"},
    "drill": {"words": ["嘻哈/Drill", "暗黑"], "bpm": (140, 150),
              "genre_id": "hiphop.uk_drill"},
    "boom bap": {"words": ["嘻哈/Drill"], "bpm": (85, 98),
                 "genre_id": "hiphop.boom_bap"},
    "lofi": {"words": ["平静/放松", "夜行"], "bpm": (70, 95),
             "genre_id": "hiphop.lofi"},
    "cinematic": {"words": ["史诗/宏大", "悬疑"], "bpm": None,
                  "genre_id": "score.cinematic"},
    "国风": {"words": ["国风", "古典"], "bpm": None,
             "genre_id": "world.chinese", "weak": True},
    "edm": {"words": ["电子", "欢乐舞动"], "bpm": (124, 140),
            "genre_id": "electronic.edm"},
    "electronic": {"words": ["电子", "欢乐舞动"], "bpm": (120, 140),
                   "genre_id": "electronic"},
    "pop": {"words": ["轻松/愉快", "电子"], "bpm": (100, 130), "genre_id": "pop"},
    "rock": {"words": ["摇滚"], "bpm": (100, 140), "genre_id": "rock"},
    "classical": {"words": ["古典"], "bpm": None, "genre_id": "classical"},
    "jazz": {"words": ["爵士"], "bpm": (109, 160), "genre_id": "jazz"},
    "soundtrack": {"words": ["史诗/宏大", "悬疑"], "bpm": None,
                   "genre_id": "score.soundtrack"},
    "ambient": {"words": ["平静/放松", "梦幻"], "bpm": (70, 110),
                "genre_id": "electronic.ambient"},
    "hiphop": {"words": ["嘻哈/Drill"], "bpm": (85, 100), "genre_id": "hiphop"},
    "hip hop": {"words": ["嘻哈/Drill"], "bpm": (85, 100), "genre_id": "hiphop"},
    "赛博朋克": {"words": ["电子", "暗黑", "梦幻"], "bpm": (100, 140),
                 "genre_id": "electronic.cyberpunk", "weak": True},
    "古典": {"words": ["古典"], "bpm": None, "genre_id": "classical"},
}

# 显式参数正则（用户锁定字段，优先级最高，PRD BR-01）
EXPLICIT_PATTERNS = {
    "bpm": re.compile(r"\b(\d{2,3})\s*bpm\b", re.IGNORECASE),
    "key": re.compile(r"\b([A-Ga-g])([#b]?)\s*(major|minor|大调|小调)\b"),
    "time_signature": re.compile(r"\b(\d{1,2})/(\d{1,2})\b"),
    "exclude": re.compile(r"(?:不要|排除|no|without)\s*([^，,。;；\s]+)"),
}

# 乐器中英映射（用于"排除项"过滤 GM 乐器名）
INSTRUMENT_ALIASES = {
    "牛铃": ["cowbell"], "鼓": ["drums"], "吉他": ["guitar"], "贝斯": ["bass"],
    "钢琴": ["piano", "keyboard"], "弦乐": ["string"], "小提琴": ["violin"],
    "管乐": ["brass", "trumpet", "sax", "horn", "flute"], "合成器": ["synth"],
    "人声": ["voice", "choir", "vocal"], "口琴": ["harmonica"], "风琴": ["organ"],
}

KEY_NUM = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
