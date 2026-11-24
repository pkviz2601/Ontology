"""Dealer voice copilot (extension). Text mode by default; plug in speech-to-text / text-to-speech.

Same tools and rules as the dashboard (via the MCP tool functions), plus voice rules:
VR01 read back and confirm before any write; VR02 confirm the machine by customer and model;
VR03 never approve what the rules block; VR04 hand over to a person on request.
Run:  python -m lead_engine.voice_copilot DLR01
"""
from __future__ import annotations

import re
import sys

from . import mcp_server as tools


def speak(text: str) -> None:          # replace with a TTS call (e.g. Azure AI Speech) for real voice
    print(f"COPILOT: {text}")


def listen() -> str:                    # replace with a speech-to-text call for real voice
    return input("YOU: ").strip()


def spoken_name(lead: dict) -> str:
    ctx = tools.get_machine_context(lead["asset_id"])
    return f"the {lead['customer']} {ctx['asset']['model']}"


def session(dealer_id: str | None = None) -> None:
    # Dealer scope comes from the tool server's principal (LEAD_ENGINE_DEALER), not from a CLI arg.
    leads = tools.list_my_leads()
    speak(f"You have {len(leads)} leads. Say 'top leads', 'why number 1', 'approve number 1', or 'person'.")
    while True:
        said = listen().lower()
        if said in ("quit", "exit", "bye"):
            speak("Goodbye.")
            return
        if "person" in said or "human" in said:                      # VR04
            speak("Handing over to your service manager.")
            return
        if "top" in said:
            for i, l in enumerate(leads[:3], 1):
                speak(f"Number {i}: {spoken_name(l)}, {l['subsystem']}, priority {l['band']} ({l['score']}).")
            continue
        m = re.search(r"(\d+)", said)
        if not m or not leads:
            speak("Sorry, which lead number?")
            continue
        idx = int(m.group(1)) - 1
        if not 0 <= idx < len(leads):
            speak("I don't have a lead with that number.")
            continue
        lead = leads[idx]
        if "why" in said:
            text = tools.explain_lead(lead["opportunity_id"])
            speak(text.split("Evidence:")[0].replace("\n", " "))
        elif "approve" in said:
            speak(f"Confirming: approve {lead['offer']} for {spoken_name(lead)}. Shall I go ahead? (yes/no)")  # VR01, VR02
            if listen().strip().lower() in ("y", "yes", "yeah", "yep", "go ahead", "confirm"):
                # Identity and channel come from the tool server's principal, never from here.
                res = tools.approve_outreach(lead["opportunity_id"], decision="APPROVED", confirmed=True)
                speak(res.get("error") or "Approved and logged.")         # VR03: tool errors are read out
            else:
                speak("Cancelled, nothing changed.")
        else:
            speak("You can ask 'why number 1' or 'approve number 1'.")


if __name__ == "__main__":
    session(sys.argv[1] if len(sys.argv) > 1 else "DLR01")
