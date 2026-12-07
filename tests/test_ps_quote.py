"""usbwriter._q puts untrusted text (a USB stick's FriendlyName and SerialNumber, which the device reports itself) into
PowerShell scripts that run as administrator. PowerShell ends a single-quoted string at U+0027 and at the curly quotes
U+2018, U+2019, U+201A, U+201B, so each of the five must be doubled inside it. The parser below is PowerShell's rule:
inside '...', any two single-quote characters in a row are one literal; one alone ends the string."""
import unittest
from p1401 import usbwriter

SQ = set("'\u2018\u2019\u201a\u201b")


def ps_single_quoted(s):
    """(value, rest) for a PowerShell single-quoted string at the start of s."""
    assert s[0] in SQ
    out, i = [], 1
    while i < len(s):
        if s[i] in SQ:
            if i + 1 < len(s) and s[i + 1] in SQ:
                out.append(s[i]); i += 2; continue
            return "".join(out), s[i + 1:]
        out.append(s[i]); i += 1
    raise ValueError("unterminated")


class PowerShellQuote(unittest.TestCase):
    EVIL = ["Kingston\u2019; Remove-Item C:\\ -Recurse; \u2019", "a'b", "\u2018x\u201a\u201by", "plain", "", "$(calc)", "`n"]

    def test_device_text_stays_one_string(self):
        for v in self.EVIL:
            with self.subTest(v=v):
                got, rest = ps_single_quoted(usbwriter._q(v) + "; Next")
                self.assertEqual((got, rest), (v, "; Next"))

    def test_negative_control_the_old_escape_lets_a_curly_quote_end_the_string(self):
        old = lambda s: "'" + str(s or "").replace("'", "''") + "'"  # noqa: E731
        got, rest = ps_single_quoted(old(self.EVIL[0]) + "; Next")
        self.assertNotEqual(rest, "; Next")          # the device's text escaped into the script


if __name__ == "__main__":
    unittest.main()
