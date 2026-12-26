"""Spoken commands that need no model, matched in about a millisecond.

match() only takes a command when the whole utterance fits. Anything that closes, deletes, sends,
submits or presses Enter goes to the model, which can ask for approval. When in doubt, return None.
"""
import re
from difflib import SequenceMatcher
from functools import lru_cache
from urllib.parse import quote_plus

NUMBERS = {w: n for n, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
NUMBERS.update(a=1, once=1, twice=2, thrice=3, fifteen=15, twenty=20)
COUNT = r"\d{1,2}|" + "|".join(NUMBERS)

PREFIX = re.compile(
    r"(?:(?:hey|hi|ok|okay|alright|so|um+|uh+|now|then|also|just|please|pilot|pilate|pile it|go ahead and|"
    r"(?:can|could|would|will) you|i want you to|i need you to)\b[\s,.!:]*)+", re.I)
SUFFIX = re.compile(
    r"(?:[\s,]+(?:please|thanks|thank you|for me|now|pilot|pilate|pile it)|[\s,.!?]+)+$", re.I)
# Politeness after typed or searched text only counts when a comma sets it apart
LITERAL_SUFFIX = re.compile(r",\s*(?:please|thanks|thank you|pilot)[.!?]*$", re.I)

# Copy, save, mute and resume are left out: Ctrl+C interrupts a terminal, saving overwrites a file, and the
# others may mean Pilot itself. Ctrl+J is Enter in a terminal.
# Fixed phrases: pattern, key combo, reply. "N times" may follow those marked repeatable.
KEYS = [(re.compile(p), key, reply, many) for p, key, reply, many in [
    (r"(?:(?:go|switch|move) to (?:the )?)?next tab", "ctrl+tab", "Next tab", True),
    (r"(?:(?:go|switch|move) (?:back )?to (?:the )?)?(?:previous|prev|last) tab", "ctrl+shift+tab",
     "Previous tab", True),
    (r"(?:(?:open|make) )?(?:a )?new tab", "ctrl+t", "New tab", False),
    (r"(?:reopen|restore|bring back|open) (?:the |that )?(?:(?:last )?closed tab|tab i (?:just )?closed)|"
     r"reopen (?:the |that )?(?:last )?tab", "ctrl+shift+t", "Reopened tab", True),
    (r"(?:go )?back(?: a page| one page)?|(?:go to (?:the )?)?previous page", "alt+left", "Went back", True),
    (r"(?:go )?forward(?: a page| one page)?", "alt+right", "Went forward", True),
    (r"(?:reload|refresh)(?: (?:the |this )?(?:page|tab))?", "ctrl+r", "Reloaded", False),
    (r"zoom in(?: a (?:bit|little))?", "ctrl+equal", "Zoomed in", True),
    (r"zoom out(?: a (?:bit|little))?", "ctrl+minus", "Zoomed out", True),
    (r"(?:reset (?:the )?zoom|zoom reset|actual size|normal zoom)", "ctrl+0", "Zoom reset", False),
    (r"undo(?: that| it| this)?", "ctrl+z", "Undone", True),
    (r"redo(?: that| it| this)?", "ctrl+shift+z", "Redone", True),
    (r"paste(?: that| it| this)?(?: here)?", "ctrl+v", "Pasted", False),
    (r"select (?:all|everything)", "ctrl+a", "Selected all", False),
    (r"find|(?:find|search) (?:on|in) (?:the |this )?page|open (?:the )?find(?: bar)?", "ctrl+f", "Find", False),
    (r"page down", "pagedown", "Page down", True),
    (r"page up", "pageup", "Page up", True),
    (r"(?:scroll|go|jump)(?: back)?(?: up)? to (?:the )?(?:very )?top(?: of (?:the |this )?page)?|"
     r"scroll to the top", "ctrl+home", "Top", False),
    (r"(?:scroll|go|jump)(?: down)? to (?:the )?(?:very )?(?:bottom|end)(?: of (?:the |this )?page)?", "ctrl+end",
     "Bottom", False),
    (r"minimi[sz]e(?: (?:the |this )?window)?", "super+h", "Minimized", False),
    (r"maximi[sz]e(?: (?:the |this )?window)?", "super+up", "Maximized", False),
    (r"(?:(?:go|enter|exit|leave|toggle) )?full ?screen(?: mode)?|make (?:the |this )window full ?screen",
     "F11", "Toggled full screen", False),
    (r"switch (?:the )?windows?|(?:(?:go|switch) to (?:the )?)?(?:next|previous|other|last) window", "alt+tab",
     "Switched window", False),
    (r"(?:(?:turn )?(?:the )?volume up|turn up (?:the )?volume|(?:increase|raise) (?:the )?volume|louder)",
     "AudioRaiseVolume", "Volume up", True),
    (r"(?:(?:turn )?(?:the )?volume down|turn down (?:the )?volume|(?:decrease|lower) (?:the )?volume|quieter)",
     "AudioLowerVolume", "Volume down", True),
    (r"(?:play|pause|play pause)(?: (?:the |this )?(?:music|song|video|media|playback))?", "AudioPlay",
     "Play or pause", False),
    (r"(?:(?:play|skip to) (?:the )?)?next (?:song|track)|skip (?:this )?(?:song|track)", "AudioNext",
     "Next track", True),
    (r"(?:(?:play|go to) (?:the )?)?(?:previous|last) (?:song|track)", "AudioPrev", "Previous track", True),
]]
TIMES = re.compile(rf"(.+?) (?:(once|twice|thrice)|({COUNT}) times)")

SCROLL = re.compile(
    rf"(?:scroll(?: the page)? (up|down)|scroll (?:the )?page (up|down))"
    rf"(?: (?:by )?(?:(a (?:little|tiny)(?: bit)?|a bit|slightly)|(a lot|way more|much more)|(more|some|a few)|"
    rf"(a|one|two|three|\d) (?:full |whole )?(?:pages?|screens?)|(once|twice|thrice)|"
    rf"({COUNT})(?: (times|lines|notches|steps|clicks))?))?")

# "press ..." takes only keys that cannot send, delete or close. No Enter, space, delete or bare letters.
MODIFIERS = {"ctrl": "ctrl", "control": "ctrl", "shift": "shift", "alt": "alt", "super": "super",
             "windows": "super"}
NAMED = {"escape": "escape", "esc": "escape", "tab": "tab", "up": "up", "down": "down", "left": "left",
         "right": "right", "up arrow": "up", "down arrow": "down", "left arrow": "left",
         "right arrow": "right", "page up": "pageup", "page down": "pagedown", "home": "home", "end": "end",
         "plus": "equal", "equals": "equal", "minus": "minus", "zero": "0", "f5": "F5", "f11": "F11",
         "super": "super", "windows": "super"}
SAFE = {"escape", "tab", "shift+tab", "up", "down", "left", "right", "pageup", "pagedown", "home", "end",
        "F5", "F11", "super", "alt+tab", "alt+left", "alt+right", "super+up", "super+down", "super+left",
        "super+right", "super+h", "ctrl+tab", "ctrl+shift+tab", "ctrl+shift+t", "ctrl+shift+z",
        "ctrl+shift+n", "ctrl+home", "ctrl+end",
        *("ctrl+" + k for k in "a v z y f t n l r k p h 0 equal minus".split())}

SITES = {
    "youtube": "www.youtube.com", "gmail": "mail.google.com", "google": "www.google.com",
    "github": "github.com", "reddit": "www.reddit.com", "wikipedia": "www.wikipedia.org",
    "googledrive": "drive.google.com", "googledocs": "docs.google.com", "googlesheets": "sheets.google.com",
    "googleslides": "slides.google.com", "googlecalendar": "calendar.google.com",
    "googlemaps": "maps.google.com", "amazon": "www.amazon.com", "netflix": "www.netflix.com",
    "linkedin": "www.linkedin.com", "twitter": "x.com", "chatgpt": "chatgpt.com", "claude": "claude.ai",
    "overleaf": "www.overleaf.com", "onshape": "cad.onshape.com", "chiefdelphi": "www.chiefdelphi.com",
    "stackoverflow": "stackoverflow.com", "gradescope": "www.gradescope.com", "piazza": "piazza.com",
    "spotify": "open.spotify.com",
}
ALIASES = {
    "vscode": ("visualstudiocode", "code"), "visualstudiocode": ("code",), "bscode": ("visualstudiocode", "code"),
    "chrome": ("googlechrome",), "files": ("nautilus",), "filemanager": ("files",),
    "terminal": ("ptyxis", "console", "gnometerminal"), "calculator": ("gnomecalculator",),
    "browser": ("firefox", "firefoxwebbrowser", "googlechrome", "chromium", "web"),
    "webbrowser": ("firefox", "firefoxwebbrowser", "googlechrome", "chromium", "web"),
}
# Words that point at something inside an app, so they never fuzzy match one
INSIDE = set("first second third last next previous new other same this that chat message email mail file "
             "folder document video photo tab window link page post thread conversation with from of in on "
             "and then to".split())
GENERIC = set("viewer editor manager settings monitor center software player code office store tools "
              "utility app calc".split())  # too vague to name an app by its last word
DOMAIN = re.compile(r"(?:[a-z0-9-]+\.)+(?:com|org|net|edu|gov|io|dev|ai|app|co|me|tv|uk|us)(?:/[\w\-./]*)?")

COMMAND = (r"(?:press|hit|send|submit|enter|open|launch|copy|paste|select|save|close|quit|delete|scroll|click|"
           r"search|go|switch|type|undo|reload|zoom)")
THEN_COMMAND = re.compile(rf"(?:\b(?:and|then)\b|[,;.])\s*(?:then )?{COMMAND}\b", re.I)
# Typed text that describes what to write, spells out symbols or says where to put it
NOT_LITERAL = re.compile(
    r"^(?:of|one|two|1|2|a|an|the|my|me|your|our|his|her|their|this|that|these|those|some|something|it|him|them|another|"
    r"into|inside|on|out|up|what|whatever)\b|"
    r"\b(?:password|passcode|pin|cvv|card number|slash|dot|dash|hyphen|underscore|hashtag|comma|period|colon|"
    r"semicolon|question mark|exclamation|new ?line|at sign|all caps|capital|press|enter|return|send|submit|"
    r"saying)\b|"
    r"\b(?:here|there|box|field|bar|window|terminal|chat|prompt)$|"
    r"\b(?:in|into|on) (?:the|this|that) ", re.I)
OPERATORS = {"plus": "+", "+": "+", "minus": "-", "-": "-", "times": "*", "*": "*", "multiplied by": "*",
             "divided by": "/", "over": "/", "/": "/"}
NUMBER = rf"(?:\d+(?:\.\d+)?|{'|'.join(w for w in NUMBERS if w not in ('a', 'once', 'twice', 'thrice'))})"
OPERATOR = "|".join(map(re.escape, OPERATORS))
SUM = re.compile(rf"{NUMBER}(?:\s*(?:{OPERATOR})\s*{NUMBER})+", re.I)


def squash(words):
    return re.sub(r"[^a-z0-9]", "", words.lower())


def sound(word):
    """A rough key for words that sound alike: the first letter and the consonants after it."""
    for old, new in (("ph", "f"), ("ck", "k"), ("ch", "k"), ("c", "k"), ("q", "k"), ("z", "s")):
        word = word.replace(old, new)
    return re.sub(r"(.)\1+", r"\1", word[:1] + re.sub(r"[aeiouyhw]", "", word[1:]))


@lru_cache(maxsize=4)
def index(names):
    keys = {}
    for name in names:
        keys.setdefault(squash(name), name)
    keys.pop("", None)
    return keys, {k: sound(k) for k in keys}


def exact_app(said, apps):
    keys = index(tuple(apps))[0]
    if said in keys:
        return keys[said]
    found = [keys[k] for k in ALIASES.get(said, ()) if k in keys]
    if said in ("browser", "webbrowser") and len(found) != 1:
        return None
    return found[0] if found else None


def close_app(target, apps):
    """An app named by its last word, or misheard slightly. Only a clear single winner counts."""
    words, said = target.split(), squash(target)
    if len(said) < 4 or len(words) > 3 or INSIDE.intersection(words):
        return None
    keys, sounds = index(tuple(apps))
    if said not in GENERIC:
        ends = [n for n in keys.values() if len(n.split()) > 1 and squash(n.split()[-1]) == said]
        if ends:
            return ends[0] if len(ends) == 1 else None
    matcher, key, scores = SequenceMatcher(autojunk=False), sound(said), []
    matcher.set_seq2(said)
    for k, name in keys.items():
        if k == said + "s" or said == k + "s" or sounds[k][:1] != key[:1]:  # "video" is not Videos, "lock" not Clocks
            continue
        alike = len(key) >= 3 and sounds[k] == key
        matcher.set_seq1(k)
        floor = 0.65 if alike else 0.8
        if matcher.real_quick_ratio() >= floor and matcher.quick_ratio() >= floor:
            ratio = matcher.ratio()
            if ratio >= floor:
                scores.append((ratio + 0.2 * alike, name))
    scores.sort(reverse=True)
    if scores and (len(scores) == 1 or scores[0][0] - scores[1][0] >= 0.08):
        return scores[0][1]
    return None


def domain(target):
    """"git hub dot com" or "github.com" as an address, else None."""
    spoken = re.sub(r" (?:forward )?slash ", "/", target)
    parts = re.split(r" ?\bdot\b ?|\.", spoken)
    if len(parts) < 2 or any(len(p.split()) > 2 or INSIDE.intersection(p.split()) or
                             {"a", "the", "my", "at"}.intersection(p.split()) for p in parts):
        return None
    address = ".".join(parts).replace(" ", "")
    return address if DOMAIN.fullmatch(address) else None


def opening(verb, target, apps):
    target = re.sub(r"^(?:up )?(?:(?:the|my|a) )?", "", target)
    site_only = target.endswith((" website", " site"))
    target = re.sub(r" (?:app|application|website|site)$", "", target)
    said = squash(target)
    if not said:
        return None
    name = None if site_only else exact_app(said, apps)
    url = None
    if not name and verb != "switch to":
        url = SITES.get(said) if len(target.split()) <= 3 else None
        url = url or domain(target)
    if not name and not url and not site_only:
        name = close_app(target, apps)
    if name:
        return [("open", name)], f"Opened {name}"
    if url:
        return [("open", "https://" + url)], "Opened " + url.removeprefix("www.")
    return None


def key_step(key, count=1):
    return [("act", [["key", key]] * count)]


def press(combo):
    combo = re.sub(r"\s*(?:\+|-|\bplus\b(?= \S))\s*|\s+", " ", combo.removeprefix("the ")).strip()
    combo = re.sub(r" (?:key|button)$", "", combo)
    words, mods = combo.split(), []
    while len(words) > 1 and words[0] in MODIFIERS:
        mods.append(MODIFIERS[words.pop(0)])
    rest = " ".join(words)
    key = NAMED.get(rest) or (rest if mods and len(rest) == 1 else None)
    combo = "+".join(mods + [key]) if key else None
    return (key_step(combo), "Pressed " + combo) if combo in SAFE else None


def simple(part, apps):
    """One command in lower case with no punctuation at the ends."""
    count = 1
    if m := TIMES.fullmatch(part):
        part, count = m[1], NUMBERS.get(m[2] or m[3]) or int(m[3])
    if m := SCROLL.fullmatch(part):
        up = (m[1] or m[2]) == "up"
        little, lot, more, pages, repeat, number, unit = m.groups()[2:]
        if pages:
            n = NUMBERS.get(pages) or int(pages)
            key = "pageup" if up else "pagedown"
            return (key_step(key, n * count), "Page up" if up else "Page down") if 0 < n * count <= 10 else None
        steps = 2 if little else 15 if lot else 5
        if repeat:
            count *= NUMBERS[repeat]
        if number:
            n = NUMBERS.get(number) or int(number)
            steps = 5 * n if unit == "times" else n
        steps *= count
        if not 0 < steps <= 50:
            return None
        return [("act", [["scroll", str(-steps if up else steps)]])], "Scrolled up" if up else "Scrolled down"
    for pattern, key, reply, many in KEYS:
        if pattern.fullmatch(part):
            if count != 1 and not (many and 0 < count <= 10):
                return None
            return key_step(key, count), reply
    if count != 1:
        return None
    if m := re.fullmatch(r"(?:press|hit) (.+)", part):
        return press(m[1])
    if m := re.fullmatch(r"(open|launch|start|switch to|go to|visit|bring up|pull up) (.+)", part):
        return opening(m[1], m[2], apps)
    return None


def typing(said, after):
    m = re.fullmatch(r"type(?: in| out)?\b[\s:,]*(.+)", said, re.I)
    if not m:
        return None
    literal = LITERAL_SUFFIX.sub("", m[1]).strip()
    if quoted := re.fullmatch(r'["“](.+?)["”][.!]?', literal):
        literal = quoted[1]
    else:
        literal = re.sub(r"(?<!\.)\.$", "", literal)
        if SUM.fullmatch(literal):
            if "calculator" not in squash(after):  # elsewhere the words may be what he wants
                return None
            literal = re.sub(OPERATOR, lambda o: OPERATORS[o[0].lower()], literal, flags=re.I)
            literal = re.sub(r"[a-z]+", lambda w: str(NUMBERS[w[0].lower()]), literal, flags=re.I).replace(" ", "")
        elif NOT_LITERAL.search(literal) or THEN_COMMAND.search(literal):
            return None
    if not literal or len(literal) > 200 or "\n" in literal or "\t" in literal:
        return None
    return [("act", [["type", literal]])], "Typed it"


def searching(said):
    m = re.fullmatch(
        r"(?:(?:search (?:the web|the internet|google|online)|do a (?:web|google) search) for (.+)|"
        r"(?:search for|look up) (.+?) (?:on google|on the web|online)|google (?:search )?for (.+))", said, re.I)
    if not m:
        return None
    query = LITERAL_SUFFIX.sub("", m[1] or m[2] or m[3]).rstrip(" .!?")
    if m[3] and re.match(r"(?:it|that|this|them|docs|drive|calendar|maps|chrome|sheets|slides|meet|photos|"
                         r"translate|classroom|keep|earth)\b", query, re.I):
        return None
    if not query or len(query) > 200 or THEN_COMMAND.search(query):
        return None
    return [("open", "https://www.google.com/search?q=" + quote_plus(query))], "Searching"


def rest_is_one_word(words):
    """A lone word such as "back" or "play" is often talk that is not for Pilot."""
    said = re.sub(r"[^a-z ]", "", words.lower()).split()
    return len(said) == 1 and said[0] not in ("undo", "redo", "louder", "quieter", "reload", "refresh", "paste",
                                               "minimize", "minimise", "maximize", "maximise")


def match(words, apps):
    """Return (steps, reply) if the whole utterance is a known command or short chain, else None."""
    if len(words) > 250:
        return None
    rest = re.sub(r"\bdownown\b", "down", words.strip())  # a slip of the speech model
    if m := PREFIX.match(rest):
        rest = rest[m.end():]
    done, reply, opened, parts = [], "", "", 0
    while rest:
        if re.match(r"(?:type|google|search|look up|do a)\b", rest, re.I):
            # Typed and searched text runs to the end of the utterance
            found = typing(rest, opened) if rest[:4].lower() == "type" else searching(rest)
            # "find in page" and the like are fixed phrases
            found = found or simple(SUFFIX.sub("", rest).lower(), apps)
            rest = ""
        else:
            split = re.search(r"\s*(?:[,;]\s*(?:and )?(?:then )?|\s(?:and then|and|then)\s)\s*", rest, re.I)
            part, rest = (rest[:split.start()], rest[split.end():]) if split else (rest, "")
            part = SUFFIX.sub("", part)
            if not part:  # a trailing "please" or "thanks"
                continue
            if parts and part.lower() in ("please", "thanks", "thank you", "pilot"):
                continue
            if m := PREFIX.match(part):
                part = part[m.end():]
            found = simple(" ".join(part.lower().split()), apps)
        parts += 1
        if not found or parts > 4:
            return None
        steps, reply = found
        for kind, value in steps:
            if kind == "open":
                web = value.startswith("https://")
                # xdg-open uses the default browser, which may not be the app just opened
                if web and opened:
                    return None
                opened = value
            elif value[0][0] == "type" and opened.startswith("https://"):
                return None  # nothing says the page has a text box in focus
            if kind == "act" and done and done[-1][0] == "act":
                done[-1] = ("act", done[-1][1] + value)
            else:
                done.append((kind, list(value) if kind == "act" else value))
    if not done or parts == 1 and rest_is_one_word(words):
        return None
    opens = [kind == "open" for kind, _ in done]
    if len(done) > 1 and not opens[0]:
        return None  # the model does it all, so nothing is done twice
    if any(kind == "act" and len(what) > 1 and any(a[0] == "type" for a in what) for kind, what in done):
        return None  # a shortcut may move the focus, and typing must wait to see where
    return done, reply if parts == 1 else "Done"
