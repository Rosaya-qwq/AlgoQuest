"""Canonical English commands and their unambiguous, >=3-letter prefixes."""
ALIASES = {
    'help': {'hel'}, 'ping': {'pin'}, 'initialize': {'ini', 'init'},
    'configuration': {'conf', 'config'}, 'current': {'cur'}, 'giveup': {'giv'},
    'submit': {'sub'}, 'pass': {'pas'}, 'ranklist': {'ran', 'rank'},
    'mines': {'min'}, 'emoji': {'emo'}, 'star': {'sta'}, 'contest': {'cont'}, 'rating': {'rat'},
    'search': {'sea'},
    'queue': {'que'}, 'delete': {'del'}, 'remove': {'rem'}, 'add': set(), 'set': set(),
}


def command_aliases(name: str, *localized: str) -> set[str]:
    return ALIASES[name] | set(localized)


def matches_command(text: str, name: str, *localized: str) -> bool:
    return text in {'/'+value for value in {name, *command_aliases(name, *localized)}}


def abbreviation_help() -> str:
    return ('缩写至少三个字母：/cur、/sub、/giv、/ran；比赛用 /cont。'
            '\n难度：check-in/chk、easy/esy、medium/med、hard/hrd、impossible/imp。'
            '\n题源：codeforces/cf、atcoder/at。旧 ci、mid 和单字母难度不再支持。')
