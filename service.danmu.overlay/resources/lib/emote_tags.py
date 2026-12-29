"""Opt-in semantic approximations for observed platform emoji text labels.

The native markup-safe normalized comments are preserved; only the dedicated
font's scheduled display text is transformed. This is not a reconstruction
of proprietary sticker artwork. Only exact, deliberately reviewed labels
are handled; unrecognized tokens are left unchanged.
"""
import re

# Independently selected standard Unicode equivalents for real observed tags.
EMOTE_TAGS = {
    '狗头': '🐶',
    '666啊': '👍',
    '一起冲': '💪',
    '气到变形': '😡',
    '富翁': '🤑',
    'emo了': '😔',
    '憨笑': '😄',
    '吃瓜n': '🍉',
    '打call了': '🙌',
    '我裂开了': '😵',
    '泪奔': '😭',
    '金币': '🪙',
    '随份子': '💵',
    '握草': '😮',
    '意难平': '😔',
    '我不理解': '🤔',
    '没眼看': '🙈',
    '皇冠': '👑',
    '怒': '😠',
    '擦汗': '😅',
    '斜眼': '🙄',
    '笑死我了': '😂',
    '放大镜': '🔍',
    '心': '❤',
    '破防': '😢',
    '撒花n': '🎉',
    '快逃': '🏃',
    '亲': '😘',
    '青蛙': '🐸',
    '准时': '⏰',
    '心碎n': '💔',
    '发呆': '😶',
    '喜欢': '❤',
}

# Each branch requires matching brackets; no unbounded matching, no URLs,
# no interpretation of executable Kodi markup. Full-width brackets are the
# normalization layer's escaped form of ASCII brackets.
_TAG = re.compile(r"\[([^\[\]［］〖〗\r\n]{1,16})\]|［([^\[\]［］〖〗\r\n]{1,16})］|〖([^\[\]［］〖〗\r\n]{1,16})〗")


def normalize_emote_tags(text):
    if "[" not in text and "［" not in text and "〖" not in text:
        return text

    def replace(match):
        name = next(group for group in match.groups() if group is not None)
        return EMOTE_TAGS.get(name.casefold(), match.group(0))

    return _TAG.sub(replace, text)
