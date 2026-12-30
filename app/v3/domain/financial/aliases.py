"""Canonical representation of a scoped account or recipient label."""
def alias_key(value):
    import unicodedata
    return ' '.join(unicodedata.normalize('NFKC',value).translate(str.maketrans('يك','یک')).replace('\u200c',' ').split())
