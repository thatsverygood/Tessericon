from .normalize import city_name, has


def in_scope(item):
    return item.concert and city_name(item.city, item.venue) == "Chișinău"


def searchable(item):
    return " | ".join(x for x in (item.title, item.artist, item.organizer, item.program) if x)


def eligible(items, cfg, was_tracked=False):
    active = [x for x in items if x.source in cfg.enabled and in_scope(x)]
    if not active or any(has(searchable(x), cfg.exclude_keywords) for x in active):
        return False
    allowed = [x for x in active if not has(searchable(x), cfg.sources[x.source].exclude_keywords)]
    if not allowed:
        return False
    return (
        was_tracked
        or any((cfg.sources[x.source].mode or cfg.mode) == "all_concerts" for x in allowed)
        or any(has(searchable(x), group) for x in allowed for group in cfg.keywords)
    )
