"""Run the local FastAPI server: python run_server.py"""

import uvicorn


if __name__ == "__main__":
    uvicorn.run("backend.main:app", host="127.0.0.1", port=4173, reload=False)
