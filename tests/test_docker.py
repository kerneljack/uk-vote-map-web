"""Static checks on the Docker files: they need no Docker, and only stop the hardening from silently disappearing. The image
BUILD is the real check: it runs `nginx -t` (web) and the Python tests (tools), so a broken config or a failing test stops it.

Run: PYTHONPATH=src python3 -m unittest discover -s tests
"""
import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def setUpModule():
    # The image build runs the Python tests INSIDE the tools image (IN_IMAGE_BUILD=1). These tests read the repository's
    # top-level Docker files, which are deliberately not in the image, so they run everywhere EXCEPT there.
    if os.environ.get("IN_IMAGE_BUILD"):
        raise unittest.SkipTest("reads the repository's top-level Docker files, which are not inside the image")

# The digests below were read from Docker Hub's tag API and confirmed through the registry API, both on 2026-12-18. Changing a
# base image means redoing that check and editing these literals.
PYTHON_IMAGE = "python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7"
# (python 3.13.16 -> 3.13.18 on 2026-11-15: the newer image has the fixed Debian apt 3.0.4 that Trivy asked for. 2026-12-18: same
# tag, rebuilt image pushed 2026-11-28, taken to pick up Debian security fixes that Trivy listed for the older build.)
# NGINX publishes this image as nginx/nginx-unprivileged (verified publisher "NGINX Inc."). The old nginxinc/nginx-unprivileged is
# archived on Docker Hub ("no longer maintained"; last push 2026-10-19, 1.30.6), so it never gets a rebuilt image again. The
# "-slim" variant has about 21 packages (no curl, libxml2, libxslt, brotli, expat), so most base-image advisories do not apply to it.
NGINX_IMAGE = "nginx/nginx-unprivileged:1.30.9-alpine-slim@sha256:2f4941bde3c236817a85477f838e0a327cca4f221a20d01bcd49d5b34153636f"


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def service(compose, name):
    """The indented block of one service in a docker-compose file (no YAML library: plain text)."""
    match = re.search(rf"^  {name}:\n((?:    .*\n|\n)+)", compose, re.M)
    assert match, f"service {name} not found"
    return match.group(1)


