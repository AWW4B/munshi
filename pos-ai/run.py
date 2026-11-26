"""Start the POS AI assistant: python run.py"""
import uvicorn

from pos_ai import config

if __name__ == "__main__":
    config.validate_server_security()
    print(f"POS AI assistant → http://{config.HOST}:{config.PORT}")
    uvicorn.run("pos_ai.main:app", host=config.HOST, port=config.PORT, reload=False)
