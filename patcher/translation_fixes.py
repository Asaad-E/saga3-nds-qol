"""Context-aware, multi-pass English translation & polish fixes for SaGa 3 (NDS, EN v2.0.830 Beta).

Covers both Point #1 (critical escape/tutorial/UI/place-name/typo/overflow/orphan-page fixes)
and Point #2 (speaker-aware translations of all live/candidate untranslated ME_*, SSS*, TUT*,
NPC*, and EVC* scripts), with strict NFTR pixel-width and binary round-trip verification.
"""

from __future__ import annotations

import re
from typing import Any

from .nitrofs import (
    build_dcpb,
    build_msb,
    build_nidx,
    measure_px,
    parse_dcpb,
    parse_msb,
    parse_nidx,
)

MAX_DIALOGUE_LINE_PX = 234  # Safe margin inside DS 256 px dialogue box (iwa_min.NFTR, hSpace=1)
MAX_TITLE_HELP_PX = 248     # Bottom help bar on Title screen (system.NFTR, hSpace=1)
MAX_BATTLE_HELP_PX = 220    # Battle transformation help bar (system.NFTR, hSpace=1)

TAG_RE = re.compile(r'\\tc\(\d+\)')
BAD_ESC_RE = re.compile(r'\\(?!n|p|tc\(\d+\)|cw)')
JP_RE = re.compile(r'[\u3040-\u30ff\u4e00-\u9fff]')

NAME_MACROS = ('(主人公名)', '(仲間名１)', '(仲間名２)', '(仲間名３)')


def strip_control_tags(text: str) -> str:
    return TAG_RE.sub('', text)


def measure_dialogue_line_px(line: str, iwa_font: dict[str, object], hspace: int = 1) -> int:
    """Measure one dialogue line in `iwa_min.NFTR`, substituting worst-case default name 'Polnaref'."""
    s = strip_control_tags(line)
    for m in NAME_MACROS:
        s = s.replace(m, 'Polnaref')
    return measure_px(s, iwa_font, hspace) - (hspace if s else 0)


# ---------------------------------------------------------------------------
# 1. NIDX Tables: data/msg/evt_plc_nam.bin & data/event/subevent_message.bin
# ---------------------------------------------------------------------------

# 14 untranslated '(formerly ...)' place subtitles in evt_plc_nam.bin (matching #2/#6/#11/#14/#18/#30)
EVT_PLC_NAM_FIXES: dict[int, tuple[int, str, str]] = {
    24: (1, '元・神殿の南', '(formerly South of Shrine)'),
    37: (1, '元・ダームの町の北東', '(formerly Northeast of Dharm)'),
    40: (1, '元・神殿の北、元・名も無き洞窟', '(formerly North of Shrine / Nameless Cave)'),
    43: (1, '元・山の麓', '(formerly Foot of the Mountain)'),
    48: (1, '元・南東の遺跡', '(formerly Southeast Ruins)'),
    63: (1, '元・隠しエリア', '(formerly Hidden Area)'),
    66: (1, '元・森林街道', '(formerly Forest Road)'),
    67: (1, '元・山麓街道', '(formerly Foothill Road)'),
    68: (1, '元・岩場街道', '(formerly Rocky Road)'),
    80: (1, '元・きのこの森２', '(formerly Mushroom Forest 2)'),
    81: (1, '元・きのこの森３', '(formerly Mushroom Forest 3)'),
    82: (1, '元・きのこの森４', '(formerly Mushroom Forest 4)'),
    83: (1, '元・きのこの森５', '(formerly Mushroom Forest 5)'),
    84: (1, '元・きのこの森６', '(formerly Mushroom Forest 6)'),
}

SUBEVENT_MESSAGE_FIXES: dict[int, tuple[int, str, str]] = {
    139: (1, '有効な期間を過ぎました', 'The time window for this event has passed.'),
}


# ---------------------------------------------------------------------------
# 2. UI MSB Tables: camp_static_msg.msb, title_help.msb, battle_static_msg.msb
# ---------------------------------------------------------------------------

MSB_SLOT_FIXES: dict[str, dict[int, tuple[str, str]]] = {
    'data/msg/camp_static_msg.msb': {
        128: (
            '「U/D・Case」「L/R・Alphabet」「B・Back」',
            '[U/D: Case] [L/R: Alphabet] [B: Back]',
        ),
        293: (
            '現在の設定',
            'Current Settings',
        ),
    },
    'data/msg/title_help.msb': {
        6: (
            'Foes are more difficult, so you can enjoy more thrilling battles.',
            'Stronger foes make for more thrilling battles.',
        ),
        10: (
            'Start from scratch. For those who want to enjoy the story.',
            'Start from scratch. Ideal for enjoying the story.',
        ),
        11: (
            'Start in a dungeon. For those who want right into the action.',
            'Start in a dungeon. Ideal for jumping right into battle.',
        ),
    },
    'data/msg/battle_static_msg.msb': {
        9: (
            'Fast Forward',
            'Fast Fwd',
        ),
        42: (
            'Characteristic ability',
            'Trait',
        ),
        48: (
            "Everyone's HP recovered.",
            "No one's HP recovered.",
        ),
        64: (
            'Information on inherited traits after transformation.',
            'Traits inherited after transformation.',
        ),
        65: (
            'Information on inherited abilities after transformation.',
            'Abilities inherited after transformation.',
        ),
        80: (
            '\\cwTransformation Result',
            '\\cwTransform Result',
        ),
    },
}


# ---------------------------------------------------------------------------
# 3. Shared Overflowing Boilerplate Strings across Field / Event Scripts
# ---------------------------------------------------------------------------

SHARED_OVERFLOW_REPLACEMENTS: dict[str, str] = {
    # 265 px single-line overflow across ME_059, ME_097, and 9 field/w*.scripb scripts:
    'you can press the Y button to look into the future.': (
        'press the Y button to look into\\nthe future.'
    ),
    # 238 px single-line boilerplate across SSS29_01..06, EVC*_M, NPC139/229, and field/w*.scripb:
    'You can check its details in your event notes.': (
        'You can check its details in your\\nevent notes.'
    ),
}

# Exact list of scripts containing the shared 265 px overflow line (always fixed)
# Plus we dynamically match SHARED_OVERFLOW_REPLACEMENTS across all scripts so none are missed.


# ---------------------------------------------------------------------------
# 4. Script-Specific DCPB Slot Fixes (Point #1 + Point #2 Multi-Pass)
#    Format: {nitrofs_path: {slot_index: (expected_orig_str, new_str)}}
# ---------------------------------------------------------------------------