class Dockerfile(unittest.TestCase):
    def setUp(self):
        self.text = read("Dockerfile")
        self.lines = [l.strip() for l in self.text.splitlines() if l.strip() and not l.strip().startswith("#")]

    def test_both_base_images_are_pinned_by_digest_to_exactly_the_verified_ones(self):
        self.assertIn(f"ARG TOOLS_IMAGE={PYTHON_IMAGE}", self.lines)
        self.assertIn(f"ARG WEB_IMAGE={NGINX_IMAGE}", self.lines)

    def test_keys_and_certificates_are_ignored_by_git_and_never_sent_to_a_docker_build_at_any_depth(self):
        # make-cert.sh accepts any folder, including one inside the checkout; .gitignore patterns match at any depth, but a
        # .dockerignore pattern without a leading **/ only matches in the top folder
        wanted = {".gitignore": ("*.key", "*.pem", "*.crt"), ".dockerignore": ("**/*.key", "**/*.pem", "**/*.crt")}
        for name, patterns in wanted.items():
            lines = {line.strip() for line in read(name).splitlines()}
            for pattern in patterns:
                self.assertIn(pattern, lines, f"{name} does not ignore {pattern}")

    def test_the_archived_nginxinc_namespace_is_not_used_anywhere(self):
        for name in ("Dockerfile", "docker-compose.yml", ".env.example"):
            self.assertNotIn("nginxinc/", read(name), name)

    def test_every_stage_starts_from_one_of_those_pinned_arguments_never_a_bare_tag(self):
        froms = [l for l in self.lines if l.startswith("FROM ")]
        self.assertEqual(froms, ["FROM ${TOOLS_IMAGE} AS tools", "FROM ${WEB_IMAGE} AS web"])
        self.assertNotIn(":latest", self.text)

    def test_the_only_install_is_the_hash_pinned_one_and_nothing_is_fetched_by_other_means(self):
        installs = [l for l in self.lines if "pip install" in l]
        self.assertEqual(len(installs), 1)
        for flag in ("--require-hashes", "--only-binary=:all:", "-r requirements.txt"):
            self.assertIn(flag, installs[0])
        for forbidden in ("apt-get", "apt install", "apk add", "curl ", "wget ", "ADD http", "| sh", "| bash", "npm ", "pnpm "):
            self.assertNotIn(forbidden, "\n".join(self.lines), forbidden)

    def test_pip_is_removed_after_the_install_and_before_anything_else_runs(self):
        # pip bundles its own certifi, msgpack and urllib3 (the Trivy findings on the tools image); nothing needs pip afterwards
        runs = [l for l in self.lines if l.startswith("RUN ")]
        install = next(i for i, l in enumerate(runs) if "pip install" in l)
        removal = [i for i, l in enumerate(runs) if "pip uninstall" in l]
        self.assertEqual(len(removal), 1)
        self.assertGreater(removal[0], install, "pip must go only after it has installed the packages")
        self.assertIn("-y", runs[removal[0]])
        tests = next(i for i, l in enumerate(runs) if "unittest discover" in l)
        self.assertGreater(tests, removal[0], "the image's tests must run without pip, as the image will")

    def test_nothing_broad_is_copied_in_and_the_downloaded_data_never_enters_an_image(self):
        copies = [l for l in self.lines if l.startswith("COPY ")]
        for line in copies:
            self.assertNotRegex(line, r"COPY\s+(--\S+\s+)*\.\s+\S+", f"copies the whole folder: {line}")
            self.assertNotRegex(line, r"(^|[\s/])data($|[\s/])", f"copies the downloaded or generated data: {line}")
            self.assertNotIn(".git", line)
            self.assertNotIn(".env", line)

    def test_the_tools_stage_runs_the_tests_with_no_network_so_a_broken_commit_cannot_become_an_image(self):
        self.assertTrue(any(l.startswith("RUN --network=none") and "unittest discover" in l for l in self.lines))

    def test_the_web_stage_checks_its_own_nginx_config_serves_only_the_site_and_runs_unprivileged(self):
        web = self.text.split("AS web", 1)[1]
        web = re.sub(r"\\\n\s*", " ", web)      # a RUN written over several lines is one instruction
        web_lines = [l.strip() for l in web.splitlines() if l.strip() and not l.strip().startswith("#")]
        checks = [l for l in web_lines if "nginx -t" in l]
        self.assertEqual(len(checks), 1)
        # nginx -t also loads the certificate files, which exist only at run time (they are mounted): the build checks the
        # same file with the two certificate lines removed, and proves the check really reads that file
        self.assertIn("nginx -t -c /tmp/check-main.conf", self.text)
        self.assertIn("-e '/ssl_certificate/d'", self.text)
        self.assertIn("grep -q 'include /tmp/check.conf;' /tmp/check-main.conf", self.text)
        self.assertIn("COPY deploy/nginx-docker.conf /etc/nginx/conf.d/default.conf", web_lines)
        self.assertTrue(any(l.startswith("COPY") and "site/" in l and "/usr/share/nginx/html" in l for l in web_lines))
        self.assertIn("EXPOSE 8443", web_lines)
        users = [l for l in web_lines if l.startswith("USER ")]
        self.assertTrue(users, "the web image must name its user")
        self.assertRegex(users[-1], r"^USER\s+[1-9]\d*(:[1-9]\d*)?$", "numeric and not root")
        self.assertFalse(any(l.startswith("RUN") and "nginx -t" not in l for l in web_lines), "the web stage runs nothing else")
        for forbidden in ("openssl", "apk add", "curl "):
            self.assertNotIn(forbidden, "\n".join(web_lines), "the image makes no certificate and fetches nothing")

    def test_the_tools_image_is_not_the_one_that_serves(self):
        tools = self.text.split("AS tools", 1)[1].split("AS web", 1)[0]
        self.assertNotIn("nginx", tools)
        self.assertNotIn("EXPOSE", tools)


