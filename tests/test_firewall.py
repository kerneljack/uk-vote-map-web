"""scripts/firewall.sh, in dry-run mode: the rules it would add are read back and sample packets are replayed against them.

No iptables, Docker or root is used (DRY_RUN=1 prints each command instead of running it). Run: PYTHONPATH=src python3 -m unittest
discover -s tests

How the chain is read: DOCKER-USER sees forwarded packets AFTER Docker's port mapping, so a packet for the published port 8088
arrives here addressed to the container's own port 8443. The first rule that matches decides; a packet that matches none goes back
to DOCKER-USER (RETURN), which is Docker's normal behaviour.
"""
import os
import re
import stat
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "firewall.sh"
GATEWAY = "192.0.2.10"
BRIDGE = "br-ukvotemap"
CHAIN = "UKVOTEMAP"


def setUpModule():
    if os.environ.get("IN_IMAGE_BUILD"):
        raise unittest.SkipTest("tests scripts that are not inside the image")


def dry_run(env, command="apply"):
    environment = {"PATH": os.environ["PATH"], "DRY_RUN": "1", **env}
    result = subprocess.run(["bash", str(SCRIPT), command], capture_output=True, text=True, env=environment, timeout=60)
    return result


def parse_chain(out):
    """The `iptables -A UKVOTEMAP ...` lines of a dry run, as rule dictionaries."""
    rules = []
    for line in out.splitlines():
        prefix = f"+ iptables -A {CHAIN} "
        if not line.startswith(prefix):
            continue
        words = line[len(prefix):].split()

        def value(flag):
            return words[words.index(flag) + 1] if flag in words else None

        rules.append({"in": value("-i"), "out": value("-o"), "state": (value("--ctstate") or "").split(",") if "--ctstate" in words else None,
                      "proto": value("-p"), "dport": value("--dport"), "src": value("-s"), "target": value("-j")})
    return rules


def verdict(chain, in_if, out_if, state, src, dport):
    """What the chain does with a packet: the first matching rule's target; RETURN at the end means Docker's own rules decide."""
    for rule in chain:
        if rule["in"] and rule["in"] != in_if:
            continue
        if rule["out"] and rule["out"] != out_if:
            continue
        if rule["state"] and not any(("ESTABLISHED" if s in ("ESTABLISHED", "RELATED") else s) == state for s in rule["state"]):
            continue
        if rule["proto"] and rule["proto"] != "tcp":
            continue
        if rule["dport"] and rule["dport"] != dport:
            continue
        if rule["src"] and rule["src"] != src:
            continue
        return rule["target"]
    return "RETURN"