DCPB_SLOT_FIXES: dict[str, dict[int, tuple[str, str]]] = {
    # === POINT #1: Tutorial Escape, Flight Tutorial, Typos, Overflows & Orphan \p Pages ===
    'data/script/tutorial/TUT008_03.scripb': {
        4: (
            "It's a good idea to use it to get a hint\\ before\\nmaking your selection.",
            "It's a good idea to get a hint before\\nmaking your selection.",
        ),
    },
    'data/script/tutorial/TUT005_05.scripb': {
        0: (
            'ステスロスの動かし方を知りたいのね？\\nワールドマップの拠点ポイントにいるときに',
            'Want to know how to pilot the Stethelos?\\nWhile standing on a world map point,',
        ),
        1: (
            'Yボタンを押すと、ステスロスに乗ることができるわよ\\nステスロスに乗ると、移動できる場所が増えるから',
            'press the Y button to board the Stethelos.\\nIt lets you reach many new places,',
        ),
        2: (
            '色々な場所に行ってみるといいわ',
            'so try exploring all over the world!',
        ),
    },
    'data/script/tutorial/TUT004_01.scripb': {
        4: (
            "Next, I'll explain what happens when different\\nraces install parts.",
            "Next, I'll explain what happens when\\ndifferent races install parts.",
        ),
    },
    'data/script/tutorial/TUT007_04.scripb': {
        5: (
            'Keep an eye on the turn order when you select\\ntechs to get the upper hand!',
            'Watch the turn order when selecting techs\\nto gain the upper hand!',
        ),
    },
    'data/script/event/purify.scripb': {
        9: (
            "You can't revert any futher from that race.",
            "You can't revert any further from that race.",
        ),
        10: (
            'You will return to being a Human. Is this okay?',
            'You will return to being a Human.\\nIs this okay?',
        ),
        11: (
            'You will return to being an Esper. Is this okay?',
            'You will return to being an Esper.\\nIs this okay?',
        ),
        12: (
            'You will return to being a Cyborg. Is this okay?',
            'You will return to being a Cyborg.\\nIs this okay?',
        ),
        13: (
            'You will return to being a Beastman. Is this okay?',
            'You will return to being a Beastman.\\nIs this okay?',
        ),
        21: (
            'You will return to being a Human. Is this okay?',
            'You will return to being a Human.\\nIs this okay?',
        ),
        22: (
            'You will return to being an Esper. Is this okay?',
            'You will return to being an Esper.\\nIs this okay?',
        ),
        23: (
            'You will return to being a Cyborg. Is this okay?',
            'You will return to being a Cyborg.\\nIs this okay?',
        ),
        24: (
            'You will return to being a Beastman. Is this okay?',
            'You will return to being a Beastman.\\nIs this okay?',
        ),
    },
    'data/script/event/NPC297.scripb': {
        54: ('Error occured', 'Error occurred'),
    },
    'data/script/event/ME_110.scripb': {
        55: (
            'And to pass the checkpoint to the underworld,\\nyou must obtain a \\tc(24)Royal Pass\\tc(1) from the King.',
            'And to pass the underworld checkpoint,\\nyou must get a \\tc(24)Royal Pass\\tc(1) from the King.',
        ),
    },
    'data/script/event/SSS21_05.scripb': {
        23: (
            "I hope we're not just wasting our time, though.",
            "I hope we're not just wasting our time,\\nthough.",
        ),
    },
    'data/script/event/SSS23_07.scripb': {
        18: (
            'Maybe we could look again, if we knew at least \\nwhat kind of monsters to look for.',
            'Maybe we could look again if we knew\\nwhat kind of monsters to look for.',
        ),
    },
    'data/script/symbol/NPC039_M.scripb': {
        6: (
            "Daddy can't get to work ever since that great \\nbig giant appeared on \\tc(16)Pilgrim's Path\\tc(1).",
            "Daddy can't get to work ever since that big\\ngiant appeared on \\tc(16)Pilgrim's Path\\tc(1).",
        ),
        8: (
            "Daddy can't get to work ever since that great \\nbig giant appeared on \\tc(16)Pilgrim's Path\\tc(1).",
            "Daddy can't get to work ever since that big\\ngiant appeared on \\tc(16)Pilgrim's Path\\tc(1).",
        ),
    },
    'data/script/symbol/NPC294_M.scripb': {
        20: (
            'Right now, Grandma is out collecting medicinal\\nherbs.',
            'Right now, Grandma is out gathering\\nmedicinal herbs.',
        ),
    },
    # Awkward mid-sentence orphan trailing \p pages (preserving intentional dramatic pauses)
    'data/script/event/ME_004.scripb': {
        16: (
            'All party members will focus their attacks on\\na single target by using it during an\\pattack.',
            "Use it during an attack to focus the whole\\nparty's assault on a single target.",
        ),
    },
    'data/script/event/ME_054.scripb': {
        21: (
            'The \\tc(24)Remote Control\\tc(1) device for the Stethelos\\nshould be lying around on the\\pfloating continent.',
            "The Stethelos's \\tc(24)Remote Control\\tc(1) should be\\nlying somewhere on the floating continent.",
        ),
        26: (
            "Once that's done, you should call the\\nStethelos with the \\tc(24)Remote Control\\tc(1) to\\pcome back.",
            "Once that's done, use the \\tc(24)Remote Control\\tc(1)\\nto call the Stethelos and return.",
        ),
    },
    'data/script/event/ME_074.scripb': {
        3: (
            'By pressing the Y button again near a map\\npoint, you will disembark to the\\pnearest point.',
            'Press the Y button again near a map point\\nto disembark at the nearest location.',
        ),
    },
    'data/script/event/ME_146.scripb': {
        10: (
            'I think the real reason is that (主人公名) \\nwants to take (仲間名３) to see her\\pgrandfather again.',
            'Really, I think (主人公名) just wants to\\nlet (仲間名３) see her grandfather again.',
        ),
    },
    'data/script/event/ME_157.scripb': {
        136: (
            "Since you already knew about the future, you\\nwouldn't have to waste time on\\puseless things.",
            "Knowing the future ahead of time, you\\nwouldn't waste effort on useless things.",
        ),
        164: (
            'However, if you do save the town this time,\\nthe people of the town will be ignorant of\\pthe danger.',
            'Yet if you save the town now, its people\\nwill remain blind to the danger.',
        ),
    },
    'data/script/event/SSS01_07.scripb': {
        39: (
            'If you mean that Dogra thing in the\\n\\tc(16)Mountain Cave\\tc(1), though, I thought we beat\\pthat already.',
            "If you mean Dogra in the \\tc(16)Mountain Cave\\tc(1),\\nI thought we'd already beaten it.",
        ),
    },
    'data/script/event/SSS09_04.scripb': {
        2: (
            'I caught the worst cold ever when I jumped\\nout of the bath and ran around naked to\\pcool off.',
            'I caught a terrible cold after jumping out\\nof the bath and running naked to cool off.',
        ),
    },
    'data/script/event/SSS12_05.scripb': {
        33: (
            "I can't overlook the possibility that\\nmonsters are using that land as their\\pwatering hole.",
            "I can't ignore the chance that monsters\\nare using that land as a watering hole.",
        ),
    },
    'data/script/event/SSS19_00.scripb': {
        18: (
            "He then switched all the boxes around in the\\nshop, so the shopkeeper couldn't\\pfind anything.",
            "He mixed up all the shop's crates so the\\nshopkeeper couldn't find a thing.",
        ),
    },
    'data/script/event/SSS20_05.scripb': {
        9: (
            'I strengthened the Stethelos armaments for\\nyou, using the power of that monster\\pyou caught.',
            "I upgraded the Stethelos's weapons using\\nthe power of the monster you caught.",
        ),
    },
    'data/script/event/SSS21_07.scripb': {
        27: (
            'If my hypothesis is correct, the power of\\nthe two monsters you caught will improve\\pits output.',
            'If my theory holds, the power of those\\ntwo monsters should boost its output.',
        ),
    },
    'data/script/event/SSS23_02.scripb': {
        83: (
            "Sorry if this sounds strange, but we were\\nwondering if you're a rare kind of\\psnake-lady?",
            'Sorry if this sounds odd, but are you\\nsome rare kind of snake-lady?',
        ),
        88: (
            "But I didn't have any particular talents,\\nso I'm an ordinary snake-woman just like\\pany other.",
            "I had no special talents, so I'm just an\\nordinary snake-woman like any other.",
        ),
    },
    'data/script/event/SSS23_05.scripb': {
        112: (
            "So, if I eat iced chowder, I can enjoy the\\ncreamy lumpy corn goodness I've been\\pmissing?",
            "So iced chowder lets me enjoy that creamy,\\nlumpy corn goodness I've been missing?",
        ),
    },
    'data/script/event/SSS31_04.scripb': {
        12: (
            "I don't want that monster to have died in\\nvain, so I'll make sure to make this\\ptour great.",
            "I won't let that monster's death be in\\nvain. I'll make this tour amazing!",
        ),
    },
    'data/script/event/SSS31_08.scripb': {
        11: (
            'If we use the \\tc(24)Gears of Time\\tc(1), we should be able\\nto get rid of the monster before it\\psettles in.',
            'With the \\tc(24)Gears of Time\\tc(1), we can drive off\\nthe monster before it settles in.',
        ),
    },
    'data/script/event/SSS32_03.scripb': {
        13: (
            'I have you to thank, more than anyone else,\\nfor being able to spread my roots out far\\pand wide.',
            'I owe it to you most of all that I can\\nspread my roots out far and wide.',
        ),
    },
    'data/script/event/SSS33_05.scripb': {
        13: (
            'Is it truly your intention to keep turning\\nback time and redoing everything in\\pyour life?',
            'Do you truly mean to keep turning back\\ntime and redoing everything in life?',
        ),
    },
    'data/script/symbol/NPC025_M.scripb': {
        7: (
            'A giant fairy monster is making mischief in\\nthe \\tc(16)Coastal Crossroads\\tc(1) and giving\\peveryone trouble.',
            'A giant fairy monster is causing trouble\\nfor everyone at the \\tc(16)Coastal Crossroads\\tc(1).',
        ),
        9: (
            'A giant fairy monster is making mischief in\\nthe \\tc(16)Coastal Crossroads\\tc(1) and giving\\peveryone trouble.',
            'A giant fairy monster is causing trouble\\nfor everyone at the \\tc(16)Coastal Crossroads\\tc(1).',
        ),
    },
    'data/script/symbol/NPC027_M.scripb': {
        1: (
            'The old man who runs the item shop has a\\nmachine that can turn monsters back\\pinto humans.',
            'The old man at the item shop has a machine\\nthat turns monsters back into humans.',
        ),
        3: (
            'The old man who runs the item shop has a\\nmachine that can turn monsters back\\pinto humans.',
            'The old man at the item shop has a machine\\nthat turns monsters back into humans.',
        ),
    },
    'data/script/symbol/NPC197_M.scripb': {
        16: (
            "I heard there's a ghostly monster attacking\\neveryone who passes through the\\p\\tc(16)South Staircase\\tc(1).",
            'I hear a ghostly monster attacks anyone\\npassing through the \\tc(16)South Staircase\\tc(1).',
        ),
        18: (
            "I heard there's a ghostly monster attacking\\neveryone who passes through the\\p\\tc(16)South Staircase\\tc(1).",
            'I hear a ghostly monster attacks anyone\\npassing through the \\tc(16)South Staircase\\tc(1).',
        ),
    },
    'data/script/symbol/NPC205_M.scripb': {
        6: (
            'I feel sorry for the giant skeleton in\\nthe \\tc(16)Mushroom Forest\\tc(1) still lingering in\\pthis world.',
            'I pity the giant skeleton still lingering\\nin the \\tc(16)Mushroom Forest\\tc(1).',
        ),
        8: (
            'I feel sorry for the giant skeleton in\\nthe \\tc(16)Mushroom Forest\\tc(1) still lingering in\\pthis world.',
            'I pity the giant skeleton still lingering\\nin the \\tc(16)Mushroom Forest\\tc(1).',
        ),
    },
    'data/script/symbol/NPC215_M.scripb': {
        6: (
            'I heard a giant canine made its den in the\\n\\tc(16)Dark Cave\\tc(1) and is plotting to do\\pterrible things.',
            'I heard a giant hound made its den in the\\n\\tc(16)Dark Cave\\tc(1), plotting terrible things.',
        ),
        8: (
            'I heard a giant canine made its den in the\\n\\tc(16)Dark Cave\\tc(1) and is plotting to do\\pterrible things.',
            'I heard a giant hound made its den in the\\n\\tc(16)Dark Cave\\tc(1), plotting terrible things.',
        ),
    },
    'data/script/symbol/NPC235_M.scripb': {
        5: (
            'Should you ever pass through Stratus,\\nthe city above the clouds, please be sure\\pto visit.',
            'If you ever pass through Stratus, the city\\nabove the clouds, please do visit.',
        ),
    },

    # === POINT #2: Context- & Speaker-Aware Translations of Untranslated Event / Sub-Event / NPC Scripts ===
    'data/script/event/ME_055.scripb': {
        0: ('ああ、それと。', 'Oh, one more thing.'),
        1: ('？', 'Huh?'),
        2: (
            '浮遊大陸から戻ったら、一度、\\nイレムの町に顔を出してやれ。',
            'After you return from the floating\\ncontinent, stop by \\tc(16)Irem\\tc(1).',
        ),
        3: (
            'おおばばさまが、お前達に\\n会いたがっていたからな。',
            "Grandma was saying she'd like to see you.",
        ),
        4: ('はい！', 'Got it!'),
    },
    'data/script/event/ME_073.scripb': {
        1: (
            '発掘ポイントをミニマップ上に\\n表示しますか？',
            'Display excavation points on the\\nminimap?',
        ),
        3: ('発掘ポイントを表示する', 'Show excavation points'),
        4: ('発掘ポイントを表示しない', "Don't show them"),
    },
    'data/script/field/w001.scripb': {
        1: (
            '発掘ポイントをミニマップ上に\\n表示しますか？',
            'Display excavation points on the\\nminimap?',
        ),
        3: ('発掘ポイントを表示する', 'Show excavation points'),
        4: ('発掘ポイントを表示しない', "Don't show them"),
    },
    'data/script/event/ME_079_1.scripb': {
        0: ('「ムオン」を入手した。', 'Obtained "Muon".'),
        1: ('「タイムズ・ギア」を入手した。', 'Obtained "Gears of Time".'),
        2: ('「過去ワープ」を入手した。', 'Obtained "Past Warp".'),
        3: ('「浄化マシン」を入手した。', 'Obtained "Flush-O-Matic".'),
        4: ('「サモン」を入手した。', 'Obtained "Summon".'),
        5: ('「ロケットエンジン」を入手した。', 'Obtained "Rocket Engine".'),
        6: ('「通信機」を入手した。', 'Obtained "Communicator".'),
        7: ('「メタモル」を入手した。', 'Obtained "Metamor".'),
        8: ('いずれ、', 'Someday,'),
        9: (
            'そなた等の旅の役に立つ事も\\nあるであろう。',
            "I'm sure it will prove useful on your\\njourney.",
        ),
        10: ('分かりました。', 'Understood. Thank you.'),
        11: ('ではもう行かれるがよい。', 'Well then, off you go.'),
        12: (
            '世界の未来、\\nしかと託しましたぞ。',
            'I entrust the future of the world to\\nyour hands.',
        ),
    },
    'data/script/event/ME_079_2.scripb': {
        0: ('「ムオン」を入手した。', 'Obtained "Muon".'),
        1: ('「タイムズ・ギア」を入手した。', 'Obtained "Gears of Time".'),
        2: ('「過去ワープ」を入手した。', 'Obtained "Past Warp".'),
        3: ('「浄化マシン」を入手した。', 'Obtained "Flush-O-Matic".'),
        4: ('「サモン」を入手した。', 'Obtained "Summon".'),
        5: ('「ロケットエンジン」を入手した。', 'Obtained "Rocket Engine".'),
        6: ('「通信機」を入手した。', 'Obtained "Communicator".'),
        7: ('「メタモル」を入手した。', 'Obtained "Metamor".'),
        8: ('少し眠るかの…', "I think I'll rest my eyes a bit..."),
        9: ('おおばばさま！', 'Grandma!'),
        10: ('ほっ…\\n眠っただけだ。', "Whew...\\nShe's just asleep."),
    },
    'data/script/event/ME_104.scripb': {
        2: (
            'まだ使えそうなパーツが\\n残ってるかも知れないな。',
            'There might still be some usable parts\\nleft behind.',
        ),
        3: ('もう一度、砂漠に戻ろう。', "Let's head back to the desert."),
    },
    'data/script/event/ME_105.scripb': {
        5: ('駆動エンジンを取り付けました。', 'Installed the Drive Engine.'),
        6: ('過去ワープを取り付けました。', 'Installed the Past Warp.'),
        7: ('未来ワープを取り付けました。', 'Installed the Future Warp.'),
        8: ('カプセルホテルを取り付けました。', 'Installed the Capsule Hotel.'),
        9: ('発掘システムを取り付けました。', 'Installed the Excavator.'),
        10: ('スカウトシステムを取り付けました。', 'Installed the Scouter System.'),
        11: ('フリーズシステムを取り付けました。', 'Installed the Timestop Device.'),
        12: ('警戒システムを取り付けました。', 'Installed the Threat Detector.'),
        13: ('レーダーシステムを取り付けました。', 'Installed the Radar Array.'),
        14: ('ジュークボックスを取り付けました。', 'Installed the Jukebox.'),
    },
    'data/script/event/ME_144.scripb': {
        0: ('乗り遅れた者はいないな？', 'Everyone made it aboard?'),
        1: ('はい', 'Yes!'),
        2: ('これから、バイパーに向かいます', "We're heading for \\tc(16)Viper\\tc(1) now."),
        3: ('ムオン！', 'Muon!'),
    },
    'data/script/event/ME_165.scripb': {
        4: (
            '聖なるオイルと超合金を\\n見つけたら持ってきなされ',
            'Should you find \\tc(24)Sacred Oil\\tc(1) and \\tc(24)Superalloy\\tc(1),\\nbring them to me.',
        ),
        5: (
            'ワシが\\n聖なる防具を作ってやるからの',
            'I shall forge you a sacred shield with\\nthem.',
        ),
    },
    'data/script/event/ME_166.scripb': {
        4: ('持ち物を整理してきなされ', 'Please make some room in your inventory.'),
        5: ('持ち物を整理してきたようじゃな', "Ah, you've cleared some space, I see."),
        6: ('では、聖防具を作ってやろう', 'Very well. Let me forge the sacred shield.'),
        7: (
            '…我ながら良い出来じゃ\\nほれ、持っていきなされ',
            '...Fine work, even by my standards.\\nHere, take it.',
        ),
    },
    'data/script/event/SSS04_02.scripb': {
        0: ('事故を防ぐ', 'Prevent the breakdown'),
        1: ('？？？', '???'),
        2: ('手合わせする', 'Challenge Melrose'),
        3: ('今は何もしない', "Don't do anything right now"),
        4: ('タイムズ・ギアポイントが １ 以上必要です', '1 or more positive Time Points required.'),
        5: ('タイムズ・ギアポイントが １ 以上必要です', '1 or more positive Time Points required.'),
        6: ('ヒント１', "You see a future where Nemesis is in\\nMelrose's house."),
        7: ('ヒント２', 'You see a future where Melrose comes to\\nan understanding.'),
        8: (
            '…やっぱり、\\nタイムズギアを使って、',
            'Still, I think we should use the\\n\\tc(24)Gears of Time\\tc(1)...',
        ),
        9: ('バトルトレーナーを直そう', 'and fix the Battle Trainer.'),
        10: ('なに？', 'What?'),
        11: (
            'あたしの意見が\\n信用出来ないってわけ？',
            "You don't trust my judgment?\\nIs that what you're saying?",
        ),
        12: ('そうじゃない', "That's not it."),
        13: (
            'ただ、\\nいちまつの不安を感じただけだ',
            "I just have a nagging bad feeling about\\nthis, that's all.",
        ),
        14: (
            '…それ、信用出来ないって\\n言ってるのと同じだと思う',
            "...I'm pretty sure that's the same as\\nsaying you don't trust her.",
        ),
        15: ('ま、いいじゃねぇか', 'Eh, who cares?'),
        16: (
            'パパッと過去に行って、\\n直して来ようぜ',
            "Let's just hop back in time and get it\\nfixed real quick!",
        ),
        17: (
            'とりあえず、そこの窓から、\\n家の中の様子を見てみよう',
            "First, let's peek through that window and\\nsee what's going on inside.",
        ),
        18: ('そうね', 'Good idea.'),
        19: ('じゃあ、一度、試してみるか', 'All right, I guess we could give it a try...'),
        20: ('その意気、その意気', "That's the spirit!"),
        21: (
            'あんたの口車に\\n期待してるからね',
            "I'm counting on that silver tongue of\\nyours!",
        ),
        22: ('何でだよ！', 'Hey, wait a minute!'),
        23: (
            '手合わせするだけで納得するって\\n言ったじゃないか！',
            'You said a sparring match alone would\\nconvince him!',
        ),
        24: ('…だまされた', "...I've been had."),
    },
    'data/script/event/SSS04_08.scripb': {
        0: (
            'しばらく会わない間に、\\n強くなったな、お前達。',
            "You've all gotten a lot stronger since I\\nlast saw you.",
        ),
        1: ('俺の完敗だ。', 'You beat me fair and square.'),
        2: ('４対１なんだ。', 'It was four against one.'),
        3: ('これくらいは出来て当然だよ。', "We'd better be able to pull that off."),
        4: (
            'それでも、こんなに早く追い\\n詰められるとは思ってなかった。',
            'Even so, I never thought you would push\\nme into a corner that fast.',
        ),
        5: (
            'こいつで、\\n訓練を重ねて来たつもりだが、',
            "I thought I'd been keeping sharp with\\nthis machine, too...",
        ),
        6: ('俺もそろそろロートルか。', "Guess I'm finally getting over the hill."),
        7: ('…年のせいじゃないよ。', "...It's not your age."),
        8: ('経験の差だ。', "It's a difference in experience."),
        9: ('経験？', 'Experience?'),
        10: ('ああ。', 'Yeah.'),
        11: (
            'バトルトレーナーは、安全に\\n訓練を行うには、いい道具だ。',
            'The Battle Trainer is a great tool for\\nsafe training.',
        ),
        12: ('でも、こいつには、', "But it's missing..."),
        13: (
            '強くなる為に、一番、\\n大事なものが欠けてる。',
            'the single most important thing you need\\nto grow stronger.',
        ),
        14: ('命の測り方だな。', 'The weight of a real fight for your life.'),
        15: (
            'それは、こいつを開発した俺が\\n一番よく知っている。',
            'I built this thing--nobody knows that\\nbetter than I do.',
        ),
        16: ('最後の線を見極められるのは、', 'You can only learn where that final line\\nlies'),
        17: (
            '実際に、命のやりとりを\\n経験した事がある人間だけだ。',
            'by actually putting your life on the line\\nin real combat.',
        ),
        18: (
            'それは、この町にいる子供達も\\n同じじゃないかと思うんだ。',
            'And I think the same goes for the kids\\nin this town.',
        ),
        19: ('この町の子供達も？', 'The kids here, too?'),
        20: (
            '俺の見た限り、ディオール達は、\\nもう十分に基礎を身に付けてる。',
            "From what I've seen, Dior and the others\\nalready have the basics down solid.",
        ),
        21: (
            '後は、\\n実際に魔物と向かい合って、',
            'From here on out, they just need to face\\nreal monsters',
        ),
        22: ('経験を積んでいくしかない。', 'and build experience for themselves.'),
        23: (
            'メルローズには悪いけど、\\nこいつは、もう、',
            'No offense, Melrose, but this machine...',
        ),
        24: (
            'この町に絶対に必要なもの\\nじゃなくなったんだよ。',
            "isn't something this town can't live\\nwithout anymore.",
        ),
        25: (
            '確かに、\\nお前の言う通りかも知れないな。',
            'Hmph... You might actually have a point\\nthere.',
        ),
        26: (
            'だが、ディオール達は、\\nまだまだ子供だ。',
            'Still, Dior and the rest are just kids.',
        ),
        27: (
            '実戦に出すには、\\nまだ早すぎる。',
            "It's too soon to throw them into real\\nbattle.",
        ),
        28: ('でも、いつまでも、', 'Maybe so, but'),
        29: (
            'お前の手元においてたら、\\n強くはなれないだろ。',
            "they'll never grow strong if you keep\\nthem under your wing forever.",
        ),
        30: ('現に、おれ達は、', 'Look at us, after all--'),
        31: (
            'お前の下を離れて強くなって\\n帰って来たじゃないか。',
            "we left your care and came back stronger,\\ndidn't we?",
        ),
        32: ('それは、そうだが…。', 'Well, when you put it like that...'),
        33: ('何も、\\n今すぐ、', "I'm not saying you have to"),
        34: (
            'あいつ達を突き離せって\\n言ってるんじゃない。',
            'cut them loose right this second.',
        ),
        35: ('少しだけ、', 'Just try taking a step back'),
        36: (
            '遠くから見守るようにして\\nあげたらどうだと言ってるんだ。',
            'and watching over them from a little\\nfurther away.',
        ),
        37: (
            'そうして、\\nお前が信頼してやれば、',
            'If you show them that you trust them,',
        ),
        38: (
            'あいつ達も\\nきっと応えてくれるよ。',
            "I know they'll live up to it.",
        ),
        39: (
            '…まさか、お前に\\n説教されるようになるなんてな。',
            "...Never thought I'd see the day you'd be\\nlecturing me.",
        ),
        40: ('分かってくれたのか？', 'So you understand?'),
        41: ('ああ。', 'Yeah.'),
        42: ('だが、\\nお前が何と言おうと、', 'Still, no matter what you say,'),
        43: (
            'バトルトレーナーは、\\n修理して見せる。',
            "I'm going to fix this Battle Trainer.",
        ),
        44: (
            '人間と違って、こいつは俺が手を\\nかけないと成長出来ないからな。',
            "Unlike people, a machine can't grow\\nunless I put my own hands to it.",
        ),
        45: ('次に戻って来た時には、', 'Next time you come back,'),
        46: (
            '見違えるようなマシンに\\n仕上げといてやる。',
            "you won't even recognize what a beast\\nI've turned it into.",
        ),
        47: (
            'だから、お前達も、\\n未来を救う為にがんばるんだぞ。',
            "So you kids keep giving it all you've got\\nto save the future, hear me?",
        ),
        48: ('分かってる。', 'Got it.'),
        49: ('じゃ、\\nおれ達は、もう行くから。', "Well then, we'd better get going."),
        50: ('ああ。気を付けてな。', 'Right. Stay safe out there.'),
    },
    'data/script/event/SSS04_09.scripb': {
        0: (
            '…本当に、\\nあれで良かったんだろうか。',
            '...I wonder if we really did the right\\nthing.',
        ),
        1: ('いいんじゃない？', "I'd say so!"),
        2: (
            'メルローズも\\n元気になったみたいだしさ。',
            "Melrose looked like he's got his spirit\\nback, too.",
        ),
        3: (
            'でもな、今日の事がきっかけで、\\nメルローズが、',
            'Yeah, but what if today makes Melrose',
        ),
        4: (
            'ディオール達に危険な行動を\\nとるのを許したりしたら。',
            'let Dior and the others take dangerous\\nrisks?',
        ),
        5: (
            'その辺は、メルローズが\\nうまくやると思うわ。',
            "I'm sure Melrose will handle that just\\nfine.",
        ),
        6: ('うん。', 'Uh-huh.'),
        7: (
            'あんたと(仲間名１)を無事に\\n大きくしたんだもんね。',
            "He raised you and (仲間名１) safe and\\nsound, didn't he?",
        ),
        8: ('…そう、だよな。', "...Yeah, you're right."),
    },
    'data/script/event/SSS07_00.scripb': {
        0: ('「ムオン」を入手した。', 'Obtained "Muon".'),
        1: ('「タイムズ・ギア」を入手した。', 'Obtained "Gears of Time".'),
        2: ('「過去ワープ」を入手した。', 'Obtained "Past Warp".'),
        3: ('「浄化マシン」を入手した。', 'Obtained "Flush-O-Matic".'),
        4: ('「サモン」を入手した。', 'Obtained "Summon".'),
        5: ('「ロケットエンジン」を入手した。', 'Obtained "Rocket Engine".'),
        6: ('「通信機」を入手した。', 'Obtained "Communicator".'),
        7: ('「メタモル」を入手した。', 'Obtained "Metamor".'),
        8: ('「駆動エンジン」を入手した。', 'Obtained "Drive Engine".'),
        9: ('「カオス城の鍵」を入手した。', 'Obtained "Chaos Castle Key".'),
        10: ('「ホバーエンジン」を入手した。', 'Obtained "Hover Engine".'),
        11: ('「未来ワープ」を入手した。', 'Obtained "Future Warp".'),
        12: ('「次元ワープ」を入手した。', 'Obtained "Dimension Warp".'),
        13: ('「次元ワープ」を入手した。', 'Obtained "Dimension Warp".'),
        14: ('「エクスカリバー」を入手した。', 'Obtained "Excalibur".'),
        15: ('「通行証」を入手した。', 'Obtained "Royal Pass".'),
        16: ('「アシュラの塔の鍵」を入手した。', 'Obtained "Ashura Tower Key".'),
        17: ('「剣」を入手した。', 'Obtained "Sword".'),
        18: ('「聖剣マサムネ」を入手した。', 'Obtained "Masamune".'),
        19: ('「聖剣くさなぎの剣」を入手した。', 'Obtained "Kusanagi".'),
        20: ('「イージスの盾」を入手した。', 'Obtained "Aegis Shield".'),
        21: ('「高性能爆弾」を入手した。', 'Obtained "High Explosives".'),
        26: (
            '水底に沈んだレイの町\\n水中を泳ぐ３匹のサハギン',
            'The sunken town of Lei beneath the sea,\\nthree Sahagin gliding through the depths...',
        ),
        27: (
            '難破船\\n姿を変えていく人々',
            'A shipwreck...\\nPeople changing form...',
        ),
        28: (
            'デューンの脳裏に、\\n以前に見た光景が',
            'Visions of scenes he had witnessed before',
        ),
        29: (
            '次々と浮かんでは\\n消えて行った…。',
            "flashed one after another through Dune's\\nmind, then faded away...",
        ),
        30: ('！\\nそうか！', "!\\nThat's it!"),
    },
    'data/script/event/SSS07_01.scripb': {
        0: ('メルローズが仲間になった', 'Melrose joined the party.'),
        1: ('(仲間名３)が仲間になった', '(仲間名３) joined the party.'),
        2: ('フレイヤが仲間になった', 'Freyja joined the party.'),
        3: ('クロノスが仲間になった', 'Cronus joined the party.'),
        4: ('おおばばさまが仲間になった', 'Grandma joined the party.'),
        5: ('ディオールが仲間になった', 'Dior joined the party.'),
        6: ('ネメシスが仲間になった', 'Nemesis joined the party.'),
        7: ('シャルルが仲間になった', 'Charles joined the party.'),
        8: ('ズカウバが仲間になった', 'Zkauba joined the party.'),
        9: ('マサムネが仲間になった', 'Masamune joined the party.'),
        13: ('メルローズが仲間からはずれた', 'Melrose left the party.'),
        14: ('フレイヤが仲間からはずれた', 'Freyja left the party.'),
        15: ('ディオールが仲間からはずれた', 'Dior left the party.'),
        16: ('ネメシスが仲間からはずれた', 'Nemesis left the party.'),
        20: ('…何だ、今のは？', '...What was that just now?'),
        21: ('どうかしたの、デューン？', 'Is something wrong, Dune?'),
        22: (
            'いや…\\nタイムズギアの故障かな…？',
            'No...\\nMaybe the Gears of Time are acting up?',
        ),
        23: ('？？？。', '???'),
    },
    'data/script/event/SSS11_02.scripb': {
        4: ('タイムズ・ギアを使う', 'Use the Gears of Time'),
        5: ('？？？', '???'),
        6: ('タイムズ・ギアポイントが １ 以上必要です', '1 or more positive Time Points required.'),
        7: ('タイムズ・ギアポイントが １ 以上必要です', '1 or more positive Time Points required.'),
        8: ('タイムズ・ギアを使わない', "Don't use the Gears of Time"),
        9: ('何もしない', "Don't do anything right now"),
        12: ('喜んでいる男の未来が見えた', 'You see a future where the man rejoices.'),
        13: (
            'おののいている男の\\n未来が見えた',
            'You see a future where the man shudders\\nin terror.',
        ),
        14: ('分かった', 'All right.'),
        15: (
            '過去に戻って、\\n指輪を取り戻そう',
            "Let's go back in time and get the ring\\nbefore it happens.",
        ),
        16: ('ほんと？', 'Really?'),
        17: ('ああ', 'Yeah.'),
        18: (
            '俺も、思い出を大事にしたい\\n気持ちは一緒だからな',
            'I know how important it is to hold on to\\nprecious memories, too.',
        ),
        19: ('ありがとう、(主人公名)！', 'Thanks, (主人公名)!'),
        20: ('…ああ、面倒くせぇ', '...Ugh, what a pain.'),
        21: ('本当に使いやがったよ', 'He actually went and used them.'),
        22: (
            '…(主人公名)は、(仲間名３)に甘いから',
            '...(主人公名) always has a soft spot for\\n(仲間名３).',
        ),
        23: ('さてと、指輪は', "Now then, where's the ring..."),
        24: ('あ！\\nあれじゃない？', "Ah!\\nIsn't that it?!"),
        25: ('あれ？', 'Wait, over there?'),
        26: ('ギャーオエエエエエ', 'Screeeeawk!!'),
        27: (
            'ほら、あそこの鳥、\\n指輪を食べようとしてる！',
            "Look, that bird's about to swallow the\\nring!",
        ),
        28: ('…', '...'),
        29: ('…', '...'),
        30: (
            'ちょ、ちょっと！\\nどこ行くのよ、あんた達！',
            "H-hey!\\nWhere do you think you're going?!",
        ),
        31: (
            'いや、思ったより、\\n鳥がでけぇからよ',
            "Well, that bird's a lot bigger than I\\nexpected...",
        ),
        32: (
            '指輪は、洗えば、\\nそれでいいかなと思って',
            "I was thinking... maybe washing the ring\\noff would've been fine after all.",
        ),
        33: (
            'ここまで来て、\\nそんな情けないこと言わない！',
            "Don't talk like a coward after we came\\nall this way!",
        ),
        34: ('ほら、行くよ！', "Come on, let's go!"),
        35: ('やっぱり、ダメだ', "No, I still can't do it."),
        36: (
            'あたしが、\\nこんなにお願いしてるのに？',
            "Even when I'm asking you this nicely?",
        ),
        # Fixes vanilla JP macro typo '(主人公名３)' -> '(仲間名３)'!
        37: ('分かってくれ、(主人公名３)', 'Try to understand, (仲間名３).'),
        38: (
            'タイムズ・ギアを使えば、確かに、\\n過去を変えることができる',
            'Sure, the Gears of Time can let us change\\nthe past.',
        ),
        39: (
            'だからこそ、その力を、\\n軽々しく使うわけにはいかないんだ',
            "And that's exactly why we can't go using\\nthat power lightly.",
        ),
        40: ('…わかった', '...Fine, I get it.'),
        41: (
            'それはそうと、\\nこの指輪は、誰が拾うんだ？',
            "That reminds me... who's actually going\\nto pick up the ring?",
        ),
        42: ('…', '...'),
        43: ('…', '...'),
        44: ('…', '...'),
        45: ('…おれかよ', '...Me, huh?'),
    },
    'data/script/event/SSS14_06.scripb': {
        0: ('…結構、\\n入ってるな。', "...Whoa, there's quite a haul in here."),
        1: (
            'これだけのお宝を売りゃ、\\nいい装備をそろえられるぜ？',
            'If we sell this loot, we can score some\\nnice gear!',
        ),
        2: (
            'おいしいものも\\nたくさん食べられる！',
            'And eat all the good food we want!',
        ),
        3: (
            '…お前達、\\n当初の目的を忘れてないか？',
            "...You two haven't forgotten why we came\\nhere in the first place, have you?",
        ),
        4: ('グルルルル…。', 'Grrrrr...'),
        5: ('？', 'Huh?'),
        6: ('グガアアアアアア！', 'Graaaaaaar!'),
        7: ('！！', 'Whoa!!'),
    },
    'data/script/event/SSS26_00.scripb': {
        2: ('出かける前に戻る', 'Go back before he left'),
        3: ('普通に連れ戻す', 'Bring him back normally'),
        4: (
            '父親があっさり連れ戻される\\n未来が見えた',
            'You see a future where you bring their\\nfather back without any trouble.',
        ),
        5: (
            '巨大な魔物と戦っている\\n未来が見えた',
            "You see a future where you're fighting a\\ngiant monster.",
        ),
    },
    'data/script/event/SSS31_03.scripb': {
        45: (
            '…悪く思うなよ\\nこれも人助けだ',
            "...Don't take it personally.\\nWe're doing this to help someone out.",
        ),
    },
    'data/script/event/SSS33_10.scripb': {
        0: ('お帰り、(主人公名)', "Ah, you've returned, (主人公名)."),
        1: (
            'キミ達のおかげで、\\n痛みも大分、やわらいだよ',
            'Thanks to you, the pain has eased\\nconsiderably.',
        ),
        2: ('？\u3000\\nおれ達は、', 'Huh?\\nAll we did was'),
        3: (
            '難破船の中に住み着いてた\\n魔物を倒しただけだけど',
            'defeat the monster that had made its nest\\ninside the shipwreck.',
        ),
        4: ('きっと、\\nそのせいだね', "I'm sure that was why."),
        5: (
            '突然、難破船が軽くなって、重石が\\n取れたように浮き上がったんだ',
            'All at once, the wreck grew light and\\nfloated up as if a weight had lifted.',
        ),
        6: ('じゃあ、傷口も', 'Then your wound...'),
        7: (
            'いずれは、ふさがると思う\\nそうだ、忘れるところだった',
            'In time, it should heal over.\\nOh, I nearly forgot.',
        ),
        8: ('これを', 'Take this.'),
        9: ('…このヨロイは？', '...This armor?'),
        10: ('キミへの感謝の気持ちだ', 'A token of my gratitude to you.'),
        11: (
            '旅の役に立つと思うから、\\n受け取ってほしい',
            'It should serve you well on your journey.\\nPlease, accept it.',
        ),
        12: (
            '分かった。\\nありがたく受け取っておくよ',
            "Got it.\\nWe'll accept it with thanks.",
        ),
        13: ('それじゃ、気を付けて', 'Well then, take care.'),
        14: ('決心は付いたのかい？', 'Have you made up your mind?'),
        15: ('ああ', 'Yeah.'),
        16: (
            'お前の助言にしたがって、\\n過去に戻るのはやめる事にした',
            "We'll follow your advice and not go back\\nin time.",
        ),
        17: ('そう…', 'I see...'),
        18: (
            'おれ達のせいで\\n傷口が広がったのに、すまない',
            'I am sorry our fighting made your wound\\neven worse.',
        ),
        19: ('気にする事はないよ', 'Pay it no mind.'),
        20: (
            'さっきも言ったように、\\n命に関るような傷じゃないからね',
            'As I told you before, it is not a wound\\nthat threatens my life.',
        ),
        21: ('それより、これを', 'More importantly, take this.'),
        22: ('…この葉は？', '...This leaf?'),
        23: (
            'わたしの為に、禁忌をおかさないで\\nくれたキミへの感謝の気持ちだ',
            'A token of my thanks for not breaking\\ntaboo on my account.',
        ),
        24: (
            '旅のお供に、持って行ってほしい',
            'Please carry it with you on your travels.',
        ),
        25: (
            '分かった\\nありがたく受け取っておくよ',
            "Got it.\\nWe'll accept it with thanks.",
        ),
        26: ('それじゃ、気を付けて', 'Well then, take care.'),
    },
    'data/script/event/SSS_Crank.scripb': {
        0: ('依頼クリア！', 'Request complete!'),
    },
    # Untranslated live NPC / EVC scripts uncovered by full ROM scan
    'data/script/symbol/NPC237_M.scripb': {
        1: ('どうです、手に入りましたか？', 'Well then, did you manage to obtain it?'),
        2: (
            '魔物の骸を調べ終わるまで\\nもう少しかかる',
            "It will take a little longer to finish\\nexamining the monster's remains.",
        ),
    },
    'data/script/symbol/NPC230_M.scripb': {
        1: ('おおばばさまが、', 'Grandma...'),
        2: (
            'フレイヤちゃんを助けに\\n洞窟に行っちゃった、',
            'went into the cave all by herself to\\nrescue Freyja!',
        ),
        3: (
            'ウエーン、\\n魔物にやられちゃうよー',
            'Waaah! The monsters are gonna get her!',
        ),
        4: (
            'おおばばさまが無茶をしないで\\n本当に良かったです',
            "I'm so glad Grandma didn't do anything\\nreckless.",
        ),
    },
    'data/script/symbol/NPC233_M.scripb': {
        1: (
            '無事でよかったわ。\\n私、お礼が言いたくて……',
            "I'm so glad you're safe.\\nI wanted to thank you...",
        ),
        2: (
            'こんなステキな人達と\\n住めるなんて',
            'To think I get to live among such\\nwonderful people...',
        ),
        3: (
            '私、村を護る為に頑張ります。',
            "I'll do my best to protect this village.",
        ),
    },
    'data/script/symbol/NPC238_M.scripb': {
        1: (
            'ステスロスがないと\\nわしらだけでは協力できぬぞ。',
            "Without the Stethelos, there's nothing we\\ncan do to help on our own.",
        ),
    },
    'data/script/symbol/NPC241_M.scripb': {
        1: ('ああ\\nああああ', 'Ngh...\\nAaaagh...'),
    },
    'data/script/symbol/EVC046_M.scripb': {
        1: ('正規軍なんかくたばっちまえ！', 'Down with the Regular Army!'),
    },
    'data/script/symbol/EVC047_M.scripb': {
        1: ('正規軍なんかくたばっちまえ！', 'Down with the Regular Army!'),
    },
    'data/script/symbol/EVC059_M.scripb': {
        6: ('しかし、持ち物がいっぱいだった…', 'However, your inventory is full...'),
        7: ('…あれ？\\n何か落ちてる', "...Huh?\\nSomething's lying on the ground."),
        8: ('…形見にもらっとくか', "...Guess I'll keep it as a memento."),
    },
    'data/script/symbol/EVC061_M.scripb': {
        5: ('持ち物を整理してこないと', 'I need to make room in my inventory first.'),
    },
}


