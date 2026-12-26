"""Spoken phrases that instant.match must take or leave to the model."""
import time
import unittest
from urllib.parse import quote_plus

import instant

APPS = dict.fromkeys([
    "Calculator", "Calendar", "Files", "Firefox", "Google Chrome", "Visual Studio Code", "Terminal", "Settings",
    "Text Editor", "Spotify", "Slack", "Discord", "LibreOffice Writer", "LibreOffice Calc", "Videos", "Photos",
    "Document Viewer", "Image Viewer", "System Monitor", "Disks", "Clocks", "Weather", "Maps", "Camera",
    "Software", "Zoom", "Obsidian", "Thunderbird Mail", "Extension Manager", "Fonts", "Logs", "Characters",
])


def keys(*combos):
    return [("act", [["key", k] for k in combos])]


def scroll(n):
    return [("act", [["scroll", str(n)]])]


def typed(words):
    return [("act", [["type", words]])]


def app(name):
    return [("open", name)]


def web(address):
    return [("open", "https://" + address)]


def search(query):
    return web("www.google.com/search?q=" + quote_plus(query))


POSITIVE = {
    "scroll down": scroll(5), "Scroll up.": scroll(-5), "scroll down a little": scroll(2),
    "scroll down a bit": scroll(2), "scroll up a lot": scroll(-15), "scroll down more": scroll(5),
    "scroll down 3": scroll(3), "scroll down three times": scroll(15), "scroll up twice": scroll(-10),
    "Pilot, please scroll down.": scroll(5), "Can you scroll down, please?": scroll(5),
    "pile it, scroll up": scroll(-5), "scroll down 10 lines": scroll(10),
    "scroll down a page": keys("pagedown"), "scroll up two pages": keys("pageup", "pageup"),
    "page down": keys("pagedown"), "Page up.": keys("pageup"), "page down twice": keys("pagedown", "pagedown"),
    "go to the top": keys("ctrl+home"), "scroll to the bottom": keys("ctrl+end"),
    "scroll to the top of the page": keys("ctrl+home"), "go to the bottom of this page": keys("ctrl+end"),
    "next tab": keys("ctrl+tab"), "Switch to the next tab.": keys("ctrl+tab"),
    "previous tab": keys("ctrl+shift+tab"), "go to the previous tab": keys("ctrl+shift+tab"),
    "new tab": keys("ctrl+t"), "open a new tab": keys("ctrl+t"), "reopen closed tab": keys("ctrl+shift+t"),
    "reopen the last closed tab": keys("ctrl+shift+t"), "go back": keys("alt+left"), "back": keys("alt+left"),
    "go forward": keys("alt+right"), "reload": keys("ctrl+r"), "refresh the page": keys("ctrl+r"),
    "zoom in": keys("ctrl+equal"), "zoom out twice": keys("ctrl+minus", "ctrl+minus"),
    "reset zoom": keys("ctrl+0"), "undo": keys("ctrl+z"), "Undo that.": keys("ctrl+z"),
    "redo": keys("ctrl+shift+z"), "copy": keys("ctrl+c"), "copy that": keys("ctrl+c"), "paste": keys("ctrl+v"),
    "paste it here": keys("ctrl+v"), "select all": keys("ctrl+a"), "save": keys("ctrl+s"),
    "save the file": keys("ctrl+s"), "find": keys("ctrl+f"), "search in this page": keys("ctrl+f"),
    "select all and copy": keys("ctrl+a", "ctrl+c"), "new tab, then paste": keys("ctrl+t", "ctrl+v"),
    "press escape": keys("escape"), "Press Control T.": keys("ctrl+t"), "press ctrl+l": keys("ctrl+l"),
    "press control shift t": keys("ctrl+shift+t"), "hit tab": keys("tab"), "press the down arrow": keys("down"),
    "press alt tab": keys("alt+tab"), "press control plus": keys("ctrl+equal"),
    "press Ctrl-C": keys("ctrl+c"), "press F5": keys("F5"), "press tab three times": None,
    "type hello": typed("hello"), "Type hello world.": typed("hello world"),
    "type see you at five": typed("see you at five"), 'type "the end."': typed("the end."),
    "type salt and pepper": typed("salt and pepper"), "type in Brandon McDonald": typed("Brandon McDonald"),
    "open calculator": app("Calculator"), "Open the calculator app.": app("Calculator"),
    "open calculater": app("Calculator"), "open VS code": app("Visual Studio Code"),
    "open V.S. Code": app("Visual Studio Code"), "open visual studio code": app("Visual Studio Code"),
    "open chrome": app("Google Chrome"), "launch Google Chrome": app("Google Chrome"),
    "open fire fox": app("Firefox"), "switch to Firefox": app("Firefox"), "open terminal": app("Terminal"),
    "start spotify": app("Spotify"), "open spot a fie": app("Spotify"), "open writer": app("LibreOffice Writer"),
    "open obsidion": app("Obsidian"), "open the settings": app("Settings"), "bring up files": app("Files"),
    "open youtube": web("www.youtube.com"), "Open YouTube.": web("www.youtube.com"),
    "go to gmail": web("mail.google.com"), "open google": web("www.google.com"),
    "open google docs": web("docs.google.com"), "open git hub dot com": web("github.com"),
    "go to github.com": web("github.com"), "open umich dot edu": web("umich.edu"),
    "visit dasc dot brandmcd dot com": web("dasc.brandmcd.com"), "open chief delphi": web("www.chiefdelphi.com"),
    "search the web for cheap flights": search("cheap flights"),
    "Search Google for cats and dogs.": search("cats and dogs"),
    "google the weather in Ann Arbor": search("the weather in Ann Arbor"),
    "look up control barrier functions online": search("control barrier functions"),
    "minimize": keys("super+h"), "maximize the window": keys("super+up"), "full screen": keys("F11"),
    "exit full screen": keys("F11"), "switch window": keys("alt+tab"),
    "volume up": keys("AudioRaiseVolume"), "turn the volume down": keys("AudioLowerVolume"),
    "volume up 3 times": keys(*["AudioRaiseVolume"] * 3), "mute": keys("AudioMute"),
    "pause": keys("AudioPlay"), "pause the music": keys("AudioPlay"), "next song": keys("AudioNext"),
    "previous track": keys("AudioPrev"),
    "open calculator and type 5 plus 5": app("Calculator") + typed("5+5"),
    "Open the calculator, then type five times three.": app("Calculator") + typed("5*3"),
    "open text editor and type hello": app("Text Editor") + typed("hello"),
    "open youtube and scroll down": web("www.youtube.com") + scroll(5),
    "open firefox and open a new tab": app("Firefox") + keys("ctrl+t"),
    "scroll down please": scroll(5), "zoom in, thanks": keys("ctrl+equal"),
}