class Apply(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.applied = dry_run({"GATEWAY_IP": GATEWAY})
        cls.chain = parse_chain(cls.applied.stdout)

    def to_container(self, src, dport="8443", state="NEW", chain=None):
        return verdict(chain or self.chain, "eth0", BRIDGE, state, src, dport)

    def from_container(self, out_if, state, dport="443"):
        return verdict(self.chain, BRIDGE, out_if, state, "203.0.113.2", dport)

    def test_it_makes_its_own_chain_and_jumps_to_it_first_in_docker_user(self):
        self.assertEqual(self.applied.returncode, 0, self.applied.stderr)
        self.assertIn(f"+ iptables -N {CHAIN}", self.applied.stdout)
        self.assertIn(f"+ iptables -I DOCKER-USER 1 -j {CHAIN}", self.applied.stdout)
        self.assertNotIn("ACCEPT", self.applied.stdout, "it only returns to Docker's own rules or drops")

    def test_only_the_proxy_machine_reaches_the_container_port(self):
        self.assertEqual(self.to_container(GATEWAY), "RETURN")
        self.assertEqual(self.to_container(GATEWAY, state="ESTABLISHED"), "RETURN")
        self.assertEqual(self.to_container("192.0.2.77"), "DROP", "another LAN host")
        self.assertEqual(self.to_container("198.51.100.77"), "DROP", "a VPN address")
        self.assertEqual(self.to_container(GATEWAY, dport="22"), "DROP", "the proxy machine on another port")
        self.assertEqual(self.to_container(GATEWAY, dport="8444"), "DROP")

    def test_the_rule_names_the_containers_port_because_that_is_what_the_chain_sees_after_docker_maps_the_published_one(self):
        # Published as 8088, the packet reaches DOCKER-USER already addressed to 8443. A rule for 8088 would block the proxy.
        self.assertEqual(self.to_container(GATEWAY, dport="8088"), "DROP")
        self.assertEqual(self.to_container(GATEWAY, dport="8443"), "RETURN")

    def test_the_container_cannot_start_connections_but_answers_to_allowed_ones_leave(self):
        self.assertEqual(self.from_container("eth0", "NEW"), "DROP", "the internet")
        self.assertEqual(self.from_container("eth0", "NEW", "53"), "DROP", "even DNS")
        self.assertEqual(self.from_container("eth0", "ESTABLISHED", "40000"), "RETURN", "the reply to the proxy")
        self.assertEqual(self.from_container(BRIDGE, "NEW"), "RETURN", "inside its own network")

    def test_traffic_that_belongs_to_an_open_connection_is_let_in_whoever_the_other_end_is_but_a_new_one_is_not(self):
        # the second-to-last rule: a reply coming back to the container is not cut off by the "only the proxy" rule
        self.assertEqual(self.to_container("192.0.2.77", dport="40000", state="ESTABLISHED"), "RETURN")
        self.assertEqual(self.to_container("192.0.2.77", dport="40000", state="NEW"), "DROP")

    def test_the_outbound_block_comes_before_the_inbound_allow_list_and_the_chain_ends_by_dropping_the_rest(self):
        chain = self.chain
        self.assertEqual((chain[0]["in"], chain[0]["state"], chain[0]["target"]), (BRIDGE, ["ESTABLISHED", "RELATED"], "RETURN"))
        outbound_drop = next(i for i, r in enumerate(chain) if r["in"] == BRIDGE and not r["out"] and not r["state"] and r["target"] == "DROP")
        allow = next(i for i, r in enumerate(chain) if r["src"] == GATEWAY)
        self.assertLess(outbound_drop, allow)
        self.assertEqual((chain[-1]["out"], chain[-1]["target"]), (BRIDGE, "DROP"))
        self.assertEqual([r for r in chain if r["target"] not in ("DROP", "RETURN")], [])

    def test_the_bridge_and_the_container_port_can_be_changed(self):
        custom = parse_chain(dry_run({"GATEWAY_IP": GATEWAY, "CONTAINER_PORT": "9443", "BRIDGE": "br-x"}).stdout)

        self.assertEqual(verdict(custom, "eth0", "br-x", "NEW", GATEWAY, "9443"), "RETURN")
        self.assertEqual(verdict(custom, "eth0", "br-x", "NEW", GATEWAY, "8443"), "DROP")

    def test_it_refuses_a_missing_or_malformed_gateway_port_or_command_and_does_nothing(self):
        bad = [{}, {"GATEWAY_IP": "gateway.local"}, {"GATEWAY_IP": "192.0.2.10; reboot"}, {"GATEWAY_IP": "999.1.1.1"},
               {"GATEWAY_IP": GATEWAY, "CONTAINER_PORT": "80; reboot"}, {"GATEWAY_IP": GATEWAY, "CONTAINER_PORT": "99999"}]
        for env in bad:
            result = dry_run(env)
            self.assertEqual(result.returncode, 2, env)
            self.assertNotIn("iptables", result.stdout, env)
        self.assertEqual(dry_run({"GATEWAY_IP": GATEWAY}, "frobnicate").returncode, 2)

    def test_remove_takes_the_jump_out_and_deletes_the_chain(self):
        result = dry_run({}, "remove")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"iptables -F {CHAIN}", result.stdout)
        self.assertIn(f"iptables -X {CHAIN}", result.stdout)


class TheFilesAgree(unittest.TestCase):
    def test_the_default_bridge_is_the_one_docker_compose_gives_the_containers_network(self):
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        bridge = re.search(r"com\.docker\.network\.bridge\.name:\s*(\S+)", compose).group(1)

        self.assertEqual(bridge, BRIDGE)
        self.assertIn(f'BRIDGE="${{BRIDGE:-{bridge}}}"', SCRIPT.read_text(encoding="utf-8"))

    def test_the_default_port_is_the_one_the_container_listens_on(self):
        listen = re.search(r"listen\s+(\d+)\s+ssl", (ROOT / "deploy" / "nginx-docker.conf").read_text(encoding="utf-8")).group(1)
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        published = re.search(r'"\$\{PI_LAN_IP[^"]*:\$\{APP_PORT:-\d+\}:(\d+)"', compose).group(1)

        self.assertEqual(listen, published, "the compose port mapping ends at the port Nginx listens on")
        self.assertIn(f'PORT="${{CONTAINER_PORT:-{listen}}}"', SCRIPT.read_text(encoding="utf-8"))

    def test_the_script_is_executable_stops_on_the_first_error_and_never_calls_sudo(self):
        text = SCRIPT.read_text(encoding="utf-8")
        code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))

        self.assertTrue(SCRIPT.stat().st_mode & stat.S_IXUSR)
        self.assertRegex(text, r"(?m)^set -euo pipefail$")
        command_position = r"(?m)(^\s*|;\s*|&&\s*|\|\|?\s*|\bthen\s+|\bdo\s+|\$\(\s*)sudo\s"
        self.assertIsNone(re.search(command_position, code), "sudo is never called (a message may name it)")
        self.assertIsNotNone(re.search(command_position, "x=$(sudo iptables -L)"), "the check itself finds a call")
        self.assertEqual(subprocess.run(["bash", "-n", str(SCRIPT)]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
