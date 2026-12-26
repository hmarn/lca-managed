# Design Studio web app (Module 3 stretch goal). Small image: Streamlit + LangGraph SDK only.
# Built by docker-compose.yml (service "web", profile "web") from the project root.
FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    STREAMLIT_THEME_PRIMARY_COLOR="#0F3D3E" \
    STREAMLIT_CLIENT_TOOLBAR_MODE=minimal
RUN pip install --no-cache-dir "streamlit==1.69.0" "langgraph-sdk==0.4.14" \
    && adduser --system --group app
WORKDIR /app
COPY selfhost/web_app.py ./web_app.py
RUN chmod a+r web_app.py
USER app
EXPOSE 8501
CMD ["streamlit", "run", "web_app.py", "--server.address=0.0.0.0", "--server.port=8501", \
     "--server.headless=true", "--browser.gatherUsageStats=false"]