def _validate_dialogue_string(path: str, slot_idx: int, text: str, iwa_font: dict[str, object]) -> int:
    """Validate CP932 encoding, escapes, tags, line count, and NFTR pixel width. Returns max px."""
    text.encode('cp932')
    assert not BAD_ESC_RE.search(text), f'Bad escape in {path} #{slot_idx}: {text!r}'
    # Check balanced \tc(...) tags (every non-\tc(1) color open closed by \tc(1))
    tags = TAG_RE.findall(text)
    if tags:
        opens = sum(1 for t in tags if t != '\\tc(1)')
        closes = sum(1 for t in tags if t == '\\tc(1)')
        assert opens == closes, f'Unbalanced \\tc tags in {path} #{slot_idx}: {text!r}'
    # Check no stray untranslated JP characters outside valid name macros
    clean_chk = strip_control_tags(text)
    for m in NAME_MACROS:
        clean_chk = clean_chk.replace(m, '')
    assert not JP_RE.search(clean_chk), f'Stray JP char in {path} #{slot_idx}: {text!r}'

    max_w = 0
    for pg in text.split('\\p'):
        lines = pg.split('\\n')
        assert len(lines) <= 2, f'>2 lines/page in {path} #{slot_idx}: {pg!r}'
        for ln in lines:
            w = measure_dialogue_line_px(ln, iwa_font, 1)
            max_w = max(max_w, w)
            assert w <= MAX_DIALOGUE_LINE_PX, (
                f'Line overflow ({w}px > {MAX_DIALOGUE_LINE_PX}px) in {path} #{slot_idx}: {ln!r}'
            )
    return max_w


