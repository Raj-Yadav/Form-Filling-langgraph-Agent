# AI-Powered PDF Form Filling Application

An intelligent agent that fills PDF forms based on natural language instructions using LangGraph, OpenAI, and LlamaParse.

## Features

- **PDF Analysis**: Automatically extracts form fields and types from uploaded PDFs.
- **Context Parsing**: Supports PDF, DOCX, and other files as context for filling forms.
- **Natural Language Interaction**: Chat with the agent to provide instructions (e.g., "Fill the name as John Doe").
- **Agentic Workflow**: Uses LangGraph to orchestrate analysis, reasoning, and tool execution.
- **Real-time Filling**: Updates form fields and generates filled PDFs on the fly.

## Architecture

- **Backend**: FastAPI, LangGraph, LangChain, PyMuPDF, LlamaParse
- **Frontend**: Streamlit
- **Database**: SQLite (for session persistence)
- **Deployment**: Docker Compose

## Prerequisites

- Python 3.10+
- OpenAI API Key
- LlamaParse API Key (for advanced document parsing)
- Docker (optional)

## Setup

1. **Clone the repository**
   ```bash
   git clone <repository-url>
   cd form-filling-langgraph
   ```

2. **Environment Variables**
   Copy `.env.example` to `.env` and add your API keys:
   ```bash
   cp .env.example .env
   ```
   Edit `.env`:
   ```
   OPENAI_API_KEY=sk-...
   LLAMA_CLOUD_API_KEY=llx-...
   ```

3. **Run with Docker (Recommended)**
   ```bash
   docker-compose up --build
   ```
   - Access Backend: http://localhost:8000/docs
   - Access Frontend: http://localhost:8501

4. **Run Locally**

   **Backend:**
   ```bash
   python -m venv venv
   source venv/bin/activate  # or venv\Scripts\activate on Windows
   pip install -r requirements.txt
   uvicorn backend.main:app --reload
   ```

   **Frontend:**
   ```bash
   streamlit run frontend/streamlit_app.py
   ```

## Usage

1. Open the Streamlit app (http://localhost:8501).
2. Upload a PDF form.
3. (Optional) Upload context documents (e.g., a bio or resume).
4. Chat with the agent to fill the form.
5. Download the filled PDF.

## Project Structure

```
form-filling-langgraph/
├── backend/            # FastAPI & LangGraph logic
│   ├── config/         # Settings
│   ├── graph/          # LangGraph nodes & workflow
│   ├── models/         # Pydantic schemas
│   ├── services/       # Session management
│   └── tools/          # PDF & Document tools
├── frontend/           # Streamlit UI
├── data/               # Local storage for uploads/sessions
├── tests/              # Pytest suite
└── docker-compose.yml  # Container orchestration
```

## License

MIT
