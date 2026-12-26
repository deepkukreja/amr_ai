"""Format a validated two-letter, two-digit carton ID for local English speech with the paired rate-selecting quad_voice.ps1."""
import re


def phrase(code):
    if not isinstance(code, str) or not re.fullmatch(r"[A-Z]{2}[0-9]{2}", code):
        raise ValueError("Expected two uppercase ASCII letters and two digits")
    letters = " ".join("zed" if c == "Z" else c for c in code[:2])
    pause = "," if code[1] == "Z" else ""
    number = "zero " + code[3] if code[2] == "0" else code[2:]
    return f"{letters}{pause} {number}."