class Compose(unittest.TestCase):
    def setUp(self):
        self.text = read("docker-compose.yml")
        self.web = service(self.text, "web")
        self.tools = service(self.text, "tools")

    def test_the_default_image_arguments_agree_with_the_dockerfile(self):
        self.assertIn(f"TOOLS_IMAGE: ${{TOOLS_IMAGE:-{PYTHON_IMAGE}}}", self.text)
        self.assertIn(f"WEB_IMAGE: ${{WEB_IMAGE:-{NGINX_IMAGE}}}", self.text)

    def test_both_containers_are_read_only_with_no_capabilities_and_no_privilege_escalation(self):
        for name, block in (("web", self.web), ("tools", self.tools)):
            self.assertRegex(block, r"read_only:\s*true", name)
            self.assertRegex(block, r"cap_drop:\s*\[ALL\]", name)
            self.assertRegex(block, r"no-new-privileges:true", name)
            self.assertRegex(block, r"/tmp:[^\n]*noexec[^\n]*nosuid|/tmp:[^\n]*nosuid[^\n]*noexec", name)

    def test_nothing_dangerous_appears_anywhere(self):
        # (the SETTING `privileged:`, not the word: the image name nginx-unprivileged contains it)
        self.assertNotRegex(self.text, r"(?m)^\s*privileged\s*:", "privileged mode")
        for forbidden in ("docker.sock", "network_mode: host", "pid: host", "ipc: host", "cap_add", "devices:",
                          "0.0.0.0", "security_opt: [\"seccomp", "apparmor:unconfined", "userns_mode: host"):
            self.assertNotIn(forbidden, self.text, forbidden)

    def test_the_web_port_is_published_on_one_lan_address_that_must_be_chosen_never_on_every_interface(self):
        ports = re.findall(r"^\s+- \"([^\"]*:[^\"]*)\"\s*$", self.web, re.M)
        port_lines = [p for p in ports if re.search(r":\d+$|:8080$", p)]
        self.assertEqual(port_lines, ["${PI_LAN_IP:?set PI_LAN_IP in .env}:${APP_PORT:-8088}:8443"])
        self.assertEqual(self.web.count("ports:"), 1)

    def test_the_documented_commands_do_not_run_the_test_suite_in_the_run_time_tools_container(self):
        # It cannot pass there: the Docker files are not in the image and /tmp is noexec. The image BUILD runs the tests.
        self.assertNotRegex(self.text, r"run --rm tools python -m unittest")

    def test_the_docker_refresh_steps_rebuild_the_tools_image_after_build_sh_changes(self):
        # The tools container runs the copy of scripts/build.sh baked into its image, not the host file.
        readme = read("README.md")
        refresh = readme[readme.index("**Monthly refresh:**"):]
        refresh = refresh[:refresh.index("\n\n")]
        self.assertIn("docker compose --profile tools build tools", refresh)

    def test_the_data_is_mounted_read_only_into_the_web_container_and_never_baked_in(self):
        # The folder ABOVE the data: the build replaces SITE_OUT/data itself (a new folder renamed into place), and a bind mount
        # follows the folder it was given, so mounting SITE_OUT/data would keep serving the deleted old folder after a refresh.
        self.assertIn("- ${SITE_OUT:-./data/site}:/srv/site:ro", self.web)
        self.assertNotRegex(self.web, r"SITE_OUT[^\n]*\}/data:", "never mount the folder the build replaces")

    def test_the_certificate_folder_is_required_and_mounted_read_only_and_nothing_else_is_mounted_from_it(self):
        self.assertIn("- ${TLS_CERT_DIR:?set TLS_CERT_DIR in .env}:/certs:ro", self.web)
        self.assertNotIn("TLS_CERT_DIR", self.tools, "the tools container never sees the key")

    def test_the_web_container_has_a_health_check_resource_limits_and_log_rotation(self):
        # the actual command, not just a mention in a comment
        self.assertRegex(self.web, r'test:\s*\["CMD",\s*"wget",[^\]]*"http://127\.0\.0\.1:8081/healthz"\]')
        for setting in ("restart: unless-stopped", "init: true", "mem_limit:", "pids_limit:", "max-size:", "max-file:"):
            self.assertIn(setting, self.web, setting)

    def test_the_web_container_joins_a_network_of_its_own_with_a_fixed_bridge_name_for_firewall_rules(self):
        self.assertIn("name: ukvotemap_net", self.text)
        self.assertIn("com.docker.network.bridge.name: br-ukvotemap", self.text)

    def test_the_tools_container_has_no_network_runs_as_you_and_only_sees_what_it_needs(self):
        self.assertIn('profiles: ["tools"]', self.tools)
        self.assertRegex(self.tools, r'network_mode:\s*"?none"?')
        self.assertIn('user: "${HOST_UID:-1000}:${HOST_GID:-1000}"', self.tools)
        self.assertNotIn("ports:", self.tools)
        self.assertIn("./data/samples:/app/data/samples:ro", self.tools)
        self.assertIn("${SITE_OUT:-./data/site}:/out", self.tools)
        self.assertIn("--out", self.tools)
        self.assertIn("/out/data", self.tools)

    def test_only_the_published_data_folder_reaches_the_web_container_and_never_the_downloads(self):
        self.assertNotIn("data/samples", self.web)
        self.assertNotIn("/app", self.web)


