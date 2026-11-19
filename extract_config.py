"""Read an assignment text with the local LLM and turn it into the network config for build_network.

Usage (Ollama running with qwen2.5:3b):
    python extract_config.py assignments/ex_3-4.txt
    python build_network.py s1234567 --reset --config out/config_ex_3-4.json

Roles (HANDOFF section 9): the LLM only extracts data into a JSON schema. Python checks it:
Pydantic for types and shape, then rules that do not trust the model:
- every IP address in the result must appear in the assignment text (no invented addresses);
- router, server and pool addresses must sit in their network, the pool must not contain the
  router or server, the pool must hold the PCs (build_network.validate);
- PC numbers that do not split 1..N cleanly are repaired by rule (in order, evenly per switch).
Writes out/config_<name>.json in the NETS format of build_network.py.
"""
import ipaddress
import json
import re
import sys
import time
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError

from build_network import validate
from send_cmd import OUT

MODEL = "qwen2.5:3b"
SW_X = (320, 950, 1580)  # switch x positions, matching build_network's layout


class Network(BaseModel):
    router_ip: str = Field(description="router interface address on this network, e.g. 192.168.51.254")
    prefix_length: int = Field(description="e.g. 24 for /24")
    server_ip: str = Field(description="static address of the server on this network")
    pool_start: str = Field(description="first address the DHCP server hands out")
    pool_end: str = Field(description="last address the DHCP server hands out")
    server_number: int = Field(description="the NN of svr_XXXX_NN on this network")
    pc_numbers: list[int] = Field(description="the NN of each pc_XXXX_NN on this network")


class Extracted(BaseModel):
    pc_count: int
    server_count: int
    router_model: str
    switch_model: str
    dhcp_pool_name: str
    networks: list[Network]


PROMPT = """You extract settings from a Cisco Packet Tracer assignment written in Japanese.
Return JSON that follows the schema. Copy every IP address exactly as written in the text.
One entry in "networks" per switch / server network, in the order the text gives them.
Do not invent values that are not in the text.

Assignment:
"""


def ask_llm(text):
    import ollama

    start = time.time()
    res = ollama.chat(
        model=MODEL,
        messages=[{"role": "user", "content": PROMPT + text}],
        format=Extracted.model_json_schema(),
        options={"temperature": 0},
    )
    print(f"llm: {time.time() - start:.0f}s")
    return res["message"]["content"]


def repair_pc_numbers(data, problems):
    """Rule: if the PC numbers are not exactly 1..pc_count, number them in order, evenly per network."""
    nets = data.networks
    flat = sorted(n for net in nets for n in net.pc_numbers)
    if flat == list(range(1, data.pc_count + 1)):
        return
    per, extra = divmod(data.pc_count, len(nets))
    k = 1
    for i, net in enumerate(nets):
        size = per + (1 if i < extra else 0)
        net.pc_numbers = list(range(k, k + size))
        k += size
    problems.append(f"repaired: pc numbers {flat} -> {[net.pc_numbers for net in nets]}")


def to_nets(data):
    nets = []
    for i, net in enumerate(data.networks):
        cidr = str(ipaddress.ip_network(f"{net.router_ip}/{net.prefix_length}", strict=False))
        nets.append({
            "cidr": cidr,
            "rtPort": f"GigabitEthernet0/{i}",  # assumption: networks in text order on Gi0/0, Gi0/1
            "rtIp": net.router_ip,
            "svrIp": net.server_ip,
            "poolStart": net.pool_start,
            "poolEnd": net.pool_end,
            "svrNo": net.server_number,
            "pcNos": net.pc_numbers,
            "swX": SW_X[i] if i < len(SW_X) else SW_X[-1] + 630 * (i - 2),
        })
    return nets


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    src = Path(sys.argv[1])
    text = src.read_text(encoding="utf-8")
    raw = ask_llm(text)
    try:
        data = Extracted.model_validate_json(raw)
    except ValidationError as e:
        print("stop: the LLM output does not match the schema\n", e, "\nraw:", raw)
        return 2

    problems = []
    if not data.networks:
        print("stop: no networks found")
        return 2
    in_text = set(re.findall(r"\d+\.\d+\.\d+\.\d+", text))
    for net in data.networks:
        for key in ("router_ip", "server_ip", "pool_start", "pool_end"):
            ip = getattr(net, key)
            if ip not in in_text:
                problems.append(f"{key} {ip} is not in the assignment text (invented?)")
    # Rule: qwen2.5:3b listed both networks twice (2026-10-25). Entries with the same addresses
    # are the same network: keep the first.
    seen, unique = set(), []
    for net in data.networks:
        key = (net.router_ip, net.server_ip, net.pool_start, net.pool_end)
        if key not in seen:
            seen.add(key)
            unique.append(net)
    if len(unique) != len(data.networks):
        problems.append(f"repaired: removed {len(data.networks) - len(unique)} duplicate networks")
        data.networks = unique
    # The build does not use these (models are fixed in build_network.py), but a value that is
    # not in the text must not pass silently: qwen2.5:3b once answered "Cisco 2950" for 1941.
    for key in ("router_model", "switch_model"):
        digits = re.findall(r"\d{3,}", getattr(data, key))
        if not digits or not all(d in text for d in digits):
            problems.append(f"unused: {key} {getattr(data, key)!r} is not in the assignment text")
    if data.server_count != len(data.networks):
        problems.append(f"server_count {data.server_count} != networks {len(data.networks)}")
    repair_pc_numbers(data, problems)

    nets = to_nets(data)
    errors = validate("0000", nets) if len(nets) == 2 else ["only 2 networks are supported now"]
    fatal = [p for p in problems if not p.startswith(("repaired", "unused"))] + errors
    for p in problems + errors:
        print(("NOTE: " if p.startswith(("repaired", "unused")) else "ERROR: ") + p)

    out = {"source": str(src), "model": MODEL, "router_model": data.router_model,
           "switch_model": data.switch_model, "dhcp_pool_name": data.dhcp_pool_name,
           "nets": nets, "ok": not fatal, "problems": problems + errors}
    path = OUT / f"config_{src.stem}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    print("saved:", path, "->", "OK" if not fatal else "NOT USABLE")
    return 0 if not fatal else 2


if __name__ == "__main__":
    sys.exit(main())
