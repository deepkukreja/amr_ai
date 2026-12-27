"""Post-decode only. Never pass expected IDs or the alphabet to the transcriber."""
import re
from speech import WORDS

KEY = {w.lower().replace('-', ''): chr(65+i) for i,w in enumerate(WORDS)}
KEY.update(alfa='A',juliet='J',whisky='W')
DIGITS = 'zero one two three four five six seven eight nine'.split()
NUM = DIGITS + 'ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split()
for ten in 'twenty thirty forty fifty sixty seventy eighty ninety'.split():
    NUM += [ten]+[ten+' '+unit for unit in DIGITS[1:]]

def decode(transcript):
    if not isinstance(transcript,str) or re.search(r"[^a-zA-Z0-9.,!?\s-]", transcript):
        return None
    text=re.sub(r'\bx[ -]ray\b','xray',transcript.lower())
    parts=re.findall('[a-z]+|[0-9]+',text)
    if len(parts)<3 or any(w not in KEY for w in parts[:2]):
        return None
    number=' '.join(parts[2:])
    if number in ('double zero','double 0'):
        digits='00'
    elif number in NUM[10:]:
        digits=str(NUM.index(number))
    else:
        digits=''.join(str(DIGITS.index(w)) if w in DIGITS else w for w in parts[2:])
    if not re.fullmatch('[0-9]{2}',digits):
        return None
    return KEY[parts[0]]+KEY[parts[1]]+digits
