FROM python:3.12-slim-bookworm

# cec-ctl (HDMI-CEC) comes from v4l-utils
RUN apt-get update \
 && apt-get install -y --no-install-recommends v4l-utils \
 && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir gpiozero==2.0.1 lgpio==0.2.2.0

WORKDIR /app
COPY controller.py .
ENV PYTHONUNBUFFERED=1
CMD ["python", "controller.py"]
