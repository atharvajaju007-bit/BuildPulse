# BuildPulse FF-180 software

Start with `contract/README.md`: it defines every message and API shape.

Quick start (Windows):

1. `python -m venv .venv` then `.venv\Scripts\activate`
2. `pip install -r requirements/atharva.txt` (or `pavan.txt`)
3. Start the broker: `"C:\Program Files\mosquitto\mosquitto.exe" -c tools\mosquitto.conf -v`
4. Check the contract: `python contract/validate_examples.py`
5. Push fake packets: `python simulator/replay_examples.py --count 5`

Full setup details are in the team plan; this README grows as the project does.