def _collect_shared_overflow_targets(
    src_rom: bytes,
    files: dict[str, tuple[int, int, int]],
) -> dict[str, dict[int, tuple[str, str]]]:
    """Find every `.scripb` containing a shared overflowing boilerplate string."""
    out: dict[str, dict[int, tuple[str, str]]] = {}
    for path in sorted(files):
        if not path.endswith('.scripb'):
            continue
        _, off, sz = files[path]
        raw = src_rom[off : off + sz]
        try:
            _, strs, _ = parse_dcpb(raw)
        except Exception:
            continue
        for idx, b in enumerate(strs):
            s = b.decode('cp932', errors='replace')
            repl = SHARED_OVERFLOW_REPLACEMENTS.get(s)
            if repl is not None:
                out.setdefault(path, {})[idx] = (s, repl)
    return out


def apply_translation_fixes(
    src_rom: bytes,
    files: dict[str, tuple[int, int, int]],
    iwa_font: dict[str, object],
    sys_font: dict[str, object],
) -> tuple[dict[str, bytes], dict[str, Any]]:
    """Apply all verified SaGa 3 translation & polish fixes and pixel-verify every modified slot."""
    patched: dict[str, bytes] = {}
    max_dlg_px = 0
    dcpb_slots = 0

    def read_nfs(name: str) -> bytes:
        _, off, sz = files[name]
        return src_rom[off : off + sz]

    # 1. NIDX: data/msg/evt_plc_nam.bin
    plc_recs = parse_nidx(read_nfs('data/msg/evt_plc_nam.bin'))
    for rec_idx, (field_idx, exp_orig, new_str) in EVT_PLC_NAM_FIXES.items():
        actual = plc_recs[rec_idx][field_idx].rstrip(b'\x00').decode('cp932')
        assert actual == exp_orig, f'evt_plc_nam #{rec_idx}.{field_idx} mismatch: {actual!r} != {exp_orig!r}'
        plc_recs[rec_idx][field_idx] = new_str.encode('cp932') + b'\x00'
    patched['data/msg/evt_plc_nam.bin'] = build_nidx(plc_recs, min_fields=2)

    # 2. NIDX: data/event/subevent_message.bin
    sub_recs = parse_nidx(read_nfs('data/event/subevent_message.bin'))
    for rec_idx, (field_idx, exp_orig, new_str) in SUBEVENT_MESSAGE_FIXES.items():
        actual = sub_recs[rec_idx][field_idx].rstrip(b'\x00').decode('cp932')
        assert actual == exp_orig, f'subevent_message #{rec_idx}.{field_idx} mismatch: {actual!r} != {exp_orig!r}'
        sub_recs[rec_idx][field_idx] = new_str.encode('cp932') + b'\x00'
    patched['data/event/subevent_message.bin'] = build_nidx(sub_recs, min_fields=2)

    # 3. MSB files
    msb_slots = 0
    for path, slot_map in MSB_SLOT_FIXES.items():
        ents, trailer = parse_msb(read_nfs(path))
        for idx, (exp_orig, new_str) in slot_map.items():
            raw_slot = ents[idx]
            has_nul = raw_slot.endswith(b'\x00')
            actual = raw_slot.rstrip(b'\x00').decode('cp932')
            assert actual == exp_orig, f'{path} #{idx} mismatch: {actual!r} != {exp_orig!r}'
            w_sys = measure_px(new_str, sys_font, 1) - (1 if new_str else 0)
            if path == 'data/msg/title_help.msb':
                assert w_sys <= MAX_TITLE_HELP_PX, f'{path} #{idx} too wide ({w_sys}px): {new_str!r}'
            elif path == 'data/msg/battle_static_msg.msb':
                assert w_sys <= MAX_BATTLE_HELP_PX, f'{path} #{idx} too wide ({w_sys}px): {new_str!r}'
            ents[idx] = new_str.encode('cp932') + (b'\x00' if has_nul else b'')
            msb_slots += 1
        patched[path] = build_msb(ents, trailer)

    # 4. DCPB scripts (explicit fixes + shared boilerplate overflow wraps)
    merged_dcpb: dict[str, dict[int, tuple[str, str]]] = {
        k: dict(v) for k, v in DCPB_SLOT_FIXES.items()
    }
    shared_targets = _collect_shared_overflow_targets(src_rom, files)
    for path, slot_map in shared_targets.items():
        dst = merged_dcpb.setdefault(path, {})
        for idx, pair in slot_map.items():
            if idx not in dst:
                dst[idx] = pair

    for path in sorted(merged_dcpb):
        slot_map = merged_dcpb[path]
        prefix, strs, is_lz11 = parse_dcpb(read_nfs(path))
        for idx, (exp_orig, new_str) in slot_map.items():
            actual = strs[idx].decode('cp932')
            assert actual == exp_orig, f'{path} #{idx} mismatch: {actual!r} != {exp_orig!r}'
            w = _validate_dialogue_string(path, idx, new_str, iwa_font)
            max_dlg_px = max(max_dlg_px, w)
            strs[idx] = new_str.encode('cp932')
            dcpb_slots += 1
        patched[path] = build_dcpb(prefix, strs, compress=is_lz11)

    stats = {
        'dcpb_files': len(merged_dcpb),
        'dcpb_slots': dcpb_slots,
        'nidx_files': 2,
        'msb_files': len(MSB_SLOT_FIXES),
        'msb_slots': msb_slots,
        'max_dlg_px': max_dlg_px,
    }
    return patched, stats


