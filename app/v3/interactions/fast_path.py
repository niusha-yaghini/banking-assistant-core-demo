"""Bounded whole-utterance choice grammar, independent of banking workflows.

Never infer an intent, amount, confirmation, or destination identifier.
Positions count displayed options, including disabled ones.
"""
from dataclasses import dataclass
import unicodedata

_TRANSLATION = str.maketrans('يىك۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩\u200c', 'ییک01234567890123456789 ')
_ORDINALS = ('اول دوم سوم چهارم پنجم ششم هفتم هشتم نهم دهم یازدهم دوازدهم').split()
_POSITIONS = {word: i for i, word in enumerate(_ORDINALS, 1)}
_POSITIONS.update({word+'ی': i for i, word in enumerate(_ORDINALS, 1)})
_POSITIONS.update({'یکم': 1, 'یکمی': 1, 'اولین': 1})
_RELATIVE = {'آخر': -1, 'آخری': -1, 'آخرین': -1, 'یکی مانده به آخر': -2, 'یکی مونده به آخر': -2}


def normalize(text):
    return ' '.join(unicodedata.normalize('NFC', text).translate(_TRANSLATION).casefold().split())


@dataclass(frozen=True)
class Resolution:
    status: str
    indices: tuple[int, ...] = ()
    rule: str = ''


def resolve(text, options, *, multiple=False):
    if not isinstance(text, str) or len(text)>480 or not options:
        return Resolution('NO_MATCH')
    value=normalize(text)
    labels=[{normalize(o['label']), *(normalize(a) for a in o.get('aliases',()))} for o in options]
    def one(v):
        matches=[i for i,label in enumerate(labels) if v in label]
        if len(matches)>1: return Resolution('AMBIGUOUS')
        if matches: return Resolution('RESOLVED',tuple(matches),'exact_label')
        v=v.removeprefix('گزینه ')
        if v in ('وسط','وسطی','میانی'):
            if len(options)%2==0: return Resolution('AMBIGUOUS')
            return Resolution('RESOLVED',(len(options)//2,),'relative')
        if v in _RELATIVE: index=len(options)+_RELATIVE[v]; rule='relative'
        elif v in _POSITIONS: index=_POSITIONS[v]-1; rule='ordinal'
        elif v.isascii() and v.isdecimal() and len(v)<=3: index=int(v)-1; rule='numeric'
        else: return Resolution('NO_MATCH')
        return Resolution('RESOLVED',(index,),rule) if 0<=index<len(options) else Resolution('INVALID_SELECTION')
    result=one(value)
    if multiple and result.status=='NO_MATCH':
        if value in ('همه','همه گزینه ها','همگی'):
            result=Resolution('RESOLVED',tuple(range(len(options))),'all')
        elif ' و ' in value:
            parts=[one(v) for v in value.split(' و ')]
            if all(p.status=='RESOLVED' for p in parts):
                indices=tuple(sorted({i for p in parts for i in p.indices}))
                result=Resolution('RESOLVED',indices,'multiple')
    if result.status=='RESOLVED' and any(options[i].get('disabled') for i in result.indices):
        return Resolution('INVALID_SELECTION')
    return result