class ImageScanScript(unittest.TestCase):
    def trivy(self, name):
        match = re.search(r'^TRIVY_IMAGE="([^"]+)"', read(name), re.M)
        self.assertTrue(match, f"{name} must name its Trivy image")
        return match.group(1)

    def test_both_scanners_use_the_same_trivy_pinned_by_version_and_digest_never_latest(self):
        image = self.trivy("scripts/scan-image.sh")
        self.assertEqual(image, self.trivy("scripts/security-scan.sh"), "the two scripts must not drift apart")
        self.assertRegex(image, r"^aquasec/trivy:0\.\d+\.\d+@sha256:[0-9a-f]{64}$")
        self.assertNotIn("latest", image)

    def test_it_scans_a_saved_tarball_with_the_pinned_image_and_does_not_hand_trivy_the_docker_socket(self):
        text = read("scripts/scan-image.sh")
        self.assertIn("docker save", text)
        self.assertIn("image --input", text)
        self.assertIn("--ignore-unfixed", text)
        self.assertNotIn("docker.sock", text, "the scanner must not be given control of Docker")

    def test_an_image_that_was_never_built_or_a_docker_that_cannot_run_is_incomplete_never_a_pass(self):
        text = read("scripts/scan-image.sh")
        self.assertIn("exit 2", text)
        self.assertRegex(text, r"docker info")
        self.assertRegex(text, r"docker image inspect")

    def test_the_temporary_tarball_is_always_removed(self):
        text = read("scripts/scan-image.sh")
        self.assertRegex(text, r"trap\s+['\"]?[^\n]*rm\s+-rf[^\n]*EXIT")


class IgnoreAndEnvironmentFiles(unittest.TestCase):
    def test_the_build_context_never_includes_data_secrets_history_or_environments(self):
        ignored = {l.strip() for l in read(".dockerignore").splitlines() if l.strip() and not l.startswith("#")}
        for needed in (".git", "data", "site/data", ".venv", "node_modules", "docs", ".env", "*.log",
                       "site/js/*.test.mjs", "__pycache__", ".pytest_cache"):
            self.assertIn(needed, ignored, needed)

    def test_the_example_environment_file_names_every_setting_and_leaves_the_lan_address_to_you(self):
        text = read(".env.example")
        self.assertRegex(text, r"(?m)^PI_LAN_IP=\s*$", "no default: publishing on a guessed address is not safe")
        self.assertRegex(text, r"(?m)^TLS_CERT_DIR=\s*$", "no default: the folder holding the private key is your choice")
        for setting in ("APP_PORT=8088", "SITE_OUT=./data/site", "HOST_UID=1000", "HOST_GID=1000", "IMAGE_TAG=dev"):
            self.assertIn(setting, text)

    def test_the_real_environment_file_can_never_be_committed(self):
        self.assertIn(".env", {l.strip() for l in read(".gitignore").splitlines()})


if __name__ == "__main__":
    unittest.main()
