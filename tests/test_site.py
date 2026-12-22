"""The page's static rules: attributions, content-security policy, no inline code, no outside resources.

Run: PYTHONPATH=src python3 -m pytest -q tests
"""
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"
INDEX = SITE / "index.html"
ATTRIBUTION_MD = Path(__file__).resolve().parent.parent / "ATTRIBUTION.md"

# Every statement the licences require us to show (see ATTRIBUTION.md for where each came from).
REQUIRED_LINES = [
    "Contains OS data © Crown copyright and database right 2026",
    "Contains Royal Mail data © Royal Mail copyright and database right 2026",
    "Source: Office for National Statistics licensed under the Open Government Licence v.3.0",
    "Contains HM Land Registry data © Crown copyright and database right 2021. "
    "This data is licensed under the Open Government Licence v3.0.",
    "Contains Parliamentary information licensed under the Open Parliament Licence v3.0.",
]


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.elements, self.text, self.csp, self.skip = [], [], None, 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.elements.append((tag, attrs))
        if tag == "meta" and attrs.get("http-equiv", "").lower() == "content-security-policy":
            self.csp = attrs.get("content", "")
        if tag in ("script", "style"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.text.append(data)


def parsed():
    page = Page()
    page.feed(INDEX.read_text(encoding="utf-8"))
    return page


def visible_text(page):
    return re.sub(r"\s+", " ", "".join(page.text))


class Attributions(unittest.TestCase):
    def test_every_required_licence_statement_is_on_the_page_word_for_word(self):
        text = visible_text(parsed())
        for line in REQUIRED_LINES:
            self.assertIn(line, text)

    def test_democracy_club_is_credited_on_the_page_with_a_link_and_its_licence(self):
        page = parsed()
        links = [a for tag, a in page.elements if tag == "a" and a.get("href") == "https://democracyclub.org.uk"]
        self.assertEqual(len(links), 1, "one link to https://democracyclub.org.uk is required by CC BY 4.0")
        text = visible_text(page)
        self.assertIn("Democracy Club", text)
        self.assertIn("CC BY 4.0", text)

    def test_the_open_parliament_licence_and_cc_by_are_linked_to_their_texts(self):
        # The OPL asks for a link to the licence where possible; CC BY 4.0 asks for the licence's address where practicable.
        page = parsed()
        hrefs = {a.get("href"): a for tag, a in page.elements if tag == "a"}
        for url in ("https://spdx.org/licenses/OPL-UK-3.0.html", "https://creativecommons.org/licenses/by/4.0/"):
            self.assertIn(url, hrefs, url)
            self.assertEqual(hrefs[url].get("rel"), "noopener noreferrer", url)
            self.assertIn(url, re.sub(r"\s+", " ", ATTRIBUTION_MD.read_text(encoding="utf-8")), "ATTRIBUTION.md records it")

    def test_the_government_licence_wherever_the_page_names_it_is_a_link_to_its_text(self):
        # The OGL asks for a link to the licence where possible, and a web page can always give one. Both footer lines
        # that name it (Land Registry; OS, Royal Mail and ONS) link the words, so the visible statements are unchanged.
        ogl = "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
        links = [a for tag, a in parsed().elements if tag == "a" and a.get("href") == ogl]

        self.assertEqual(len(links), 2, "one link in the Land Registry line and one in the OS / Royal Mail / ONS line")
        for link in links:
            self.assertEqual(link.get("rel"), "noopener noreferrer")
        self.assertIn(ogl, re.sub(r"\s+", " ", ATTRIBUTION_MD.read_text(encoding="utf-8")), "ATTRIBUTION.md records it")

    def test_the_democracy_club_line_says_the_data_was_changed_as_cc_by_requires(self):
        # CC BY 4.0 s.3(a)(1)(B): indicate if you modified the material. The build totals votes by party and shortens
        # party names (votemap/local_results.py), so the line says so, and ATTRIBUTION.md records that it must.
        page = parsed()
        footer_items = re.findall(r"<li>(.*?)</li>", INDEX.read_text(encoding="utf-8"), re.S)
        line = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", next(i for i in footer_items if "Democracy Club" in i)))

        self.assertIn("Changed:", line)
        self.assertIn("votes are totalled by party", line)
        self.assertIn("party names are shortened", line)
        self.assertIn("Labour and Co-operative Party", line, "an example, so a reader can see what was changed")
        recorded = re.sub(r"\s+", " ", ATTRIBUTION_MD.read_text(encoding="utf-8"))
        self.assertIn("also requires saying the data was changed", recorded)
        self.assertTrue(page.elements)

    def test_the_licence_statements_on_the_page_are_the_ones_recorded_in_attribution_md(self):
        # ATTRIBUTION.md records the OS and Royal Mail lines with a [year] placeholder; the page fills in 2026
        # (the NSPL release year). The other statements are recorded verbatim.
        recorded = re.sub(r"\s+", " ", ATTRIBUTION_MD.read_text(encoding="utf-8"))
        for line in REQUIRED_LINES:
            first_sentence = line.split(". This data")[0]       # the Land Registry line is two sentences
            in_the_record = first_sentence.replace("database right 2026", "database right [year]")
            self.assertIn(in_the_record, recorded, f"ATTRIBUTION.md no longer records: {in_the_record}")

    def test_no_party_logos_candidate_photos_or_parliament_emblems_are_used(self):
        # The Democracy Club licence excludes logos and photos, and the Open Parliament Licence excludes the
        # Royal Arms and the Portcullis. The page has no images at all, so none of them can appear.
        tags = {tag for tag, _ in parsed().elements}
        for image_tag in ("img", "picture", "svg", "video", "object", "embed", "iframe"):
            self.assertNotIn(image_tag, tags)


class ContentSecurity(unittest.TestCase):
    def directives(self):
        csp = parsed().csp
        self.assertIsNotNone(csp, "the page needs a Content-Security-Policy")
        return {part.split()[0]: part.split()[1:] for part in csp.split(";") if part.strip()}

    def test_the_policy_allows_only_this_site_and_nothing_inline_or_eval(self):
        d = self.directives()
        self.assertEqual(d["default-src"], ["'none'"])
        self.assertEqual(d["script-src"], ["'self'"])
        self.assertEqual(d["style-src"], ["'self'"])
        self.assertEqual(d["connect-src"], ["'self'"])
        self.assertEqual(d["worker-src"], ["'self'", "blob:"])
        self.assertEqual(d["base-uri"], ["'none'"])
        self.assertEqual(d["form-action"], ["'none'"])
        everything = " ".join(" ".join(v) for v in d.values())
        for forbidden in ("unsafe-inline", "unsafe-eval", "http:", "https:", "*"):
            self.assertNotIn(forbidden, everything)

    def test_no_inline_scripts_styles_or_event_handlers_which_the_policy_would_block(self):
        source = INDEX.read_text(encoding="utf-8")
        page = parsed()
        for tag, attrs in page.elements:
            self.assertNotIn("style", attrs, f"<{tag}> has a style attribute")
            self.assertEqual([a for a in attrs if a.startswith("on")], [], f"<{tag}> has an event handler")
            if tag == "script":
                self.assertEqual(attrs.get("type"), "module")
                self.assertIn("src", attrs, "inline scripts are not allowed")
            if tag == "link" and attrs.get("rel") == "stylesheet":
                self.assertFalse(attrs["href"].startswith(("http:", "https:", "//")))
        self.assertNotIn("<style", source)
        self.assertNotIn("javascript:", source)

    def test_nothing_is_loaded_from_outside_the_site(self):
        for tag, attrs in parsed().elements:
            if tag == "a":
                continue            # links the reader may follow are not resources the page loads
            for key in ("src", "href", "action", "poster", "data"):
                value = attrs.get(key, "")
                self.assertFalse(re.match(r"^(https?:)?//", value), f"<{tag} {key}={value}> loads from outside")

    def test_outbound_links_cannot_reach_back_into_the_page(self):
        for tag, attrs in parsed().elements:
            if tag == "a" and attrs.get("href", "").startswith("http"):
                self.assertIn("noopener", attrs.get("rel", ""))
                self.assertIn("noreferrer", attrs.get("rel", ""))


class PageAndScriptAgree(unittest.TestCase):
    def test_every_element_the_script_looks_up_exists_in_the_page(self):
        ids = {attrs["id"] for _, attrs in parsed().elements if "id" in attrs}
        used = set()
        for path in (SITE / "js").glob("*.mjs"):
            if path.name.endswith(".test.mjs"):
                continue
            used |= set(re.findall(r"""getElementById\(\s*["']([\w-]+)["']\s*\)""", path.read_text(encoding="utf-8")))
        self.assertTrue(used, "expected the script to look up page elements")
        self.assertEqual(sorted(used - ids), [], "the script looks up ids that the page does not have")

    def test_an_icon_is_declared_inline_so_the_browser_never_requests_a_missing_favicon(self):
        icons = [a for t, a in parsed().elements if t == "link" and "icon" in a.get("rel", "").split()]
        self.assertEqual(len(icons), 1)
        self.assertTrue(icons[0]["href"].startswith("data:"), "a data: URL needs no file and no outside request")

    def test_the_page_basics_for_phones_screen_readers_and_search(self):
        page = parsed()
        html = next(a for t, a in page.elements if t == "html")
        self.assertEqual(html.get("lang"), "en-GB")
        self.assertTrue(any(t == "meta" and a.get("name") == "viewport" for t, a in page.elements))
        self.assertTrue(any(t == "title" for t, _ in page.elements))
        self.assertTrue(any(t == "h1" for t, _ in page.elements))
        self.assertTrue(any(t == "footer" for t, _ in page.elements))
        self.assertTrue(any(t == "script" and a.get("src", "").endswith("app.mjs") for t, a in page.elements))


if __name__ == "__main__":
    unittest.main()
