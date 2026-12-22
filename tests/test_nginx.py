"""Static checks on both nginx files: deploy/nginx-uk-vote-map.conf (a host Nginx) and deploy/nginx-docker.conf (the image).

nginx is usually not installed where the tests run, so they do not run `nginx -t` (the image build runs it on the Docker one,
so a bad file fails the build; check the host one with `sudo nginx -t` when you install it). These tests cannot prove a file
is valid nginx; they only stop the safety properties from silently disappearing, and stop the two files drifting apart.
Run: PYTHONPATH=src python3 -m unittest discover -s tests
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOST_CONF = ROOT / "deploy" / "nginx-uk-vote-map.conf"
DOCKER_CONF = ROOT / "deploy" / "nginx-docker.conf"
INDEX = ROOT / "site" / "index.html"


def without_comments(text):
    return "\n".join(line.split("#", 1)[0] for line in text.splitlines())


def policy(text):
    return {part.split()[0]: part.split()[1:] for part in text.split(";") if part.strip()}


class SharedChecks:
    """Every property that must hold for BOTH configs. Mixed into one TestCase per file."""

    CONF = None

    def raw(self):
        return self.CONF.read_text(encoding="utf-8")

    def text(self):
        return without_comments(self.raw())

    def test_it_is_private_by_default_only_private_networks_may_connect(self):
        text = self.text()
        # the allow list must be followed directly by its own `deny all` (the one inside limit_except does not count)
        self.assertRegex(text, r"(allow\s+[\d./]+\s*;\s*)+deny\s+all\s*;")
        allows = re.findall(r"allow\s+([\d./]+)\s*;", text)
        self.assertTrue(allows, "an allow list is required")
        for network in allows:
            self.assertRegex(network, r"^(127\.|10\.|172\.(1[6-9]|2\d|3[01])\.|192\.168\.|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.)",
                             f"{network} is not a private or loopback or tailnet range")
        self.assertNotIn("0.0.0.0/0", text)
        self.assertLess(text.index("allow"), text.index("deny"), "allow rules must come before deny all")

    def test_it_serves_only_static_files_read_only_with_no_listing_and_no_version_leak(self):
        text = self.text()
        self.assertRegex(text, r"server_tokens\s+off\s*;")
        self.assertNotRegex(text, r"autoindex\s+on")
        self.assertRegex(text, r"limit_except\s+GET\s*\{\s*deny\s+all;\s*\}")
        for forbidden in ("proxy_pass", "fastcgi_pass", "uwsgi_pass", "scgi_pass", "alias ", "cgi"):
            self.assertNotIn(forbidden, text)

    def test_the_security_headers_are_sent_on_every_response_including_errors(self):
        text = self.text()
        for header in ("X-Content-Type-Options", "Referrer-Policy", "X-Frame-Options", "Content-Security-Policy",
                       "Permissions-Policy"):
            self.assertRegex(text, rf'add_header\s+{header}\s+"[^"]+"\s+always\s*;', header)
        self.assertIn('"nosniff"', text)

    def test_no_location_block_adds_headers_because_that_would_silently_drop_the_server_level_ones(self):
        for block in re.findall(r"location\b[^{]*\{([^}]*)\}", self.text()):
            self.assertNotIn("add_header", block, "nginx drops inherited add_header lines in a location that adds any")

    def test_the_header_policy_is_the_pages_own_policy_plus_frame_ancestors(self):
        meta = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', INDEX.read_text(encoding="utf-8"))
        header = re.search(r'add_header\s+Content-Security-Policy\s+"([^"]+)"\s+always', self.text())
        self.assertTrue(meta and header)
        page, server = policy(meta.group(1)), policy(header.group(1))
        self.assertEqual(server.pop("frame-ancestors"), ["'none'"], "only a header can set frame-ancestors")
        self.assertEqual(server, page, "the server and the page must agree on every other directive")

    def test_compressed_copies_are_used_and_script_modules_get_the_right_type(self):
        text = self.text()
        self.assertRegex(text, r"gzip_static\s+on\s*;")
        self.assertRegex(text, r"gzip\s+on\s*;")
        self.assertIn("application/json", text)
        self.assertRegex(text, r"location\s+~\*?\s+\\\.mjs\$\s*\{[^}]*default_type\s+text/javascript\s*;")

    def test_data_is_revalidated_and_the_versioned_library_is_cached_for_a_year(self):
        text = self.text()
        self.assertRegex(text, r'map\s+\$uri\s+\$cache_control\s*\{[^}]*default\s+"no-cache"')
        self.assertRegex(text, r'~\^/vendor/\s+"public, max-age=31536000, immutable"')
        self.assertRegex(text, r"add_header\s+Cache-Control\s+\$cache_control\s+always")

    def test_the_two_configs_agree_on_every_security_header_value(self):
        def headers(path):
            return dict(re.findall(r'add_header\s+([\w-]+)\s+"([^"]+)"\s+always', without_comments(path.read_text(encoding="utf-8"))))

        self.assertEqual(headers(HOST_CONF), headers(DOCKER_CONF), "the host and Docker configs must send identical headers")


class HostConfig(SharedChecks, unittest.TestCase):
    CONF = HOST_CONF

    def test_it_listens_on_a_named_address_never_on_every_interface(self):
        listens = re.findall(r"listen\s+([^;]+);", self.text())
        self.assertTrue(listens)
        for target in listens:
            self.assertNotRegex(target.strip(), r"^(\d+|\[::\]:\d+|0\.0\.0\.0:\d+|\*:\d+)(\s|$)",
                                f"listen {target} would expose the site on every network interface")

    def test_the_placeholders_are_the_only_things_left_to_fill_in(self):
        self.assertIn("<lan-ip>", self.raw())
        self.assertEqual(sorted(set(re.findall(r"<([a-z-]+)>", self.text()))), ["lan-ip"])

    def test_compression_is_precompressed_by_the_build_so_the_manual_gzip_step_is_gone(self):
        self.assertNotIn("gzip -9 -k", self.raw(), "the build now writes the .gz files itself")


class DockerConfig(SharedChecks, unittest.TestCase):
    CONF = DOCKER_CONF

    def test_inside_the_container_the_site_is_served_over_tls_on_one_unprivileged_port_and_nothing_else_is_open(self):
        # Inside the container's own network namespace listening on all interfaces is right; docker-compose.yml publishes
        # the port on one LAN address only (a test in test_docker.py enforces that). The only other listener is on
        # loopback, for the container's own health check: it cannot be reached from outside the container.
        self.assertEqual(sorted(t.strip() for t in re.findall(r"listen\s+([^;]+);", self.text())),
                         ["127.0.0.1:8081", "8443 ssl"])

    def test_the_certificate_and_key_come_from_the_read_only_mount_and_only_modern_tls_is_allowed(self):
        text = self.text()
        self.assertRegex(text, r"ssl_certificate\s+/certs/app\.crt\s*;")
        self.assertRegex(text, r"ssl_certificate_key\s+/certs/app\.key\s*;")
        protocols = re.findall(r"ssl_protocols\s+([^;]+);", text)
        self.assertEqual([p.split() for p in protocols], [["TLSv1.2", "TLSv1.3"]], "no SSLv3, TLS 1.0 or 1.1")

    def test_nothing_is_left_to_fill_in(self):
        self.assertEqual(re.findall(r"<[a-z-]+>", self.text()), [])

    def _servers(self):
        text = self.text()
        blocks = re.split(r"(?m)^server\s*\{", text)[1:]
        return {("health" if "127.0.0.1:8081" in b else "site"): b for b in blocks}

    def test_it_serves_the_image_s_html_folder_over_tls(self):
        servers = self._servers()
        self.assertEqual(sorted(servers), ["health", "site"])
        self.assertRegex(servers["site"], r"root\s+/usr/share/nginx/html\s*;")
        self.assertIn("8443 ssl", servers["site"])

    def test_the_data_is_served_from_the_mounted_parent_folder_read_only_and_as_json(self):
        # docker-compose.yml mounts SITE_OUT (the folder above the data, which a refresh never replaces) at /srv/site.
        site = self._servers()["site"]
        match = re.search(r"location\s+\^~\s+/data/\s*\{(.*?)\n    \}", site, re.S)
        self.assertTrue(match, "a ^~ /data/ location (so the regex locations cannot take its files)")
        block = match.group(1)
        self.assertRegex(block, r"^\s*root\s+/srv/site\s*;", "root, never alias")
        self.assertRegex(block, r"limit_except\s+GET\s*\{\s*deny\s+all;\s*\}")
        self.assertRegex(block, r"default_type\s+application/json\s*;")
        self.assertRegex(block, r"try_files\s+\$uri\s+=404\s*;")

    def test_the_health_endpoint_needs_no_files_and_lives_only_on_the_loopback_listener(self):
        servers = self._servers()
        self.assertRegex(servers["health"], r'location\s*=\s*/healthz\s*\{[^}]*return\s+200\s+"ok\\n"\s*;')
        self.assertNotIn("root", servers["health"], "the health server serves no files")
        self.assertNotIn("try_files", servers["health"])
        self.assertNotIn("/healthz", servers["site"], "the public listener has no health page")
        self.assertRegex(servers["health"], r"location\s*/\s*\{\s*return\s+404\s*;")

    def test_it_does_not_write_logs_to_files_inside_a_read_only_container(self):
        text = self.text()
        self.assertNotRegex(text, r"access_log\s+/")
        self.assertNotRegex(text, r"error_log\s+/")


if __name__ == "__main__":
    unittest.main()