def expected_translation_files(
    clean_rom: bytes | None = None,
    files: dict[str, tuple[int, int, int]] | None = None,
) -> set[str]:
    """Return the exact set of NitroFS paths modified by `apply_translation_fixes`."""
    out = (
        {'data/msg/evt_plc_nam.bin', 'data/event/subevent_message.bin'}
        | set(MSB_SLOT_FIXES)
        | set(DCPB_SLOT_FIXES)
    )
    if clean_rom is not None and files is not None:
        out |= set(_collect_shared_overflow_targets(clean_rom, files))
    return out


def verify_translation_fixes(
    patched_rom: bytes,
    files: dict[str, tuple[int, int, int]],
    iwa_font: dict[str, object],
    sys_font: dict[str, object],
    clean_rom: bytes | None = None,
    clean_files: dict[str, tuple[int, int, int]] | None = None,
) -> dict[str, Any]:
    """Read back and exhaustively verify every single applied SaGa 3 translation & polish fix."""
    def read_nfs(name: str) -> bytes:
        _, off, sz = files[name]
        return patched_rom[off : off + sz]

    # 1. Verify NIDX tables
    plc_recs = parse_nidx(read_nfs('data/msg/evt_plc_nam.bin'))
    for rec_idx, (field_idx, _, exp_new) in EVT_PLC_NAM_FIXES.items():
        got = plc_recs[rec_idx][field_idx].rstrip(b'\x00').decode('cp932')
        assert got == exp_new, f'Patched evt_plc_nam #{rec_idx}.{field_idx} mismatch: {got!r}'

    sub_recs = parse_nidx(read_nfs('data/event/subevent_message.bin'))
    for rec_idx, (field_idx, _, exp_new) in SUBEVENT_MESSAGE_FIXES.items():
        got = sub_recs[rec_idx][field_idx].rstrip(b'\x00').decode('cp932')
        assert got == exp_new, f'Patched subevent_message #{rec_idx}.{field_idx} mismatch: {got!r}'

    # 2. Verify MSB tables
    checked_msb_slots = 0
    for path, slot_map in MSB_SLOT_FIXES.items():
        ents, _ = parse_msb(read_nfs(path))
        for idx, (_, exp_new) in slot_map.items():
            got = ents[idx].rstrip(b'\x00').decode('cp932')
            assert got == exp_new, f'Patched {path} #{idx} mismatch: {got!r}'
            checked_msb_slots += 1

    # 3. Verify all explicit + shared DCPB script slots
    merged_dcpb: dict[str, dict[int, tuple[str, str]]] = {
        k: dict(v) for k, v in DCPB_SLOT_FIXES.items()
    }
    if clean_rom is not None and clean_files is not None:
        for path, slot_map in _collect_shared_overflow_targets(clean_rom, clean_files).items():
            dst = merged_dcpb.setdefault(path, {})
            for idx, pair in slot_map.items():
                if idx not in dst:
                    dst[idx] = pair

    max_w = 0
    checked_slots = 0
    for path, slot_map in merged_dcpb.items():
        _, strs, _ = parse_dcpb(read_nfs(path))
        for idx, (_, exp_new) in slot_map.items():
            got = strs[idx].decode('cp932')
            assert got == exp_new, f'Patched {path} #{idx} mismatch: {got!r} != {exp_new!r}'
            w = _validate_dialogue_string(path, idx, got, iwa_font)
            max_w = max(max_w, w)
            checked_slots += 1

    return {
        'checked_files': 2 + len(MSB_SLOT_FIXES) + len(merged_dcpb),
        'checked_msb_slots': checked_msb_slots,
        'checked_dcpb_slots': checked_slots,
        'max_dlg_px': max_w,
    }
