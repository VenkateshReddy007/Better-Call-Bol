"""Create local Bolna configuration drafts without contacting the provider."""
import argparse
import json
import os
from pathlib import Path
import secrets

from dotenv import dotenv_values

from backend.app.bolna import public_https
from backend.app.domain import Role

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "bolna"
PLACEHOLDER = "https://tools.example.invalid"
VOICES = {Role.CUSTOMER: "Ishita", Role.RESTAURANT: "Ratan", Role.RIDER: "Ratan"}


def write_private(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(content)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    write_private(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def init_env(path: Path):
    if path.exists():
        raise ValueError(".env already exists. Use its settings or fill in missing values manually.")
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    for name in ["PRESENTER_TOKEN", *(f"TOOL_SECRET_{role.upper()}" for role in Role)]:
        example = example.replace(f"{name}=\n", f"{name}={secrets.token_urlsafe(32)}\n")
    write_private(path, example)


def tts(voice):
    return {"provider": "sarvam", "stream": True, "buffer_size": 220, "audio_format": "wav",
            "provider_config": {"model": "bulbul:v3", "voice": voice, "voice_id": voice.lower()}}


def stt(language):
    model = {"provider": "deepgram", "model": "nova-3"} if language == "en" else {
        "provider": "elevenlabs", "model": "scribe_v2_realtime",
    }
    return {**model, "language": language, "stream": True, "encoding": "linear16",
            "sampling_rate": 16000, "endpointing": 250}


def agent_payload(role, graph_nodes, tools, prompt, *, graph):
    info = {
        "provider": "openai", "model": "gpt-4.1-mini", "max_tokens": 450, "temperature": 0.15,
    }
    choice = "graph_agent" if graph else "simple_llm_agent"
    if graph:
        info.update(agent_information=prompt, current_node_id=graph_nodes[0]["id"], nodes=graph_nodes,
                    routing_model="gpt-4.1-mini", routing_max_tokens=250,
                    routing_instructions="Route on the caller's current intent and acknowledged tool outcomes. "
                    "A backend receipt or review acknowledgement is required for a claimed resolution. "
                    "If no edge applies, stay on the current node.")
    tools_config = {
        "input": {"format": "wav", "provider": "twilio"},
        "output": {"format": "wav", "provider": "twilio"},
        "llm_agent": {"agent_type": choice, "agent_flow_type": "streaming", "llm_config": info},
        "synthesizer": tts(VOICES[role]), "transcriber": stt("en"),
        "api_tools": {"tools": tools, "tools_params": {tool["name"]: tool["value"] for tool in tools}},
    }
    if role == Role.CUSTOMER:
        tools_config["multilingual_config"] = {
            "enabled": True, "active_language": "en", "switch_tool_description": "Stay in the selected call language.",
            "languages": {
                "en": {"system_prompt": prompt, "synthesizer": tts("Ishita"), "transcriber": stt("en")},
                "hi": {"system_prompt": "इसी भाषा में बातचीत करें।\n\n" + prompt,
                       "synthesizer": tts("Priya"), "transcriber": stt("hi")},
            },
        }
    return {
        "agent_config": {
            "agent_name": f"Better Call BOL · {role.title()}" + (" Graph" if graph else ""),
            "agent_type": "other",
            "agent_welcome_message": "{{case_welcome}}",
            "tasks": [{
                "task_type": "conversation",
                "toolchain": {"execution": "parallel", "pipelines": [["transcriber", "llm", "synthesizer"]]},
                "task_config": {"number_of_words_for_interruption": 2, "incremental_delay": 450,
                                "hangup_after_silence": 25, "call_terminate": 300},
                "tools_config": tools_config,
            }],
        },
        "agent_prompts": {"task_1": {"system_prompt": "" if graph else prompt}},
    }


def generate(base: str, keys: dict[Role, str], destination: Path):
    if not public_https(base) or base.rstrip("/") == PLACEHOLDER:
        raise ValueError("Set PUBLIC_TOOL_BASE_URL to the HTTPS origin of the tool-only tunnel.")
    if len(set(keys.values())) != len(Role) or any(len(key) < 24 for key in keys.values()):
        raise ValueError("Supply three distinct TOOL_SECRET values of at least 24 characters.")
    base = base.rstrip("/")
    nodes = read_json(ASSETS / "graph-nodes.json")
    for role in Role:
        role_dir = ASSETS / role
        prompt = (role_dir / "prompt.md").read_text(encoding="utf-8")
        tools = []
        for path in sorted((role_dir / "tools").glob("*.json")):
            tool = read_json(path)
            tool["value"]["url"] = tool["value"]["url"].replace(PLACEHOLDER, base)
            tool["value"]["api_token"] = f"Bearer {keys[role]}"
            tools.append(tool)
            write_json(destination / role / "tools" / path.name, tool)
        write_json(destination / role / "agent.json", agent_payload(role, nodes[role], tools, prompt, graph=False))
        write_json(destination / role / "graph-agent.json", agent_payload(role, nodes[role], tools, prompt, graph=True))
    workflow = read_json(ASSETS / "workflow-preflight.json")
    for node in workflow["nodes"]:
        if node["type"] == "api":
            node["config"]["url"] = node["config"]["url"].replace(PLACEHOLDER, base)
    write_json(destination / "workflow-preflight.json", workflow)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init", action="store_true", help="Generate the local .env and private demo credentials.")
    args = parser.parse_args()
    env_path = ROOT / ".env"
    try:
        if args.init:
            init_env(env_path)
            print("Created .env with distinct local role secrets and a presenter token.")
            return
        settings = {**dotenv_values(env_path), **os.environ}
        generate(settings.get("PUBLIC_TOOL_BASE_URL") or "",
                 {role: settings.get(f"TOOL_SECRET_{role.upper()}") or "" for role in Role},
                 ASSETS / "configured")
    except ValueError as error:
        parser.exit(2, f"{error}\n")
    print("Wrote private agent, graph, tool and preflight drafts in bolna/configured.")


if __name__ == "__main__":
    main()
