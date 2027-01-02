"""Speak a carton ID using standard English spelling words and a grouped digit pair."""
import re
WORDS = "Alpha Bravo Charlie Delta Echo Foxtrot Golf Hotel India Juliett Kilo Lima Mike November Oscar Papa Quebec Romeo Sierra Tango Uniform Victor Whiskey X-ray Yankee Zulu".split()

def phrase(code):
    if not isinstance(code,str) or not re.fullmatch('[A-Z]{2}[0-9]{2}',code):
        raise ValueError('Invalid carton ID')
    letters=' '.join(WORDS[ord(c)-65] for c in code[:2])
    digits='zero '+code[3] if code[2]=='0' else code[2:]
    if code[2:]=='00':
        digits='double zero'
    return f'{letters} {digits}.'
