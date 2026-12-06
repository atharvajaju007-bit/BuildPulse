# BuildPulse FF-180 Dashboard

## Run in Mock Mode (no backend needed)
Reads sample JSON files from `contract/api_examples/`:
```powershell
.\.venv\Scripts\Activate.ps1
python -m streamlit run dashboard/app.py
```
Open `http://localhost:8501` in your browser and use the sidebar **Mock State** picker (`latest`, `latest_critical`, `latest_fault`, `latest_no_data`).

## Run in Live Mode
Set `MOCK=0` and `API_URL=http://localhost:8000` (and `BUILDPULSE_CMD_TOKEN` if command auth is enabled on the backend) in `.env` (never commit `.env`), then run `python -m streamlit run dashboard/app.py`.