NEGATIVE = """
press enter
press return
hit enter
press control enter
press delete
press backspace
press space
press control w
press control q
press alt f4
press control shift w
press control d
press control x
press shift delete
press e
press y
press the send button
close
close tab
close the window
close this
close firefox
quit
quit chrome
delete that
delete the file
delete all
remove this
send
send it
send the message
submit
submit the form
enter
cut
save as
save and close
save and send it
select all and delete
copy and send
undo and close the tab
open the first video
open the chat with Sam
open the second link
open the last email
open my email
open that file
open the file
open a document
open video
open the downloads folder
open the message from mom
open settings in firefox
open youtube in firefox
open chrome and go to youtube
open youtube and type cats
open youtube and search for cats
open notepad
open the thing
switch to dark mode
switch to the youtube tab
go to the inbox
go to the next slide
go back to the email from Sam
scroll down to the comments
scroll down in the sidebar
scroll until you find pricing
scroll down 500
zoom in on the map
copy the second paragraph
paste it into the chat
find my resume
search for cats
search amazon for socks
google it
google drive the report to Sam
search the web for flights and open the first one
type hello and press enter
type hello then send it
type hello and hit return
type my password
type the password hunter2
type a reply saying I will be late
type an email to Kaleb
type john at gmail dot com
type hello new line goodbye
type it in the box
type hello in the search bar
type 5 plus 5
play the first video
play some jazz
pause the download
mute me
turn off the computer
shut down
restart
lock the screen
empty the trash
install spotify
click the button
click here
reply to him
what is on my screen
how do I zoom in
don't scroll down
I was telling him to scroll down
scroll down and then tell me what it says
open lock
open calc
open calculator and figure out 15 percent of 80
make it bigger
do that again
new folder
stop
-
""".strip().splitlines()


class Instant(unittest.TestCase):
    def test_taken(self):
        for said, steps in POSITIVE.items():
            with self.subTest(said):
                found = instant.match(said, APPS)
                if steps is None:
                    self.assertIsNone(found)
                else:
                    self.assertIsNotNone(found)
                    self.assertEqual(found[0], steps)
                    self.assertTrue(found[1])

    def test_left_to_the_model(self):
        for said in NEGATIVE + ["", "   ", "please", "Pilot.", "scroll down " * 50]:
            with self.subTest(said):
                self.assertIsNone(instant.match(said, APPS))

    def test_browser_alias_needs_one_browser(self):
        self.assertIsNone(instant.match("open the browser", APPS))
        self.assertEqual(instant.match("open the browser", {"Firefox": 0})[0], app("Firefox"))

    def test_fast(self):
        worst = {}
        for said in [*POSITIVE, *NEGATIVE]:
            times = []
            for _ in range(5):  # the best of five leaves out other load on the machine
                start = time.perf_counter()
                instant.match(said, APPS)
                times.append(time.perf_counter() - start)
            worst[said] = min(times)
        said = max(worst, key=worst.get)
        print(f"\nslowest match: {worst[said] * 1000:.3f} ms ({said!r}) over {len(worst)} phrases")
        self.assertLess(worst[said], 0.001)


if __name__ == "__main__":
    unittest.main()
